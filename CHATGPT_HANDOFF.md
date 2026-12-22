# Ruri - ChatGPT Handoff

Prepared: 2026-12-22
Repository: https://github.com/jeshnavvelagapudi07/llm
Branch: `main`
Current commit: `112bfb353a5a1e59d8fadc2e8808a7110cc4e2d2`

This file is the complete starting context for moving the Ruri project to ChatGPT. It covers what we are building, what is already built, how it was built, the conversation and decisions so far, what remains, and a prompt you can paste into ChatGPT.

Do not put API keys, SSH private keys, Vault values, or other secrets in this file or in a ChatGPT chat. Upload this file and give ChatGPT the repository (public GitHub URL or a zip of the repo). For private access, use ChatGPT's GitHub connector instead of pasting tokens.

---

## 1. What we are trying to build

Ruri is a self-hosted, bilingual English/Japanese, general-purpose ChatGPT-style web application.

The central requirement is ownership: answers, retrieval, agent tool use, and image generation must come from our own self-hosted stack. The site must not call a third-party LLM API, hosted answer service, or external model provider to produce responses.

### Product requirements

- Works like a general ChatGPT-style assistant on any topic, not only Japanese job hunting.
- Replies naturally in English when the user writes English, and in Japanese when the user writes Japanese.
- Japanese job hunting is one useful preset/use case, not the limit of the product.
- Chat UI with streaming replies, saved conversations, rename/delete, themes/settings, Markdown, sources, tool activity, attachments, and image results.
- Retrieval-augmented generation (RAG) over user-uploaded documents with citations.
- Agent loop that can call tools: document search, web search, image generation, and current time.
- Image generation from text prompts.
- Web search for current information; SearXNG first, with a Wikipedia fallback.
- Self-hosted open-weights LLM served by llama.cpp. No external answer API.
- Publicly deployable.
- As close to free as possible for a student project; the user owns an ASUS TUF A15 laptop with Ryzen 7 and an RTX 4050 (6 GB VRAM).
- Originally planned as a 6-day project.
- Later request: store each user's data separately and allow training on chats/data supplied by users, with explicit user control.

### Non-negotiables

1. Do not route answers through another company's model API.
2. Do not replace the answer pipeline with a hosted search answer tool.
3. The deployed product must run our own model stack.
4. Keep the app usable on phone and desktop.
5. Be honest about what is built, tested, and still blocked.
6. No secrets in source files, logs, handoff text, or chat prompts.

---

## 2. Current status snapshot

### What is working and present in the repo

- Complete application code under `src/` and `backend/app/`.
- FastAPI backend with SSE chat streaming, conversation CRUD, preferences, document upload/RAG, image route, web search, and health endpoint.
- Local `llama.cpp` setup for `Qwen2.5-3B-Instruct` in Q4_K_M GGUF format.
- Local RAG embedder: `mochiya98/ruri-v3-130m-onnx`.
- Agent tool loop with `search_documents`, `web_search`, `generate_image`, and `get_current_time`.
- Image generation through `stabilityai/sd-turbo` (local or remote Modal image service).
- Next.js frontend with English/Japanese UI strings, responsive layout, Markdown, streaming, sources, tool chips, conversation sidebar, settings, document upload, and image display.
- Evaluation set: 12 bilingual prompts in `evals/prompts.jsonl`.
- Stored baseline result: `evals/results/baseline-qwen2.5-3b.json`.
- Dataset downloader: 30,026 bilingual SFT rows from Databricks Dolly 15k (English) and its Japanese translation.
- LoRA/QLoRA fine-tuning script with CPU smoke test, config JSON support, metrics output, resume, merge, and Modal wrapper.
- Deployment assets for Oracle Cloud Always Free (Caddy, systemd units, setup script), SearXNG Docker config, and Modal image service.
- README with local setup, training, evaluation, and deployment instructions.

### Current verification status

Checks run on 2026-12-22 against the current tree:

- `backend/.venv/bin/python -m pytest -q` -> 24 passed, 1 dependency warning (urllib3 optional PySocks warning), exit 0.
- `npm run -s typecheck` -> exit 0.
- Earlier production build: `NEXT_DIST_DIR=.next/check bun run build` -> exit 0.
- Earlier live eval against the local stack: 11/12 passed (91.7%, threshold 60%). The remaining miss was `ja-math` (answered 32 instead of 42).
- Stored baseline result file: 9/12 passed (75%); misses are `en-math`, `ja-math`, and `ja-keigo`. The stored file records a live baseline from Qwen2.5-3B and is the artifact committed in the repo.

Trust the committed code and rerun commands yourself before making new claims. The eval set is small, so treat 11/12 or 9/12 as a smoke-level signal, not a broad quality guarantee.

### What is not done or not available yet

- Full LoRA/QLoRA fine-tune of Qwen2.5-3B has not run. Only the Qwen2.5-0.5B CPU smoke test and dataset preparation were done. Full training needs the user's RTX 4050 laptop or a remaining GPU (for example Modal with the user's token).
- Public deployment is not live. Oracle setup files exist, but no user-owned VM, domain, SSH access, or host credentials have been provided. Firebase/Google Cloud was discussed; Firebase Hosting/App Hosting alone cannot run the self-hosted model and image stack for free, and GPU/Cloud Run would need billing.
- Real user accounts do not exist. Current separation uses an anonymous client ID stored in browser localStorage and sent as `X-Client-Id`; it is per-browser scoping, not authentication or account security.
- Opt-in export of chats into training data and per-user training consent have not been built.
- The provider for real auth (Firebase Auth or another option) has not been chosen or configured.
- No CI workflow has been added.

---

## 3. Architecture

```text
Browser (Next.js 16 App Router, TypeScript)
  |
  |  HTTP + SSE
  v
FastAPI backend (Python 3.11, SQLite)
  |-- /api/health
  |-- /api/chat                 streaming agent loop
  |-- /api/conversations        list/get/rename/delete
  |-- /api/preferences          theme, language, web search, persona
  |-- /api/documents            upload/list/delete + RAG index
  |-- /api/images               generate/fetch
  |
  |-- llama.cpp llama-server    Qwen2.5-3B-Instruct Q4_K_M (local GGUF)
  |-- ONNX embedder             ruri-v3-130m-onnx, served in-process
  |-- SQLite                    clients, conversations, messages, documents,
  |                             chunks, images
  |-- SearXNG (optional)        self-hosted web search
  |     `-- Wikipedia fallback  when SearXNG is unavailable
  `-- SD-Turbo image service    local diffusers or Modal endpoint
```

### Model and provider decisions

- Primary chat model: `Qwen2.5-3B-Instruct`, Q4_K_M GGUF, served locally by llama.cpp through an OpenAI-compatible HTTP interface.
- Fine-tune plan: LoRA/QLoRA adapter on bilingual instruction data; merge or convert the adapter to GGUF for llama.cpp.
- Embeddings: `mochiya98/ruri-v3-130m-onnx`, local ONNX inference. Japanese-capable, no external embedding API.
- Image model: `stabilityai/sd-turbo` with 2 inference steps; runs locally or on a Modal T4 endpoint.
- Web search: self-hosted SearXNG with Wikipedia REST fallback. Retrieved pages are treated as untrusted data and fetched with private-network protection.
- No fallback to OpenAI, Anthropic, OpenRouter, or any other hosted LLM provider is allowed for product answers.

### Backend modules

