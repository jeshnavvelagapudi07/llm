# Ruri 瑠璃 — self-hosted bilingual AI assistant

Ruri is a ChatGPT-style web app that answers in **English and Japanese** on any topic using only
models and services you run yourself. There are no third-party AI APIs, no API keys to rent, and
nothing sends your prompts to someone else's model.

Everything is built from open, permissively licensed parts:

| Layer | What runs | Where |
| --- | --- | --- |
| Chat LLM | Qwen2.5-3B-Instruct (GGUF Q4_K_M) on llama.cpp `llama-server` | your machine / server |
| Fine-tune (optional) | LoRA adapter on Qwen2.5-3B-Instruct | your RTX 4050 or Modal GPU |
| RAG | `mochiya98/ruri-v3-130m-onnx` embeddings + SQLite vector store + citations | backend |
| Web search | self-hosted SearXNG + direct page fetch | your server |
| Agent | native tool-calling loop (RAG, web search, calculator, date/time) | backend |
| Image generation | Stable Diffusion Turbo (sd-turbo) on diffusers, or your own GPU endpoint | local GPU or Modal |
| Frontend | Next.js 16 + React 19, bilingual EN/JA, light/dark | server |

## Features

- Streaming chat with markdown, syntax-highlighted code blocks and copy buttons
- English and Japanese UI and replies; follows the question's language or your chosen language
- Conversation history in a sidebar: search, rename, delete, new chat
- File upload (PDF, TXT, Markdown) -> chunked, embedded locally, retrieved as a tool with numbered citations
- Web search toggle (Auto / On / Off): SearXNG results, page fetch and source list
- Personas: default, tutor, engineer, Japan job-search helper
- Image mode: text-to-image with aspect ratios, stored and served by your backend
- Tool activity chips so you can see when the agent called RAG, search or calculator
- Rate limiting per client, upload size limits, private-address blocking for fetched URLs
- Responsive phone/tablet/desktop layout, dark mode, keyboard shortcuts

## Architecture

```
Browser
  |  (HTML/JS, /api/* rewritten to the backend)
  v
Next.js server  :3000  ── rewrite /api/* ──▶  FastAPI backend :8000
                                                ├──▶ llama-server :8080  (Qwen2.5-3B, OpenAI-compatible)
                                                ├──▶ SQLite backend/data/ruri.sqlite3 (chat, docs, embeddings, images metadata)
                                                ├──▶ ruri-v3-130m ONNX embedder (in-process, downloaded once)
                                                ├──▶ SearXNG :8081 (web search) + page fetcher
                                                └──▶ image service: in-process sd-turbo OR IMAGE_SERVICE_URL (modal/image_server.py)
```

The agent decides per message whether to call `search_knowledge` (your uploaded documents),
`web_search` (only when the mode allows it), or `calculator`, then streams the answer with
sources and tool chips.

## Repository layout

```
src/                      Next.js frontend (app router, components, i18n, API client)
backend/app/              FastAPI backend (LLM client, agent loop, RAG, search, images, DB, safety)
backend/tests/            pytest suite (API + core units, fake LLM/image backends)
backend/scripts/          download_datasets.py, train_lora.py, eval_model.py
evals/prompts.jsonl       bilingual evaluation set (EN/JA, personas, math, translation)
deploy/oracle/            Ubuntu installer, systemd units, Caddyfile
deploy/searxng/           docker-compose + settings for self-hosted SearXNG
modal/image_server.py     sd-turbo endpoint for Modal's free GPU credits
modal/train_lora.py       optional LoRA training runner on Modal
.env.example              every setting, with safe defaults
```

## Run it locally

Requirements: Python 3.11+, Bun (or Node 20+), and a llama.cpp `llama-server` binary.

1. Get the model and start llama.cpp:

```bash
# macOS/Linux binary from https://github.com/ggml-org/llama.cpp/releases, or build from source
mkdir -p models && cd models
curl -L -o Qwen2.5-3B-Instruct-Q4_K_M.gguf \
  https://huggingface.co/bartowski/Qwen2.5-3B-Instruct-GGUF/resolve/main/Qwen2.5-3B-Instruct-Q4_K_M.gguf
cd ..
llama-server -m models/Qwen2.5-3B-Instruct-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8080 -c 8192 -t 4 --jinja --alias qwen2.5-3b-instruct
```

2. Backend:

