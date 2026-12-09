#!/usr/bin/env bash
set -euo pipefail

# Sauvegarde quotidienne : dump PostgreSQL + archive documents, chiffrée, avec rotation.
# Usage : ./scripts/backup.sh
# Variables : BACKUP_DIR, BACKUP_ENCRYPTION_PASSPHRASE, BACKUP_RETENTION_DAYS, COMPOSE_PROJECT_NAME

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORKDIR="$(mktemp -d)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
trap 'rm -rf "$WORKDIR"' EXIT

mkdir -p "$BACKUP_DIR"

echo "[backup] dump PostgreSQL…"
"${COMPOSE[@]}" exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-tvafacile}" -d "${POSTGRES_DB:-tvafacile}" --clean --if-exists \
  > "$WORKDIR/db.sql"

echo "[backup] copie documents (volume du projet compose)…"
DOC_VOL="$("${COMPOSE[@]}" volume ls -q | grep -E '_documents$' | head -n1 || true)"
if [[ -z "$DOC_VOL" ]]; then
  # Nom explicite : <project>_documents
  PROJECT="$("${COMPOSE[@]}" config --format json 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('name',''))" 2>/dev/null || true)"
  if [[ -n "${PROJECT}" ]] && docker volume inspect "${PROJECT}_documents" &>/dev/null; then
    DOC_VOL="${PROJECT}_documents"
  fi
fi
if [[ -n "$DOC_VOL" ]]; then
  echo "[backup] volume=$DOC_VOL"
  docker run --rm -v "$DOC_VOL:/data:ro" -v "$WORKDIR:/out" alpine \
    tar czf /out/documents.tar.gz -C /data .
else
  echo "[backup] volume documents introuvable — tentative chemin local"
  tar czf "$WORKDIR/documents.tar.gz" -C "$ROOT/data/documents" . 2>/dev/null || \
    echo "(aucun document)"
fi

ARCHIVE="$BACKUP_DIR/tva-facile-$STAMP.tar.gz.gpg"
echo "[backup] chiffrement → $ARCHIVE"
tar czf - -C "$WORKDIR" . | \
  gpg --batch --yes --symmetric --cipher-algo AES256 \
    --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE:?definir BACKUP_ENCRYPTION_PASSPHRASE}" \
    -o "$ARCHIVE"

echo "[backup] rotation (> ${RETENTION_DAYS} j)…"
find "$BACKUP_DIR" -name 'tva-facile-*.tar.gz.gpg' -mtime "+$RETENTION_DAYS" -delete

echo "[backup] OK"