- `backend/app/main.py` - FastAPI app factory, routes, SSE encoding, client ID extraction, rate limiting, dependencies.
- `backend/app/agent.py` - tool schemas, agent step loop (`agent_max_steps` default 5), source collection, streaming events, tool trace logging.
- `backend/app/llm.py` - llama.cpp OpenAI-compatible client with timeout, streaming, and health handling.
- `backend/app/rag.py` - document indexing and hybrid retrieval: cosine similarity from ONNX embeddings (90%) plus lexical score (10%), threshold filtering, top-k chunks.
- `backend/app/chunking.py` - structure-aware text chunking with overlap.
- `backend/app/embeddings.py` - ONNX embedder wrapper.
- `backend/app/web_search.py` - SearXNG search and page fetch, Wikipedia fallback, SSRF/private-address guard.
- `backend/app/images.py` - local or remote image generation, SD-Turbo pipeline, prompt validation, image storage.
- `backend/app/safety.py` - image prompt validation, language detection helpers, current-time context.
- `backend/app/prompts.py` and `backend/app/prompts/system.md` - versioned system prompt and instructions for language, citations, tools, honesty, and untrusted retrieved content.
- `backend/app/db.py` - SQLite schema and queries scoped by `client_id`.
- `backend/app/schemas.py` - Pydantic request/response models.
- `backend/app/rate_limit.py` - per-client rate limits for chat, upload, and image routes.
- `backend/app/config.py` - settings loaded from environment.

### Frontend modules

- `src/app/page.tsx`, `src/app/layout.tsx`, `src/app/globals.css` - app shell and design system.
- `src/components/ChatApp.tsx` - main state, SSE chat loop, image requests, conversations, errors.
- `src/components/ChatView.tsx` - message rendering, welcome state, streaming status.
- `src/components/Composer.tsx` - input, attachments, image mode/aspect ratio, send controls.
- `src/components/Markdown.tsx` - Markdown rendering including code blocks and citations.
- `src/components/Sidebar.tsx` - conversation list, rename, delete, new chat.
- `src/components/SettingsModal.tsx` - language, theme, web search mode, persona, custom instructions.
- `src/components/SourceList.tsx` - document and web citations.
- `src/components/ToolChips.tsx` - visible tool activity.
- `src/lib/api.ts` - API client, SSE parsing, anonymous client ID in localStorage, `X-Client-Id` header.
- `src/lib/i18n.ts` - English/Japanese UI strings.
- `src/lib/types.ts` - shared types.

### Data isolation today

Every conversation, message, document, chunk, image, and preference row includes a `client_id`. The browser creates a random ID in localStorage and sends it in `X-Client-Id`. This gives separate data per browser profile, but it is not secure authentication: anyone who knows or supplies the same header value can access the data. Real accounts and authorization checks remain open work.

---

## 4. Training and evaluation pipeline

### Dataset

`backend/scripts/download_datasets.py` downloads and normalizes:

- `databricks/databricks-dolly-15k` (English)
- `kunishou/databricks-dolly-15k-ja` (Japanese)

Current prepared dataset: `backend/data/train/sft.jsonl`

- 30,026 rows total
- 15,011 English rows
- 15,015 Japanese rows
- No overlap with the 12 evaluation prompts

Each row has `messages` with a user and assistant turn, plus `lang` and `category`.

### Fine-tuning

`backend/scripts/train_lora.py` supports:

- Base model default: `Qwen/Qwen2.5-3B-Instruct`
- 4-bit QLoRA by default; `--no-4bit` for regular LoRA
- LoRA rank 16, alpha 32, dropout 0.05
- Target modules: all attention and MLP projection matrices
- Configurable epochs, batch size, gradient accumulation, learning rate, max length, max steps, seed
- `--dry-run` dataset validation
- `--resume`, checkpointing, metrics JSON, `--merge`, `--device`, `--config`
- CPU smoke test was run with Qwen2.5-0.5B-Instruct for 2 steps: exit 0, 4.4M trainable parameters, adapter written.
- Smoke outputs: `evals/results/lora-smoke-config.json`, `evals/results/lora-smoke-metrics.json`.

Full 3B training is still open. The intended route is either the user's RTX 4050 with `backend/requirements-train.txt`, or `modal/train_lora.py` on an A10G with the user's Modal account.

