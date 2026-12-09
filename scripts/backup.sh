#!/usr/bin/env bash
set -euo pipefail

# Sauvegarde quotidienne : dump PostgreSQL + archive documents, chiffrée, avec rotation.
# Usage : ./scripts/backup.sh
# Variables : BACKUP_DIR, BACKUP_ENCRYPTION_PASSPHRASE, BACKUP_RETENTION_DAYS, COMPOSE_PROJECT

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

mkdir -p "$BACKUP_DIR"

echo "[backup] dump PostgreSQL…"
docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-tvafacile}" -d "${POSTGRES_DB:-tvafacile}" \
  > "$WORKDIR/db.sql"

echo "[backup] copie documents…"
DOC_VOL="$(docker volume ls -q | grep documents | head -n1 || true)"
if [[ -n "$DOC_VOL" ]]; then
  docker run --rm -v "$DOC_VOL:/data:ro" -v "$WORKDIR:/out" alpine \
    tar czf /out/documents.tar.gz -C /data .
else
  tar czf "$WORKDIR/documents.tar.gz" -C "$ROOT/data/documents" . 2>/dev/null || \
    echo "(aucun document local)"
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
