#!/usr/bin/env bash
set -euo pipefail

# Deploy TakeMyTicket Django SSR app and initialize Serverless YDB schema on Yandex Cloud VM(s).
# Usage:
#   ./scripts/deploy_app.sh [SSH_KEY_PATH]

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGETS_FILE="$ROOT_DIR/scripts/.deploy_targets.json"
ENV_FILE="$ROOT_DIR/app/.env.cloud"
SSH_KEY="${1:-$HOME/.ssh/id_ed25519}"

if [[ ! -f "$TARGETS_FILE" || ! -f "$ENV_FILE" ]]; then
  echo "Run 'python scripts/render_cloud_env.py' first to generate app/.env.cloud and scripts/.deploy_targets.json."
  exit 1
fi

BASTION_IP="$(python3 -c "import json; print(json.load(open('$TARGETS_FILE'))['bastion_public_ip'])")"
PUBLIC_IPS="$(python3 -c "import json; print(' '.join(json.load(open('$TARGETS_FILE'))['app_public_ips']))")"
PRIVATE_IPS="$(python3 -c "import json; print(' '.join(json.load(open('$TARGETS_FILE'))['app_private_ips']))")"

SSH_OPTS=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new)
if [[ -n "$PUBLIC_IPS" ]]; then
  TARGETS="$PUBLIC_IPS"
else
  if [[ -z "$BASTION_IP" ]]; then
    echo "No public VM IPs and no bastion_public_ip found."
    exit 1
  fi
  TARGETS="$PRIVATE_IPS"
  SSH_OPTS+=(-J "vmadmin@${BASTION_IP}")
fi

first=1
for HOST in $TARGETS; do
  echo "==> Deploying to vmadmin@${HOST}..."
  ssh "${SSH_OPTS[@]}" "vmadmin@${HOST}" "cloud-init status --wait"

  tar -C "$ROOT_DIR" --exclude='__pycache__' --exclude='*.pyc' --exclude='.env*' \
    -czf - app scripts/init_ydb.py | \
    ssh "${SSH_OPTS[@]}" "vmadmin@${HOST}" "mkdir -p /opt/takemyticket && tar -C /opt/takemyticket -xzf -"

  scp "${SSH_OPTS[@]}" "$ENV_FILE" "vmadmin@${HOST}:/tmp/takemyticket.env"

  ssh "${SSH_OPTS[@]}" "vmadmin@${HOST}" "bash -s" <<EOF
set -euo pipefail
sudo mv /tmp/takemyticket.env /etc/takemyticket/app.env
sudo chmod 640 /etc/takemyticket/app.env
sudo chown root:www-data /etc/takemyticket/app.env

if [[ ! -d /opt/takemyticket/venv ]]; then
  python3 -m venv /opt/takemyticket/venv
fi
/opt/takemyticket/venv/bin/pip install --upgrade pip
/opt/takemyticket/venv/bin/pip install -r /opt/takemyticket/app/requirements.txt

sudo chown -R www-data:www-data /opt/takemyticket/app
if [[ "$first" -eq 1 ]]; then
  set -a
  source /etc/takemyticket/app.env
  set +a
  /opt/takemyticket/venv/bin/python /opt/takemyticket/scripts/init_ydb.py
fi

sudo systemctl enable --now takemyticket
sudo systemctl restart takemyticket
curl -fsS http://localhost/health
EOF
  first=0
done

echo "==> Deployment completed!"
