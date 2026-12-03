#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR=/opt/aqar-ai
LOCK_FILE=/run/lock/aqar-update.lock

exec 9>"${LOCK_FILE}"
flock -n 9 || exit 0

git -C "${APP_DIR}" fetch --quiet origin main
target_commit="$(git -C "${APP_DIR}" rev-parse FETCH_HEAD)"
current_commit="$(git -C "${APP_DIR}" rev-parse HEAD)"

if [[ "${target_commit}" == "${current_commit}" ]]; then
  exit 0
fi

echo "[deploy] Updating ${current_commit} -> ${target_commit}"
git -C "${APP_DIR}" reset --hard "${target_commit}"
install -m 0750 "${APP_DIR}/deploy/azure/update.sh" /usr/local/sbin/aqar-update

cd "${APP_DIR}"
docker compose --parallel 1 -f deploy/docker-compose.yml --env-file deploy/.env up --build -d --remove-orphans
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api \
  curl --retry 30 --retry-delay 5 --retry-connrefused -fsS http://127.0.0.1:8000/health >/dev/null

echo '[deploy] Update is healthy.'
