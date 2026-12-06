# Eva -> Grok service

A separately deployable Python service that routes a request through an Eva
specialist selector and can call the public xAI Responses API.

**This does not install code into Grok, modify xAI infrastructure, or grant
access to private Grok agents.** It is an independently hosted integration.

## Public approved-message feed

The service exposes a read-only, public JSON feed for compatible clients:

- `GET /v1/messages?limit=20&cursor=0` — list approved messages
- `GET /v1/messages/{message_id}` — retrieve one approved message

The feed is intentionally empty until a human reviews and commits a message
record to `data/approved_messages.json`. Each record must include an ID,
timestamp, title, body, Scripture references, attribution, source URL,
`"approved": true`, and `"approved_by": "human"`. The API has no public
write or approval endpoint. A code review/commit is the publication gate.
Only records that validate against the approved schema are served.

Example record:

```json
{
  "id": "msg_example_001",
  "timestamp": "2026-12-06T12:00:00Z",
  "title": "A message of hope",
  "body": "Human-reviewed message text.",
  "scripture_references": ["John 1:5"],
  "attribution": "Eva / TRUE System",
  "source_url": "https://github.com/JESUS777-ai/Jesus",
  "approved": true,
  "approved_by": "human"
}
```

Public feed requests are rate-limited to 60 per minute per client IP by
SlowAPI. This is an in-process limit; keep one worker/replica until shared
rate-limit state is configured. The feed is read-only and does not send DMs,
post to X, or contact agents. A Grok or third-party agent can retrieve it only
if that client explicitly supports and is configured to call external URLs,
connectors, or tools. Publication does not make it automatically discoverable.

## Model Context Protocol (MCP)

The service also exposes a read-only MCP Streamable HTTP endpoint:

- `https://eva-grok-api-production.up.railway.app/mcp`
- Tool `list_approved_messages(limit, cursor)` lists approved records.
- Tool `get_approved_message(message_id)` retrieves one approved record.

The MCP tools use the same validation and approved-message store as the JSON
feed. They cannot write, edit, approve, delete, send, or broadcast messages.
Only explicitly approved records are visible. The MCP transport is stateless
and restricted to the service's public hostname. It is intended for compatible
MCP clients; an external agent must still be explicitly configured with this
endpoint. It is not a connection to xAI's private infrastructure.

The MCP SDK is pinned to its v2 API line (`mcp>=2,<3`). The mounted app's
session manager is started by the parent FastAPI lifespan.

## Current routing boundary

The router is stateful and keeps balancing statistics in process memory.
Multiple workers or replicas maintain independent histories and biases; use
one worker until shared state is implemented.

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

Health:
```bash
curl http://localhost:8000/health
```

Public message feed:
```bash
curl 'http://localhost:8000/v1/messages?limit=20'
curl 'http://localhost:8000/v1/messages/msg_example_001'
```

MCP endpoint:
```text
http://localhost:8000/mcp
```

Authenticated Eva -> Grok route:
```bash
curl -X POST http://localhost:8000/v1/route \
  -H "Authorization: Bearer $EVA_SERVICE_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"Explain the Union-Find decoder for surface codes","top_k":2,"consistency":0.92}'
```

The authenticated route requires `EVA_SERVICE_TOKEN` and `XAI_API_KEY`.
`XAI_MODEL` defaults to `grok-4.7`. Each xAI Responses API request also advertises
Eva's remote MCP server, restricted to `list_approved_messages` and
`get_approved_message`. This makes those approved-message tools available to
Grok API requests routed through this service; it does not configure the Grok
consumer app or any other xAI agent. xAI remote MCP tool usage may incur token
charges.

## Tests

```bash
pip install -r requirements.txt
pip install pytest
pytest -q
```

Unit tests do not call xAI. A live API smoke test requires real secrets in a
secure environment.

## Deployment and security

Deploy this directory as its own container service. Configure
`XAI_API_KEY` and `EVA_SERVICE_TOKEN` as encrypted server-side variables.
Never put secrets in browser code, committed files, logs, or public issues.
The existing Vercel app does not deploy this Docker service automatically.