```bash
cp .env.example .env          # edit if needed
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The RAG embedder (`mochiya98/ruri-v3-130m-onnx`) downloads automatically on first use, or
set `EMBEDDING_MODEL_PATH` / `EMBEDDING_TOKENIZER_PATH` to files you already have.

3. Frontend:

```bash
bun install
bun run dev            # http://localhost:3000, proxies /api to BACKEND_URL (default http://127.0.0.1:8000)
```

4. Optional image generation on a local GPU (`IMAGE_BACKEND=local`):

```bash
backend/.venv/bin/pip install -r backend/requirements-image.txt
```

On CPU it also works (bfloat16, about 7 GB RAM, roughly 10 s per 512 px image after a one-time load)
but a GPU is much faster.

### Web search

```bash
cd deploy/searxng
# set a random secret_key in settings.yml first
docker compose up -d
curl -s "http://127.0.0.1:8081/search?q=test&format=json" | head -c 200
```

Set `SEARXNG_URL=http://127.0.0.1:8081`. Without SearXNG the app still answers and can read a URL
you paste into a message; full search falls back to Wikipedia's API in the backend.

## Checks

```bash
cd backend && .venv/bin/python -m pytest -q      # API + core tests with fake model/image backends
bun run typecheck                                 # TypeScript, no emit
bun run build                                     # production build
.venv/bin/python scripts/eval_model.py           # live bilingual eval against :8000 (needs llama-server)
```

`eval_model.py` reads `evals/prompts.jsonl`, checks language, expected keywords and length per
prompt, prints a pass rate and exits non-zero below `--min-pass-rate` (default 0.6). Run it after
changing the prompt, model, adapter or sampling parameters.

## Making the LLM more yours: LoRA fine-tune

The base model is Qwen2.5-3B-Instruct. Fine-tuning a LoRA adapter on bilingual instruction data
teaches it your tone and Japanese style without retraining from scratch.

```bash
# 1. dataset: Databricks Dolly 15k (EN) + its Japanese translation, both CC BY-SA 3.0
python backend/scripts/download_datasets.py        # -> backend/data/train/sft.jsonl (~30k rows)
python backend/scripts/train_lora.py --dry-run     # validate the JSONL without touching a GPU

# 2. install training deps on the machine with the GPU
python -m pip install -r backend/requirements-train.txt

# 3. train (default = 4-bit QLoRA, fits an RTX 4050 6 GB; batch 1, grad accum 8)
python backend/scripts/train_lora.py --epochs 1 --output backend/data/train/lora-out
# on a machine without a GPU, a tiny CPU smoke test proves the pipeline and writes train_metrics.json
python backend/scripts/train_lora.py --device cpu --base-model Qwen/Qwen2.5-0.5B-Instruct \
  --max-steps 2 --grad-accum 1 --max-length 64 --output /tmp/lora-smoke

# 4. optional: merge adapter into fp16 weights (needs ~8 GB RAM/VRAM)
python backend/scripts/train_lora.py --merge --resume --output backend/data/train/lora-out
```

Run the result with llama.cpp:

- Adapter route: convert `lora-out` with llama.cpp's `convert_lora_to_gguf.py` and start
  `llama-server ... --lora lora-out/ruri-lora.gguf`.
- Merged route:

```bash
git clone https://github.com/ggml-org/llama.cpp && cd llama.cpp
pip install -r requirements/requirements-convert_hf_to_gguf.txt
python convert_hf_to_gguf.py ../backend/data/train/lora-out/merged --outfile ruri-f16.gguf
./build/bin/llama-quantize ruri-f16.gguf ruri-q4_k_m.gguf Q4_K_M
llama-server -m ruri-q4_k_m.gguf --host 127.0.0.1 --port 8080 -c 8192 --jinja --alias qwen2.5-3b-instruct
```

No local GPU? `modal/train_lora.py` runs the same script on a Modal A10G (free monthly credits):

```bash
pip install modal && modal token new
modal volume create ruri-train
modal volume put ruri-train backend/data/train/sft.jsonl /sft.jsonl
modal run modal/train_lora.py --epochs 1 --merge
modal volume get ruri-train lora-out backend/data/train/lora-out --force
```

## Image generation

- **Local**: `IMAGE_BACKEND=local`, `IMAGE_MODEL_ID=stabilityai/sd-turbo`. Needs
  `backend/requirements-image.txt`; uses fp16 weights on GPU and falls back to full weights if
  the fp16 variant is missing. The backend downloads sd-turbo from Hugging Face on first use.
- **Your own GPU on Modal**: `modal/image_server.py` serves the same sd-turbo model behind a
  token check.

```bash
pip install modal && modal token new
modal secret create ruri-image-secret RURI_IMAGE_TOKEN=<pick-a-long-random-token>
modal deploy modal/image_server.py
# it prints the web endpoint URL; append /generate
```

Then in `.env`: `IMAGE_BACKEND=remote`, `IMAGE_SERVICE_URL=https://...modal.run/generate`,
`IMAGE_SERVICE_TOKEN=<same token>`. Restart the backend and check `GET /api/health` reports
`"image_backend": "remote"`. The Modal app scales to zero when idle, so the first image after a
quiet period waits for a cold start.

