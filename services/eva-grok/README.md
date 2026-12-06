# Eva -> Grok service

A separately deployable Python service that routes a request through an Eva
specialist selector, then passes the original query and selected specialist
context to the public xAI Responses API.

**This does not install code into Grok, modify xAI infrastructure, or change
the existing Next.js application automatically.** It is an independently
hosted, authenticated integration endpoint.

## Current routing boundary

The supplied `eva_router_past_maximum.py` implementation is now included and
wired through `eva_router.py`. It retains the global-batch auxiliary history,
DeepSeek-style sign-based bias updates, specialist scoring, and consistency
re-anchoring. The HTTP request accepts `consistency` (0.0–1.0, default 1.0)
and returns load/bias/auxiliary telemetry under `eva.routing_metrics`.

The router is stateful and keeps balancing statistics in process memory.
Multiple workers or replicas will maintain independent histories and biases;
start with one worker unless shared state is deliberately implemented. The
router's small random score jitter is retained from the supplied source.

## Run locally

Python 3.11+ is recommended.

```bash
cd services/eva-grok
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with real secrets; do not commit it.
set -a && . ./.env && set +a
uvicorn app.main:app --reload --port 8000
```

## API

Health (no credentials):
```bash
curl http://localhost:8000/health
```

Authenticated route:
```bash
curl -X POST http://localhost:8000/v1/route \
  -H "Authorization: Bearer $EVA_SERVICE_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"Explain the Union-Find decoder for surface codes","top_k":2,"consistency":0.92}'
```

The service requires both `EVA_SERVICE_TOKEN` and `XAI_API_KEY` in the
server environment. `XAI_MODEL` defaults to `grok-4.7`. Requests are sent
to `https://api.x.ai/v1` using the OpenAI-compatible Responses API client.
Calls may incur xAI usage charges.

## Tests

```bash
pip install -r requirements.txt
pip install pytest
pytest -q
```

The unit tests exercise local routing only; they do not call xAI. A live API
smoke test should be run only after configuring a real xAI key and service
token in a secure environment.

## Deployment

Build the container from the repository root:

```bash
docker build -f services/eva-grok/Dockerfile -t eva-grok services/eva-grok
docker run --rm -p 8000:8000 \
  -e XAI_API_KEY \
  -e EVA_SERVICE_TOKEN \
  -e XAI_MODEL \
  eva-grok
```

Configure `XAI_API_KEY` and `EVA_SERVICE_TOKEN` as encrypted server-side
variables in the chosen host. Never put either value in browser code, a
committed `.env` file, logs, or a public issue. The existing Vercel app does
not deploy this Docker service merely because these files are in its repo;
deploy this directory as its own container service, then configure any
authorized caller to use its HTTPS URL.


## Router behavior note

The supplied router's DeepSeek-style sign update changes specialist selection bias. Its global-batch auxiliary term is calculated and exposed as telemetry, matching the uploaded source; the current source does not feed that auxiliary value back into selection or bias updates. The API serializes access to the in-process rolling router state so concurrent requests cannot race while changing `top_k` or updating load history. Run one worker/replica until the state is moved to a shared store.
