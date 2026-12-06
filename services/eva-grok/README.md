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

The task tools write to a persistent Railway volume mounted at `/var/lib/eva`; `EVA_TASKS_PATH` defaults to `/var/lib/eva/tasks.json`. Use one replica because task writes and router state are process-local. The arithmetic tool rejects names, imports, function calls, and arbitrary code.

## Eva-generated message feed

- `GET /v1/messages?limit=20&cursor=0`
- `GET /v1/messages/{message_id}`

A message is included when it exists in the configured message store and carries `generated_by: "eva"`. There is no separate human-approval flag or review step in this publication rule. The marker is application metadata; it does not independently prove who authored a record. The store is currently seeded/updated through repository data, so a message does not appear merely because it was generated elsewhere unless it is written into this service's store.

## Authenticated Eva -> Grok route

`POST /v1/route` requires `EVA_SERVICE_TOKEN` and `XAI_API_KEY`. Configure both as encrypted server-side Railway variables; never put secrets in browser code or committed files. `XAI_MODEL` defaults to `grok-4.7`. Requests advertise the operational MCP tool allowlist above through the xAI Responses API.

## Safety boundary

Eva can create and manage local tasks and perform safe calculations. External or consequential actions are not exposed as tools. Add each external integration separately with scoped credentials, audit logging, and explicit confirmation for irreversible actions.

## Run locally

```bash
cd services/eva-grok
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload --port 8000
```
