#!/usr/bin/env bash
set -Eeuo pipefail

export DEBIAN_FRONTEND=noninteractive

APP_NAME="personal-lora-backend"
APP_GROUP="personal_lora"
APP_USER="personal_lora"
APP_DIR="/opt/${APP_NAME}"
APP_HOME="/var/lib/${APP_NAME}"
SERVICE_FILE="/etc/systemd/system/${APP_NAME}.service"

apt-get update -y
apt-get upgrade -y
apt-get install -y \
  build-essential \
  ca-certificates \
  curl \
  libpq-dev \
  python3 \
  python3-dev \
  python3-pip \
  python3-venv \
  tar \
  unzip

if ! getent group "${APP_GROUP}" >/dev/null 2>&1; then
  groupadd --system "${APP_GROUP}"
fi

if ! id -u "${APP_USER}" >/dev/null 2>&1; then
  useradd \
    --system \
    --create-home \
    --home-dir "${APP_HOME}" \
    --gid "${APP_GROUP}" \
    --shell /usr/sbin/nologin \
    "${APP_USER}"
fi

rm -rf "${APP_DIR}"
mkdir -p "${APP_DIR}"
tar -xzf /tmp/personal-lora-backend.tar.gz -C "${APP_DIR}"
chown -R "${APP_USER}:${APP_GROUP}" "${APP_DIR}" "${APP_HOME}"

sudo -H -u "${APP_USER}" python3 -m venv "${APP_DIR}/.venv"
sudo -H -u "${APP_USER}" "${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip
sudo -H -u "${APP_USER}" "${APP_DIR}/.venv/bin/python" -m pip install -e "${APP_DIR}"

install -m 0644 /tmp/personal-lora-backend.service "${SERVICE_FILE}"
systemctl daemon-reload