### Evaluation

`backend/scripts/eval_model.py` calls the running backend's `/api/chat` SSE endpoint using only the Python standard library.

Prompts cover:

- Capitals in English and Japanese
- Arithmetic in English and Japanese
- Translation both directions
- Technical definitions (kernel, syscall, recursion)
- Japanese keigo
- Resume/job-related response
- General gold question

Checks support language detection, required substrings, forbidden substrings, and maximum answer length. Exit code is 0 when pass rate meets `--min-pass-rate` (default 0.6).

The 12-prompt set is too small for launch quality. Expanding it is an open task.

---

## 5. Deployment assets

- `deploy/oracle/setup.sh` - installer for Ubuntu 22.04/24.04; installs packages, builds llama.cpp, downloads GGUF, sets up backend venv, SearXNG, frontend build, systemd, Caddy.
- `deploy/oracle/ruri-llama.service` - llama.cpp service.
- `deploy/oracle/ruri-backend.service` - FastAPI service.
- `deploy/oracle/ruri-web.service` - Next.js service.
- `deploy/oracle/Caddyfile` - reverse proxy with SSE-friendly buffering settings.
- `deploy/searxng/docker-compose.yml` and `settings.yml` - self-hosted search on localhost.
- `modal/image_server.py` - SD-Turbo service on Modal T4 with token protection.
- `modal/train_lora.py` - Modal A10G training wrapper.
- `deploy/README.md` - quick deployment steps.

Public deploy is blocked on user-owned infrastructure: an Oracle Cloud Always Free VM, domain/DNS, and SSH key, or an alternative host with enough resources. Do not pretend the site is public until a real HTTPS URL answers `/api/health` and a real chat request works.

---

## 6. How the work was done

1. Started from the user's background and job-search goal, then converged on a self-hosted ChatGPT-style product.
2. Defined constraints: free/student budget, 6-day target, bilingual English/Japanese, own LLM, no external answer API, image generation, RAG, agent tools, public deployability.
3. Built the FastAPI backend first with local model, SQLite, streaming SSE, RAG, agent loop, image route, and web search.
4. Built the Next.js frontend with responsive layout, bilingual UI, streaming chat, sources, tool chips, attachments, and settings.
5. Added safety and operational pieces: rate limits, prompt-injection handling for retrieved content, SSRF protection, image prompt validation, health checks, logging.
6. Wrote automated backend tests with a fake local model stack in `backend/tests/` and validated the frontend with TypeScript and production builds.
7. Added a 12-prompt bilingual eval and recorded baseline results.
8. Added dataset download, normalized 30,026 rows, built the LoRA script and Modal wrappers, and smoke-tested fine-tuning on CPU.
9. Added Oracle/SearXNG/Modal deployment files and documentation.
10. Committed in two commits:
    - `ae3db2b` - initial complete app, backend, frontend, eval, deploy, and Modal files.
    - `112bfb3` - CPU smoke/config/metrics support in LoRA script, eval results, root pytest config.
11. Pushed `main` to `https://github.com/jeshnavvelagapudi07/llm.git` after the user supplied a write-capable GitHub token.

### Checks already observed

- Backend pytest suite: 24 tests cover health/degraded model, preferences, document upload + RAG citation, language directive, web search sources, conversation rename/delete, unknown conversation handling, upload validation, image generation/failure/validation, chat rate limiting, blank-message validation, chunking, lexical scoring, RAG ranking, language detection, system prompt rendering, image prompt validation, SearXNG fetch, Wikipedia fallback, web search failure, and private-network fetch refusal.
- TypeScript check and production build passed previously.
- Live evaluation passed 11/12 on the local stack; stored baseline file records 9/12.

### Known tooling note

Earlier automated browser checks failed inside the check wrapper with a URL-validation error even though the app rendered in manual screenshots. That was a harness issue, not an application bug. When changing UI, still re-render at 390px phone width and 1280px desktop width and check overflow, clipping, overlap, and contrast.

