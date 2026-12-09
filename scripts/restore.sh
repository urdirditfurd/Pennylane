#!/usr/bin/env bash
set -euo pipefail

# Restauration depuis une archive produite par backup.sh
# Usage : ./scripts/restore.sh backups/tva-facile-YYYYMMDDThhmmssZ.tar.gz.gpg

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCHIVE="${1:?chemin archive .tar.gz.gpg requis}"
WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

echo "[restore] déchiffrement…"
gpg --batch --yes --decrypt \
  --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE:?definir BACKUP_ENCRYPTION_PASSPHRASE}" \
  -o "$WORKDIR/bundle.tar.gz" "$ARCHIVE"
tar xzf "$WORKDIR/bundle.tar.gz" -C "$WORKDIR"

echo "[restore] PostgreSQL…"
docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  psql -U "${POSTGRES_USER:-tvafacile}" -d "${POSTGRES_DB:-tvafacile}" \
  < "$WORKDIR/db.sql"

if [[ -f "$WORKDIR/documents.tar.gz" ]]; then
  echo "[restore] documents…"
  DOC_VOL="$(docker volume ls -q | grep documents | head -n1)"
  docker run --rm -v "$DOC_VOL:/data" -v "$WORKDIR:/in" alpine \
    sh -c "rm -rf /data/*; tar xzf /in/documents.tar.gz -C /data"
fi

echo "[restore] OK — redémarrer api/worker si besoin"
