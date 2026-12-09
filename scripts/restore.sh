#!/usr/bin/env bash
set -euo pipefail

# Restauration depuis une archive produite par backup.sh
# Usage : ./scripts/restore.sh backups/tva-facile-YYYYMMDDThhmmssZ.tar.gz.gpg
#
# Arrête api/worker avant le restore pour éviter un état DB partiel
# (DROP autocommités pendant que l'appli est connectée).

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCHIVE="${1:?chemin archive .tar.gz.gpg requis}"
WORKDIR="$(mktemp -d)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
DB_USER="${POSTGRES_USER:-tvafacile}"
DB_NAME="${POSTGRES_DB:-tvafacile}"
trap 'rm -rf "$WORKDIR"' EXIT

echo "[restore] déchiffrement…"
gpg --batch --yes --decrypt \
  --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE:?definir BACKUP_ENCRYPTION_PASSPHRASE}" \
  -o "$WORKDIR/bundle.tar.gz" "$ARCHIVE"
tar xzf "$WORKDIR/bundle.tar.gz" -C "$WORKDIR"

echo "[restore] arrêt api + worker (connexions DB)…"
"${COMPOSE[@]}" stop api worker 2>/dev/null || true

echo "[restore] recreation base (atomique côté drop/create)…"
"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d postgres \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS ${DB_NAME};" \
  -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER};"

echo "[restore] import dump…"
"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" \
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

echo "[restore] redémarrage api + worker…"
"${COMPOSE[@]}" start api worker

echo "[restore] OK"
