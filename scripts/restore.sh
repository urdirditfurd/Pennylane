#!/usr/bin/env bash
set -euo pipefail

# Restauration depuis une archive produite par backup.sh
# Usage : ./scripts/restore.sh backups/tva-facile-YYYYMMDDThhmmssZ.tar.gz.gpg

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCHIVE="${1:?chemin archive .tar.gz.gpg requis}"
WORKDIR="$(mktemp -d)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
trap 'rm -rf "$WORKDIR"' EXIT

echo "[restore] déchiffrement…"
gpg --batch --yes --decrypt \
  --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE:?definir BACKUP_ENCRYPTION_PASSPHRASE}" \
  -o "$WORKDIR/bundle.tar.gz" "$ARCHIVE"
tar xzf "$WORKDIR/bundle.tar.gz" -C "$WORKDIR"

echo "[restore] PostgreSQL (ON_ERROR_STOP)…"
"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-tvafacile}" -d "${POSTGRES_DB:-tvafacile}" \
  < "$WORKDIR/db.sql"

if [[ -f "$WORKDIR/documents.tar.gz" ]]; then
  echo "[restore] documents…"
  DOC_VOL="$("${COMPOSE[@]}" volume ls -q | grep -E '_documents$' | head -n1 || true)"
  if [[ -z "$DOC_VOL" ]]; then
    PROJECT="$("${COMPOSE[@]}" config --format json 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('name',''))" 2>/dev/null || true)"
    if [[ -n "${PROJECT}" ]] && docker volume inspect "${PROJECT}_documents" &>/dev/null; then
      DOC_VOL="${PROJECT}_documents"
    fi
  fi
  if [[ -z "$DOC_VOL" ]]; then
    echo "[restore] ERREUR : volume documents du projet introuvable" >&2
    exit 1
  fi
  echo "[restore] volume=$DOC_VOL"
  docker run --rm -v "$DOC_VOL:/data" -v "$WORKDIR:/in" alpine \
    sh -c "rm -rf /data/* /data/.[!.]* 2>/dev/null; tar xzf /in/documents.tar.gz -C /data"
fi

echo "[restore] OK — redémarrer api/worker si besoin"