---

## 7. Conversation history and decisions

This is a compact reconstruction of the chat's request-and-outcome trail. It preserves every product decision and user constraint from the conversation; raw internal tool logs and hidden system messages are not part of the transcript.

1. **User introduced themselves and supplied a resume.**
   - Final-year B.Tech CSE student, applying for system, software, and forward-deployed engineer roles.
   - Assistant extracted profile details and saved them as user context.

2. **User asked whether they had unlimited tokens.**
   - Assistant explained usage is measured in credits and pointed to Settings > Billing & plan for the actual account balance; quoted current plans.

3. **User asked for strong organizational project ideas that create and use an asset.**
   - Assistant proposed several project directions.

4. **User asked about creating an agent like Opus 5.5.**
   - Assistant explained the difference between training a frontier model and building an agent harness around a model.

5. **User asked for a ChatGPT-like website with our own agent and our own LLM.**
   - Assistant confirmed the website and agent are doable, with honest limits on training a model from scratch.

6. **User set 6-day, free project constraints and mentioned ASUS TUF A15 with RTX 4050.**
   - Assistant explained training constraints and proposed a self-hosted open-weights route.

7. **User added Japanese-language support and image generation, and repeated no external LLM API key.**
   - Scope expanded to a bilingual assistant with local image generation.

8. **User required public deployment and no third-party answer tools or online models.**
   - Assistant confirmed every response and image must come from our own self-hosted stack.

9. **User asked about RAG connected to agents.**
   - Assistant designed retrieval as a tool inside the agent loop.

10. **User asked for a complete plan, sites, and end-product description.**
    - Assistant produced the full architecture and 6-day build order.

11. **User clarified the product is general-purpose and bilingual, not Japan-jobs-only; it should answer anything, search the web, and generate images.**
    - That became the final scope: Ruri as a general English/Japanese ChatGPT-style assistant.

12. **User created the `llm` repository and gave full permission to build.**
    - Repository was checked as public and empty.
    - Assistant built the backend, frontend, tests, eval, training and deploy assets.

13. **User asked for overnight autonomous work.**
    - Over the run, the app was implemented and tested, pending work was committed, and the repo was pushed once a write-capable token arrived.
    - Two earlier GitHub tokens were read-only; the third token allowed the push.

14. **User asked what was done overnight.**
    - Assistant reported commit `ae3db2b`, backend tests, typecheck, build, eval baseline, and open deploy/training needs.

15. **User asked where Vault is and saved new GitHub tokens.**
    - Push succeeded with the write-capable token.

16. **User asked to continue, then to fine-tune.**
    - Assistant reran live eval: 11/12 passed; miss was Japanese arithmetic.
    - Downloaded and prepared 30,026 SFT rows; added CPU smoke test, config/metrics JSON, and baseline result; updated README.
    - Full 3B fine-tune still needs a GPU.

17. **User asked what to do next and whether Firebase could replace Oracle.**
    - Assistant explained Firebase can host the site but cannot run the self-hosted LLM and SD-Turbo stack for free as a replacement.
    - Oracle Always Free VM remains the free self-hosted deployment route; Firebase Auth remains a possible auth provider.

18. **User asked to finish checks and later to commit and push every change without asking permission.**
    - Root `pytest.ini` was added so tests run from either root or `backend/`.
    - Commit `112bfb3` was pushed to `main`.
    - Assistant listed the user-side blockers: GPU or Modal token for full training, host/SSH/domain for public deploy, Firebase project for accounts.

19. **User asked for a file to move the whole project to ChatGPT, including project goals, progress, methodology, conversation, next steps, and a prompt.**
    - This file is the result.

---

## 8. What to do next

Work in this order. Confirm the real state first; do not assume a claim in this file replaces reading the current code.

### Step 1: Verify locally

On a machine with the repo:

