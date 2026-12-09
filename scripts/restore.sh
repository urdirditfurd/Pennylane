#!/usr/bin/env bash
set -euo pipefail

# Restauration depuis une archive produite par backup.sh
# Usage : ./scripts/restore.sh backups/tva-facile-YYYYMMDDThhmmssZ.tar.gz.gpg
#
# Importe d'abord dans une base staging ; ne remplace la base live
# qu'après un import réussi (évite DROP puis échec → base absente).

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARCHIVE="${1:?chemin archive .tar.gz.gpg requis}"
WORKDIR="$(mktemp -d)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
DB_USER="${POSTGRES_USER:-tvafacile}"
DB_NAME="${POSTGRES_DB:-tvafacile}"
STAGING="${DB_NAME}_restore_$$"
OLD="${DB_NAME}_old_$$"
SERVICES_STOPPED=0

cleanup() {
  rm -rf "$WORKDIR"
  # Nettoyage bases temporaires si un rename a été interrompu
  "${COMPOSE[@]}" exec -T postgres \
    psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=0 \
    -c "DROP DATABASE IF EXISTS ${STAGING};" \
    -c "DROP DATABASE IF EXISTS ${OLD};" \
    >/dev/null 2>&1 || true
  if [[ "$SERVICES_STOPPED" -eq 1 ]]; then
    echo "[restore] redémarrage api + worker…"
    "${COMPOSE[@]}" start api worker 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "[restore] déchiffrement…"
gpg --batch --yes --decrypt \
  --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE:?definir BACKUP_ENCRYPTION_PASSPHRASE}" \
  -o "$WORKDIR/bundle.tar.gz" "$ARCHIVE"
tar xzf "$WORKDIR/bundle.tar.gz" -C "$WORKDIR"

echo "[restore] arrêt api + worker (connexions DB)…"
"${COMPOSE[@]}" stop api worker 2>/dev/null || true
SERVICES_STOPPED=1

echo "[restore] import dans base staging ${STAGING}…"
"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS ${STAGING};" \
  -c "CREATE DATABASE ${STAGING} OWNER ${DB_USER};"

"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$STAGING" \
  < "$WORKDIR/db.sql"

echo "[restore] bascule atomique staging → ${DB_NAME}…"
"${COMPOSE[@]}" exec -T postgres \
  psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d postgres \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('${DB_NAME}', '${STAGING}') AND pid <> pg_backend_pid();" \
  -c "ALTER DATABASE ${DB_NAME} RENAME TO ${OLD};" \
  -c "ALTER DATABASE ${STAGING} RENAME TO ${DB_NAME};" \
  -c "DROP DATABASE ${OLD};"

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

echo "[restore] OK"
SERVICES_STOPPED=1
# trap cleanup redémarre api/worker
