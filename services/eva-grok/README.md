# Eva -> Grok service

A separately deployable Python service that routes a request through an Eva
specialist selector, then passes the original query and selected specialist
context to the public xAI Responses API.

**This does not install code into Grok, modify xAI infrastructure, or change
the existing Next.js application automatically.** It is an independently
hosted, authenticated integration endpoint.

## Current routing boundary

The included `eva_router.py` is a transparent keyword-based adapter with
specialist profiles for QEC, coding, research, and writing. It is a safe,
runnable baseline, not a claim that the earlier full Eva runtime has been
ported into this repository. Replace `route_query()` with the real Eva
router when its source and interface are available; the Grok client and HTTP
contract can remain unchanged.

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
  -d '{"query":"Explain the Union-Find decoder for surface codes","top_k":2}'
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
