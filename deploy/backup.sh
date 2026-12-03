#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${SCRIPT_DIR}/docker-compose.yml"
ENV_FILE="${SCRIPT_DIR}/.env"
BACKUP_DIR="${BACKUP_DIR:-${SCRIPT_DIR}/backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"

if [[ -f "${ENV_FILE}" ]]; then
    set -a
    # shellcheck source=/dev/null
    source "${ENV_FILE}"
    set +a
fi

POSTGRES_USER="${POSTGRES_USER:-aqar}"
POSTGRES_DB="${POSTGRES_DB:-aqar}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
QDRANT_COLLECTION="${QDRANT_COLLECTION:-egypt_real_estate}"

mkdir -p "${BACKUP_DIR}"

PG_BACKUP_FILE="${BACKUP_DIR}/postgres_${POSTGRES_DB}_${TIMESTAMP}.sql.gz"
echo "[backup] Dumping PostgreSQL database '${POSTGRES_DB}' to ${PG_BACKUP_FILE}..."
docker compose -f "${COMPOSE_FILE}" exec -T postgres \
    pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --clean --if-exists \
    | gzip -c > "${PG_BACKUP_FILE}"
echo "[backup] PostgreSQL dump complete: ${PG_BACKUP_FILE}"

echo "[backup] Triggering Qdrant snapshot for collection '${QDRANT_COLLECTION}'..."
SNAPSHOT_RESPONSE="$(
    curl -fsS -X POST "${QDRANT_URL%/}/collections/${QDRANT_COLLECTION}/snapshots"
)"
echo "[backup] Qdrant snapshot response: ${SNAPSHOT_RESPONSE}"

SNAPSHOT_NAME="$(
    printf '%s' "${SNAPSHOT_RESPONSE}" \
        | sed -n 's/.*"name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        | head -n 1
)"

if [[ -n "${SNAPSHOT_NAME}" ]]; then
    QDRANT_BACKUP_FILE="${BACKUP_DIR}/qdrant_${QDRANT_COLLECTION}_${TIMESTAMP}_${SNAPSHOT_NAME}"
    echo "[backup] Downloading Qdrant snapshot '${SNAPSHOT_NAME}' to ${QDRANT_BACKUP_FILE}..."
    curl -fsS "${QDRANT_URL%/}/collections/${QDRANT_COLLECTION}/snapshots/${SNAPSHOT_NAME}" \
        -o "${QDRANT_BACKUP_FILE}"
    echo "[backup] Qdrant snapshot saved: ${QDRANT_BACKUP_FILE}"
else
    echo "[backup] Warning: could not parse snapshot filename from Qdrant response." >&2
fi

API_CONTAINER="$(docker compose -f "${COMPOSE_FILE}" ps -q api)"
if [[ -n "${API_CONTAINER}" ]] && docker compose -f "${COMPOSE_FILE}" exec -T api test -f /app/data/agent_memory.db; then
    AGENT_MEMORY_BACKUP_FILE="${BACKUP_DIR}/agent_memory_${TIMESTAMP}.db"
    echo "[backup] Creating a consistent SQLite agent-memory backup at ${AGENT_MEMORY_BACKUP_FILE}..."
    docker compose -f "${COMPOSE_FILE}" exec -T api python -c \
        "import sqlite3; source=sqlite3.connect('/app/data/agent_memory.db'); target=sqlite3.connect('/tmp/agent_memory_backup.db'); source.backup(target); target.close(); source.close()"
    docker cp "${API_CONTAINER}:/tmp/agent_memory_backup.db" "${AGENT_MEMORY_BACKUP_FILE}"
    docker compose -f "${COMPOSE_FILE}" exec -T api rm -f /tmp/agent_memory_backup.db
    echo "[backup] Agent-memory database saved: ${AGENT_MEMORY_BACKUP_FILE}"
fi

echo "[backup] All backups completed in ${BACKUP_DIR}"