```bash
backend/.venv/bin/python -m pytest -q
npm run -s typecheck
```

For the full local stack, follow `README.md`. The main services are:

- llama.cpp server with the Qwen2.5-3B-Instruct Q4_K_M GGUF model on port 8080.
- FastAPI backend on port 8000 with `PLACEHOLDER` values filled from environment variables, never committed.
- Next.js frontend on port 3000.

Check `/api/health`, then send one real bilingual chat request, one document upload + cited question, one image request, and one web-search question.

### Step 2: Run the real fine-tune and evaluate before/after

Options:

- On the user's ASUS TUF RTX 4050 (6 GB VRAM), install `backend/requirements-train.txt` with a matching CUDA PyTorch wheel, then run the QLoRA script.
- On Modal A10G, with the user's Modal token, use `modal/train_lora.py`.

Required result:

- Adapter or merged model saved.
- Convert to GGUF or pass the converted LoRA to llama-server.
- Rerun `backend/scripts/eval_model.py` against the fine-tuned model.
- Save new results under `evals/results/` and compare with the Qwen2.5-3B base result.
- Watch especially for regressions in factual accuracy, language matching, and Japanese arithmetic/keigo.

### Step 3: Deploy publicly

Provide the user with a concrete host path. The existing free path is Oracle Cloud Always Free Ampere A1 (4 OCPU / 24 GB RAM) plus a domain and optional Modal image endpoint.

What is needed from the user:

- A VM public IP and SSH access (or a host account with SSH).
- A domain/DNS A record, or an acceptable IP/HTTP staging setup.
- Confirmation to run the deployment on their behalf.

After deployment, verify from outside the machine:

- `https://<domain>/api/health` returns healthy.
- The home page loads on phone and desktop.
- Streaming English chat, Japanese chat, document RAG with citations, web search, and image generation all work.
- TLS and Caddy SSE flushing are correct.

Do not declare deployment complete from configuration files alone.

### Step 4: Add real accounts and user-controlled training data

Current state is anonymous browser-level separation only. Implement:

- Real authentication (Firebase Auth is one candidate; choose after checking cost and deployment fit).
- Replace trust in `X-Client-Id` with server-verified account identity.
- Enforce ownership on conversations, documents, chunks, images, preferences, and exports.
- Per-user storage and deletion controls.
- Explicit opt-in consent before exporting chats for training.
- Export format compatible with `backend/scripts/train_lora.py`.
- Never train on user data silently; record consent and allow opt-out/delete.

### Step 5: Strengthen evaluation and quality

- Expand beyond 12 prompts to a meaningful bilingual set covering general knowledge, arithmetic, translation, keigo, coding, RAG no-answer behavior, citation correctness, web-search freshness, image prompt handling, safety, and prompt injection in retrieved content.
- Report accuracy, latency, and cost per eval run.
- Add regression thresholds and commit result artifacts.
- Keep test doubles only in unit tests; real evals must call the real model.

### Step 6: Production hardening

- Backups and retention for SQLite or migration to a stronger database if usage grows.
- Auth-aware and IP-aware rate limits.
- Upload size/type limits and malware/abuse handling.
- HTTPS-only cookies, CSRF considerations for auth, security headers.
- Structured logs for model, tokens, latency, tools, and errors without leaking user secrets.
- Monitoring and restart policies.
- Clear privacy policy and terms for public users.

---

## 9. Ready-to-paste prompt for ChatGPT

Copy the text below into ChatGPT after giving it this file and access to the repository. Replace the bracketed placeholders before sending.

