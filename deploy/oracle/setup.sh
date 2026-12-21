#!/usr/bin/env bash
# One-shot installer for Ruri on a fresh Ubuntu 22.04/24.04 server.
# Oracle Cloud "Always Free" Ampere A1 (4 cores / 24 GB RAM, arm64) fits everything
# except local Stable Diffusion; point IMAGE_BACKEND=remote at modal/image_server.py.
#
#   RURI_DOMAIN=chat.example.com REPO_URL=https://github.com/jeshnavvelagapudi07/llm.git \
#     sudo -E bash deploy/oracle/setup.sh
#
# What it sets up under /opt/ruri:
#   llama.cpp llama-server (Qwen2.5-3B-Instruct Q4_K_M)  -> 127.0.0.1:8080
#   FastAPI backend                                      -> 127.0.0.1:8000
#   Next.js frontend                                     -> 127.0.0.1:3000
#   SearXNG in Docker                                    -> 127.0.0.1:8081
#   Caddy (HTTPS on 80/443)                              -> public domain
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "Run with sudo (sudo -E bash deploy/oracle/setup.sh)" >&2
  exit 1
fi

RURI_DOMAIN="${RURI_DOMAIN:-}"
REPO_URL="${REPO_URL:-https://github.com/jeshnavvelagapudi07/llm.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/ruri}"
RUN_USER="${RUN_USER:-ruri}"
MODEL_FILE="${MODEL_FILE:-Qwen2.5-3B-Instruct-Q4_K_M.gguf}"
MODEL_URL="${MODEL_URL:-https://huggingface.co/bartowski/Qwen2.5-3B-Instruct-GGUF/resolve/main/${MODEL_FILE}}"
THREADS="${THREADS:-$(nproc)}"

if [[ -z "$RURI_DOMAIN" ]]; then
  echo "Set RURI_DOMAIN to the hostname whose DNS A record points at this server, e.g. RURI_DOMAIN=chat.example.com" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "== installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y curl ca-certificates gnupg git build-essential cmake python3 python3-venv python3-pip docker.io docker-compose-v2 unzip

if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    >> /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  apt-get install -y caddy
fi

if ! command -v bun >/dev/null 2>&1; then
  echo "== installing bun"
  curl -fsSL https://bun.sh/install | BUN_INSTALL=/usr/local bash
  command -v bun >/dev/null 2>&1 || ln -sf /usr/local/bin/bun /usr/local/bin/bun
fi

if ! id "$RUN_USER" >/dev/null 2>&1; then
  echo "== creating service user $RUN_USER"
  useradd --system --create-home --home-dir "$INSTALL_DIR" --shell /usr/sbin/nologin "$RUN_USER"
fi

echo "== fetching repository"
mkdir -p "$INSTALL_DIR"
if [[ -d "$INSTALL_DIR/repo/.git" ]]; then
  git -C "$INSTALL_DIR/repo" pull --ff-only
else
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR/repo"
fi

echo "== building llama.cpp"
if [[ ! -x "$INSTALL_DIR/bin/llama-server" ]]; then
  if [[ ! -d "$INSTALL_DIR/llama.cpp/.git" ]]; then
    git clone --depth 1 https://github.com/ggml-org/llama.cpp "$INSTALL_DIR/llama.cpp"
  fi
  cmake -S "$INSTALL_DIR/llama.cpp" -B "$INSTALL_DIR/llama.cpp/build" \
    -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF
  cmake --build "$INSTALL_DIR/llama.cpp/build" -j "$THREADS" --target llama-server
  mkdir -p "$INSTALL_DIR/bin"
  install -m 0755 "$INSTALL_DIR/llama.cpp/build/bin/llama-server" "$INSTALL_DIR/bin/llama-server"
fi

echo "== downloading model $MODEL_FILE"
mkdir -p "$INSTALL_DIR/models"
if [[ ! -s "$INSTALL_DIR/models/$MODEL_FILE" ]]; then
  curl -L --retry 5 --retry-delay 5 -C - -o "$INSTALL_DIR/models/$MODEL_FILE" "$MODEL_URL"
fi

echo "== installing backend into virtualenv"
if [[ ! -x "$INSTALL_DIR/repo/backend/.venv/bin/python" ]]; then
  python3 -m venv "$INSTALL_DIR/repo/backend/.venv"
fi
"$INSTALL_DIR/repo/backend/.venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/repo/backend/.venv/bin/pip" install -r "$INSTALL_DIR/repo/backend/requirements.txt"

if [[ ! -f "$INSTALL_DIR/repo/.env" ]]; then
  echo "== writing .env from .env.example"
  cp "$INSTALL_DIR/repo/.env.example" "$INSTALL_DIR/repo/.env"
  chmod 600 "$INSTALL_DIR/repo/.env"
  echo "   edit $INSTALL_DIR/repo/.env to set IMAGE_BACKEND=remote and your IMAGE_SERVICE_URL / token."
fi

echo "== starting SearXNG"
mkdir -p "$INSTALL_DIR/searxng"
cp "$INSTALL_DIR/repo/deploy/searxng/docker-compose.yml" "$INSTALL_DIR/searxng/"
cp "$INSTALL_DIR/repo/deploy/searxng/settings.yml" "$INSTALL_DIR/searxng/"
if grep -q 'change-me' "$INSTALL_DIR/searxng/settings.yml"; then
  secret="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i "s/change-me/$secret/" "$INSTALL_DIR/searxng/settings.yml"
fi
( cd "$INSTALL_DIR/searxng" && docker compose up -d )

echo "== building frontend"
( cd "$INSTALL_DIR/repo" && bun install --frozen-lockfile && BACKEND_URL=http://127.0.0.1:8000 bun run build )

chown -R "$RUN_USER:$RUN_USER" "$INSTALL_DIR/repo" "$INSTALL_DIR/models" "$INSTALL_DIR/bin" "$INSTALL_DIR/searxng"

echo "== installing systemd services"
for unit in ruri-llama ruri-backend ruri-web; do
  sed -e "s|__INSTALL_DIR__|$INSTALL_DIR|g" -e "s|__RUN_USER__|$RUN_USER|g" \
    "$SCRIPT_DIR/$unit.service" > "/etc/systemd/system/$unit.service"
done
systemctl daemon-reload
systemctl enable --now ruri-llama.service ruri-backend.service ruri-web.service

echo "== configuring Caddy for $RURI_DOMAIN"
sed "s|__DOMAIN__|$RURI_DOMAIN|g" "$SCRIPT_DIR/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl enable caddy
systemctl reload caddy || systemctl restart caddy

echo
echo "Ruri is starting. Check:"
echo "  systemctl status ruri-llama ruri-backend ruri-web caddy"
echo "  curl -s http://127.0.0.1:8000/api/health"
echo "  curl -sI https://$RURI_DOMAIN"
echo "Remember to open TCP 80 and 443 in the cloud firewall (Oracle VCN security list"
echo "and the instance's iptables; see deploy/README.md)."
