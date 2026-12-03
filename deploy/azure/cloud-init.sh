#!/usr/bin/env bash
set -Eeuo pipefail

exec > >(tee -a /var/log/aqar-bootstrap.log) 2>&1

APP_DIR=/opt/aqar-ai
PUBLIC_FQDN='__PUBLIC_FQDN__'
REPOSITORY='https://github.com/mahmoudwaheed93/rowad-misr-graduation-project.git'

echo '[bootstrap] Installing Docker Compose and runtime utilities.'
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 git curl openssl
systemctl enable --now docker

if [[ -d "${APP_DIR}/.git" ]]; then
  git -C "${APP_DIR}" fetch --quiet origin main
  git -C "${APP_DIR}" reset --hard FETCH_HEAD
else
  mkdir -p "${APP_DIR}"
  git clone --depth 1 --branch main "${REPOSITORY}" "${APP_DIR}"
fi

if [[ ! -f "${APP_DIR}/deploy/.env" ]]; then
  umask 077
  cat > "${APP_DIR}/deploy/.env" <<EOF
ENV=prod
LOG_LEVEL=INFO
POSTGRES_PASSWORD=$(openssl rand -hex 32)
JWT_SECRET=$(openssl rand -hex 32)
DOMAIN=${PUBLIC_FQDN}
ALLOWED_ORIGINS=https://${PUBLIC_FQDN}
KAGGLE_DATASET=waddahali/real-estate-listings
EOF
  chmod 600 "${APP_DIR}/deploy/.env"
fi

install -m 0750 "${APP_DIR}/deploy/azure/update.sh" /usr/local/sbin/aqar-update

cat > /etc/systemd/system/aqar-update.service <<'EOF'
[Unit]
Description=Pull and deploy the latest Aqar-AI main branch
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/aqar-update
EOF

cat > /etc/systemd/system/aqar-update.timer <<'EOF'
[Unit]
Description=Check GitHub main for Aqar-AI updates

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload

# The API runs as UID 10001 inside the container; the repository clone and
# bind-mounted data directory are created by root during cloud-init.
mkdir -p "${APP_DIR}/data/raw" "${APP_DIR}/data/processed"
chown -R 10001:10001 "${APP_DIR}/data"

echo '[bootstrap] Building and starting the six-service Aqar-AI stack.'
cd "${APP_DIR}"
docker compose --parallel 1 -f deploy/docker-compose.yml --env-file deploy/.env up --build -d

healthy=0
for attempt in $(seq 1 120); do
  if docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api \
    curl -fsS http://127.0.0.1:8000/health >/dev/null; then
    healthy=1
    break
  fi
  sleep 10
done

if [[ "${healthy}" -ne 1 ]]; then
  echo '[bootstrap] API did not become healthy; inspect docker compose logs.' >&2
  exit 1
fi

echo '[bootstrap] Importing the project dataset and indexing Qdrant.'
if ! docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api \
  python scripts/bootstrap.py --dataset waddahali/real-estate-listings --recreate; then
  echo '[bootstrap] Dataset import failed; the app is up, but its property index may be empty.' >&2
fi

systemctl enable --now aqar-update.timer

echo "[bootstrap] Aqar-AI is available at https://${PUBLIC_FQDN}"