```text
You are taking over the Ruri project as a senior full-stack AI engineer. Ruri is a self-hosted, bilingual English/Japanese ChatGPT-style web app with its own local LLM, local RAG, an agent tool loop, web search, and image generation.

Repository: https://github.com/jeshnavvelagapudi07/llm
Branch: main
Current handoff commit: 112bfb353a5a1e59d8fadc2e8808a7110cc4e2d2
Attached handoff file: CHATGPT_HANDOFF.md

First, read CHATGPT_HANDOFF.md and inspect the actual repository files. Do not rely only on the handoff summary. Before proposing changes, report:
1. The actual files and architecture you see.
2. Current test/typecheck/eval status.
3. What is already implemented versus still missing.
4. Any mismatch between CHATGPT_HANDOFF.md and the repository.

Non-negotiable product constraints:
- Answers, retrieval, agent tools, and image generation must come from our own self-hosted stack.
- Do not add or route through OpenAI, Anthropic, OpenRouter, or any external LLM/answer API.
- The assistant must be general-purpose and bilingual in English and Japanese, not limited to Japanese job hunting.
- The product must be deployable publicly.
- Never put API keys, tokens, SSH keys, or Vault values in files, logs, commits, or chat.
- Do not fabricate test results, deployment success, or model quality.

Current known state:
- Backend: FastAPI + SQLite + SSE chat + RAG + agent loop + image route + web search.
- Frontend: Next.js 16 App Router + TypeScript, responsive, bilingual UI.
- Local model: Qwen2.5-3B-Instruct Q4_K_M served by llama.cpp.
- Embeddings: local ruri-v3-130m-onnx.
- Images: stabilityai/sd-turbo locally or via Modal.
- Training data: 30,026 bilingual SFT rows prepared; LoRA script and CPU smoke test exist; full 3B fine-tune is not done.
- Eval: 12 prompts; stored baseline 9/12, earlier live rerun 11/12.
- Deployment: Oracle/SearXNG/Modal assets exist, but no public deployment is live.
- Accounts: only anonymous client_id separation today; real auth and opt-in training export are not built.

Your working rules:
- Work in small, verifiable steps.
- Read code before editing it.
- Run the relevant tests after each change and report real command results.
- Preserve existing user work and do not edit tests just to make them pass.
- Ask me only when you need access, credentials, a host, or a decision only I can make.
- If something is blocked, finish everything that is not blocked and state the exact remaining step.
- When you change code in a repo you can access, commit with a clear message if I have authorized commits.

Start with this plan:
1. Audit the repository against this handoff and report the true current state.
2. Identify the highest-priority next task from the handoff, including whether full fine-tuning, public deployment, or auth/data isolation should come first, with reasoning and cost.
3. Execute the first small verified step and show me the exact files changed and checks run.
4. Then continue through the remaining handoff steps unless you need something from me.

My environment and access right now:
- GitHub repo access: [describe whether you connected the repo or uploaded a zip]
- GPU/training access: [RTX 4050 laptop / Modal token / none yet]
- Deployment access: [Oracle VM + domain + SSH / none yet]
- Auth choice: [Firebase / undecided / other]
- Anything already running: [describe]

Reply first with the audit and the recommended next step, not with a generic restatement of this prompt.
```

---

## 10. Key commands reference

Backend tests from repo root:

```bash
backend/.venv/bin/python -m pytest -q
```

Backend tests from backend directory:

```bash
cd backend && .venv/bin/python -m pytest -q
```

Frontend typecheck:

```bash
npm run -s typecheck
```

Production build:

```bash
NEXT_DIST_DIR=.next/check bun run build
```

Dataset validation:

```bash
backend/.venv/bin/python backend/scripts/train_lora.py --dry-run
```

Live eval while the backend is running:

```bash
backend/.venv/bin/python backend/scripts/eval_model.py \
  --base-url http://127.0.0.1:8000 \
  --output evals/results/current.json
```

CPU smoke fine-tune:

```bash
backend/.venv/bin/python backend/scripts/train_lora.py \
  --base-model Qwen/Qwen2.5-0.5B-Instruct \
  --max-steps 2 \
  --device cpu \
  --output backend/data/train/lora-smoke
```

Deployment quick reference: see `deploy/README.md` and `README.md`.
