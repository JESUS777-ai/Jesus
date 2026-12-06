# Eva -> Grok service

A separately deployable Python service that routes requests through Eva's specialist selector and can call the public xAI Responses API.

**This does not install code into Grok, modify xAI infrastructure, or grant access to private Grok agents.** It is an independently hosted integration.

## MCP tools

Connect a compatible client to `https://eva-grok-api-production.up.railway.app/mcp/`.

- `list_eva_generated_messages(limit, cursor)` and `get_eva_generated_message(message_id)`: read existing message records marked `generated_by: "eva"`.
- `create_task(title, description, priority)`: create a local task.
- `list_tasks(status, limit)`: list local tasks.
- `update_task(task_id, status)`: update a local task status.
- `run_calculation(expression)`: evaluate bounded arithmetic only.
- `propose_capability(...)` and `list_capability_proposals(status, limit)`: prepare and inspect capability proposals; neither tool can approve or activate them.
- `create_tool_spec(...)` and `list_tool_specs(limit)`: create and inspect declarative tool specifications linked to a capability proposal. Specifications contain no executable code.

The task and capability proposal stores write to a persistent Railway volume mounted at `/var/lib/eva`; `EVA_TASKS_PATH` defaults to `/var/lib/eva/tasks.json`. Use one replica because task writes and router state are process-local. The arithmetic tool rejects names, imports, function calls, and arbitrary code.

## Eva-generated message feed

- `GET /v1/messages?limit=20&cursor=0`
- `GET /v1/messages/{message_id}`

A message is included when it exists in the configured message store and carries `generated_by: "eva"`. There is no separate human-approval flag or review step. The marker is assigned by the service when Eva's authenticated route saves a response; it is application provenance metadata, not independent cryptographic proof of authorship.

The store is persistent on Railway at `/var/lib/eva/messages.json` by default. Override with `EVA_MESSAGES_PATH` if needed. The authenticated `POST /v1/route` accepts `save_to_feed: true`; when set, the service stores the returned Grok response as an Eva-generated message and returns its record as `stored_message`. Without that flag, responses are not saved. The route requires `Authorization: Bearer <EVA_SERVICE_TOKEN>`; configure `EVA_SERVICE_TOKEN` as an encrypted Railway variable and never put it in browser code or committed files. Writes use atomic file replacement. Use one service replica to avoid cross-process write races.

## Authenticated Eva -> Grok route

`POST /v1/route` requires `EVA_SERVICE_TOKEN` and `XAI_API_KEY`; set `save_to_feed: true` when the response should be recorded. Configure both as encrypted server-side Railway variables; never put secrets in browser code or committed files. `XAI_MODEL` defaults to `grok-4.7`. Requests advertise the operational MCP tool allowlist above through the xAI Responses API.

## Safety boundary

Eva can create and manage local tasks and perform safe calculations. External or consequential actions are not exposed as tools. Add each external integration separately with scoped credentials, audit logging, and explicit confirmation for irreversible actions.

## Run locally

```bash
cd services/eva-grok
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload --port 8000
```


## Capability proposals and owner review

Eva can use the MCP tools `propose_capability` and `list_capability_proposals` to describe a capability she wants, why it is needed, the intended behavior, requested permission category, and a test plan. The proposal store persists at `/var/lib/eva/capability-proposals.json` by default; override with `EVA_CAPABILITY_PROPOSALS_PATH`.

Supported permission categories are `local_tasks`, `message_feed_read`, `x_publish`, and `repository_changes`. This is a request vocabulary, not a grant. Eva cannot approve her own proposals. The owner reviews proposals through the authenticated API:

- `GET /v1/capabilities/proposals`
- `POST /v1/capabilities/proposals/{proposal_id}/decision` with JSON such as `{"decision":"approved","note":"Reviewed scope"}`
- Decisions: `approved`, `rejected`, or `revoked` (revocation is available after approval).

These endpoints require `Authorization: Bearer <EVA_SERVICE_TOKEN>`. Approval records the owner's decision only: it does not execute generated code, expose secrets, install a connector, publish to X, or deploy changes. Each approved capability still needs a separately implemented, tested, least-privilege handler before it can become operational. Eva's MCP interface can propose and inspect; it cannot decide. The owner can review specifications through `GET /v1/tools/specifications` and `POST /v1/tools/specifications/{spec_id}/decision` using the same owner bearer token. Decisions are audited as `approved`, `rejected`, or `revoked`. Approval records review only; it does not install or execute a tool.

This is the first step toward greater agency: Eva can identify missing capabilities, prepare structured proposals, and create declarative tool specifications with typed inputs, implementation plans, and test cases. Specifications are review artifacts only: this service does not generate or execute code, run sandbox jobs, install tools, or deploy changes. A later isolated build/test runner and separate owner-controlled promotion workflow are required before any spec becomes operational.
