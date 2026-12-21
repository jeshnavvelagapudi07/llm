# Deploying Ruri

The full walkthrough is in the top-level [README](../README.md#deploy-it-publicly-oracle-cloud-always-free--modal).
Quick reference for an Ubuntu 22.04/24.04 VM (Oracle Cloud Always Free Ampere A1 works):

```bash
# 1. DNS A record for your domain -> VM public IP
# 2. VCN security list: allow TCP 80 and 443 from 0.0.0.0/0
# 3. If the image ships default-deny iptables:
sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
sudo apt-get install -y iptables-persistent && sudo netfilter-persistent save
# 4. Installer (as root, from a clone of this repo):
git clone https://github.com/jeshnavvelagapudi07/llm.git ruri-src
RURI_DOMAIN=chat.example.com sudo -E bash ruri-src/deploy/oracle/setup.sh
# 5. For image generation, deploy modal/image_server.py and set IMAGE_BACKEND=remote in
#    /opt/ruri/repo/.env, then: sudo systemctl restart ruri-backend
# 6. Verify
curl -s https://chat.example.com/api/health
```

Files:

- `oracle/setup.sh` — installs packages, builds llama.cpp, downloads the GGUF model, creates the backend venv, starts SearXNG (Docker), builds the frontend, installs systemd units and configures Caddy.
- `oracle/ruri-llama.service`, `oracle/ruri-backend.service`, `oracle/ruri-web.service` — systemd units.
- `oracle/Caddyfile` — reverse proxy template with SSE streaming (`flush_interval -1`).
- `searxng/docker-compose.yml`, `searxng/settings.yml` — self-hosted web search on `127.0.0.1:8081`.