## Deploy it publicly (Oracle Cloud Always Free + Modal)

Oracle's Always Free Ampere A1 instance (4 cores, 24 GB RAM, arm64) runs llama-server, the
backend, Next.js and SearXNG comfortably. Stable Diffusion needs a GPU, so pair it with the
Modal image endpoint above.

1. **Create the VM**: Oracle Cloud console -> Compute -> Instances -> Create. Shape
   `VM.Standard.A1.Flex` (4 OCPU, 24 GB RAM), image `Ubuntu 22.04` or `24.04`. Assign a reserved
   public IPv4. Note the public IP.
2. **DNS**: point an `A` record (for example `chat.yourdomain.com`) at that IP. Caddy will get
   the HTTPS certificate automatically once port 80/443 reach the VM.
3. **Firewall**: in the VCN Security List add ingress rules for TCP 80 and TCP 443 from
   `0.0.0.0/0`. On Ubuntu images that ship default-deny iptables also run:

```bash
sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
sudo apt-get install -y iptables-persistent && sudo netfilter-persistent save
```

4. **SSH in and run the installer**:

```bash
git clone https://github.com/jeshnavvelagapudi07/llm.git ruri-src
RURI_DOMAIN=chat.yourdomain.com sudo -E bash ruri-src/deploy/oracle/setup.sh
```

   It installs Caddy, Docker, Bun and build tools; builds llama.cpp; downloads
   `Qwen2.5-3B-Instruct-Q4_K_M.gguf`; creates `backend/.venv`; starts SearXNG; builds the
   frontend; installs and starts `ruri-llama`, `ruri-backend`, `ruri-web` services; and enables
   Caddy HTTPS for your domain.
5. **Enable the image backend**: edit `/opt/ruri/repo/.env` to set `IMAGE_BACKEND=remote`,
   `IMAGE_SERVICE_URL=...`, `IMAGE_SERVICE_TOKEN=...`, then
   `sudo systemctl restart ruri-backend`. To update code later:
   `cd /opt/ruri/repo && sudo git pull && sudo bun run build && sudo systemctl restart ruri-backend ruri-web`.
6. **Verify**:

```bash
curl -s https://chat.yourdomain.com/api/health
curl -sI https://chat.yourdomain.com
```

The deploy files live in `deploy/oracle/` (`setup.sh`, `ruri-llama.service`,
`ruri-backend.service`, `ruri-web.service`, `Caddyfile`) and `deploy/searxng/`.

Other hosts (any Ubuntu VPS, or a machine at home behind a tunnel) work the same way: run the
same four processes and put HTTPS in front.

## Configuration

All settings are environment variables listed with defaults in `.env.example`. The ones you are
most likely to touch:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://127.0.0.1:8080/v1` | your llama-server OpenAI-compatible endpoint |
| `LLM_MODEL` | `qwen2.5-3b-instruct` | model alias llama-server serves (`--alias`) |
| `LLM_API_KEY` | empty | optional bearer token if you put a proxy in front of llama-server |
| `DATA_DIR` | `data` | SQLite DB, uploaded documents and generated images (relative to `backend/`) |
| `SEARXNG_URL` | empty | your SearXNG base URL; enables web search |
| `IMAGE_BACKEND` | `local` | `local` (diffusers) or `remote` (your own endpoint) |
| `IMAGE_SERVICE_URL` / `IMAGE_SERVICE_TOKEN` | empty | remote image endpoint and shared token |
| `EMBEDDING_MODEL_PATH` / `EMBEDDING_TOKENIZER_PATH` | empty | use local ONNX files instead of downloading |
| `BACKEND_URL` | `http://127.0.0.1:8000` | where Next.js rewrites `/api/*` (read at build/start) |
| `CORS_ORIGINS` | empty | comma-separated extra origins for direct backend access |
| `RATE_LIMIT_*` | see file | per-client limits for general, chat, upload and image routes |

Secrets belong in the host environment or `.env` on the server (chmod 600); never commit `.env`.

## Known limits

- A 3–4B model is honest about being small: it is good for everyday questions, translation and
  drafting, weaker on deep reasoning or long coding tasks. The LoRA fine-tune and RAG help with
  style and facts you provide.
- Local CPU image generation is slow; use a GPU (your laptop or the Modal endpoint) for real use.
- The app has per-client rate limits but no user accounts; anyone with the link shares the same
  server. Put Caddy basic auth or an allowlist in front if you want it private.
- Fine-tuning scripts require a CUDA GPU and are not exercised by `pytest`; run `--dry-run` first
  to check your dataset.
