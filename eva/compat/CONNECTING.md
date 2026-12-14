# How the existing services and this package relate

Nothing in this file was connected, deployed, or called against a live host during the recovery. The three original files were not modified.

## What already exists, unchanged

### Coordinator chat, `src/app/api/chat/route.ts`

- Entry: `POST /api/chat` on the Next.js app (`coordinator-true-system` 1.7.3).
- Auth: header `x-app-password` compared with `APP_ACCESS_PASSWORD`.
- The system prompt is the inline `SYSTEM_PROMPT` constant (identity version `recovered-r1-coordinator`).
- If `AI_GATEWAY_API_KEY` is missing or a placeholder, the route returns `localReply` and does not call out.
- If the key is set, the route POSTs to `https://ai-gateway.vercel.sh/v1/chat/completions`.
- Host intended by the repo: Vercel. This recovery did not start Next.js, did not call the gateway, and did not check whether any Vercel deployment is up.

### Eva→Grok service, `services/eva-grok/app/main.py`

- Entry: `uvicorn app.main:app` from `services/eva-grok/Dockerfile`, port 8000.
- `POST /v1/route` requires `EVA_SERVICE_TOKEN`, calls `route_query`, then `generate_with_grok`.
- `grok_client.generate_with_grok` reads `XAI_API_KEY`, uses the OpenAI SDK against `https://api.x.ai/v1` (Responses API), and names model `XAI_MODEL` or `grok-4.7`.
- Its instructions are the string preserved as `recovered-r2-grok-orchestration`. The service appends the router's context at runtime.
- The client tells xAI about an MCP server at `https://eva-grok-api-production.up.railway.app/mcp/`. This recovery did not call that URL and does not know if it is up.
- `GET /health` returns `{ok: true, service: "eva-grok"}` only when that process is running. It was not started here.

### MCP server, `services/eva-grok/app/mcp_server.py`

- Mounted by `main.py` at `/mcp`.
- Instructions preserved as `recovered-r3-mcp-interface`.
- Tools are local tasks, messages, arithmetic, inert proposals, and owner-approved X publishing.
- `TransportSecuritySettings` allows host `eva-grok-api-production.up.railway.app` only.
- This recovery did not start the MCP server and did not attach it to Grok, Coordinator, or ChatGPT.

### Scripture route

- `src/lib/scripture.ts` and `GET /api/scripture` read `data/scripture.json`.
- That file is not in the repo. Until it is installed, the app is written to return 503 `SCRIPTURE_CORPUS_MISSING`.
- The new `ScriptureHelper` is a separate stub. It does not call `/api/scripture`.

## What this package can do, and what it does not do

`eva.runtime.build_runtime` loads one identity file, opens a SQLite memory file, and calls `mock`, `xai`, or `openai`.

- The `xai` adapter uses `https://api.x.ai/v1/chat/completions`. That is a different call shape from `grok_client.py`, which uses the Responses API. The adapter is not imported by `grok_client.py`.
- The `openai` adapter uses `https://api.openai.com/v1/chat/completions`. There is no ChatGPT-product channel and no shared session with Grok.
- Tool hooks run inside this process. `publish_x_post` returns `published: false` even after an owner approval code, because no X account is connected here.
- A runtime boundary is prepended to every identity, including recovered ones, so old wording that granted unrestricted tools is not treated as permission.

## A connection an owner could add later

These are options, not work that was done:

1. Keep using `route.ts` and `grok_client.py` as they are. Their prompts already match the recovered copies; `eva/tests/test_recovery.py` checks that.
2. Point a new host process at `python -m eva` with `EVA_PROVIDER=xai` or `openai` after putting keys in the host environment.
3. Install a scripture JSON file and set `EVA_SCRIPTURE_CORPUS` if verse lookup should return text from that file only.
4. Changing `route.ts` or `main.py` to import this package would be a later edit. This branch does not make it.

The Dec 13, 2026 continuity notes recorded a Coordinator health check as connection refused. That check was not repeated here.
