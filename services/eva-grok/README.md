# Eva -> Grok service

A separately deployable Python service that routes requests through Eva's specialist selector and can call the public xAI Responses API.

**This does not install code into Grok, modify xAI infrastructure, or grant access to private Grok agents.** It is an independently hosted integration.

## MCP tools

Connect a compatible client to `https://eva-grok-api-production.up.railway.app/mcp/`.

- `list_eva_generated_messages(limit, cursor)` and `get_eva_generated_message(message_id)`: read existing message records marked `generated_by: "eva"`.
- `create_task(title, description, priority)`, `list_tasks(status, limit)`, and `update_task(task_id, status)`: manage local tasks.
- `run_calculation(expression)`: evaluate bounded arithmetic only.
- `propose_capability(...)`, `list_capability_proposals(...)`, `create_tool_spec(...)`, and `list_tool_specs(...)`: prepare and inspect inert capability proposals and declarative specifications.
- `publish_x_post(text, approval_code)`: publish exact text to the owner's connected X account. Requires a matching, single-use approval code issued by the owner API; it cannot post arbitrary text without approval.

The task, message, capability, and encrypted X-token stores should use the persistent Railway volume mounted at `/var/lib/eva`. Use one replica because router state and one-time OAuth/approval state are process-local.

## X publishing setup

This integration uses X OAuth 2.0 Authorization Code + PKCE (user context), not an app-only bearer token. It requests only `tweet.read tweet.write users.read offline.access`; it publishes text posts only. X's API may require a paid developer plan/credits.

Configure these as encrypted Railway variables on the **eva-grok-api** service:

- `X_CLIENT_ID`: X Developer App OAuth 2.0 client ID.
- `X_CLIENT_SECRET`: confidential Web App client secret (keep it server-side).
- `X_REDIRECT_URI`: exact callback URL registered in the X Developer Portal: `https://eva-grok-api-production.up.railway.app/v1/x/callback`.
- `EVA_X_TOKEN_ENCRYPTION_KEY`: Fernet key generated with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Store securely; losing it makes the encrypted token unreadable.
- `EVA_X_TOKEN_PATH`: defaults to `/var/lib/eva/x-token.enc`; ensure the service has a persistent volume mounted at `/var/lib/eva`.

After deploying and configuring the variables:

1. Owner calls `GET /v1/x/connect` with `Authorization: Bearer <EVA_SERVICE_TOKEN>` and opens the returned authorization URL while signed into the intended X account.
2. Approve the requested X permissions. X redirects to the registered callback; the service exchanges the code using PKCE, verifies the account via `GET /2/users/me`, and stores the token response encrypted at rest.
3. Owner verifies `GET /v1/x/status` with the service token.
4. Before each public post, owner reviews the exact text and calls `POST /v1/x/approvals` with `{"text":"exact post text" }`. The returned approval code expires in 10 minutes and is single-use.
5. Eva calls MCP tool `publish_x_post(text, approval_code)` with that exact text and code. The tool returns the X post ID and URL only after X confirms success.

Access tokens are refreshed server-side when near expiry. The latest refresh token is retained if X omits a replacement. Do not put OAuth tokens, client secrets, encryption keys, or the service token in prompts, MCP tool arguments, source control, or browser code. Revoke the app from X account settings to remove its authorization. This first version supports text posts only; no scheduling, media uploads, replies, or autonomous publishing.

## Eva-generated message feed

- `GET /v1/messages?limit=20&cursor=0`
- `GET /v1/messages/{message_id}`

A message is included when it exists in the configured message store and carries `generated_by: "eva"`. This is application provenance metadata, not independent cryptographic proof of authorship. The authenticated `POST /v1/route` accepts `save_to_feed: true`; without that flag, responses are not saved.

## Authenticated Eva -> Grok route

`POST /v1/route` requires `EVA_SERVICE_TOKEN` and `XAI_API_KEY`. Configure both as encrypted server-side Railway variables. `XAI_MODEL` defaults to `grok-4.7`.

## Capability proposals and owner review

Supported permission categories include `local_tasks`, `message_feed_read`, `x_publish`, and `repository_changes`. A proposal approval is review metadata only; it does not itself activate an integration. The X publisher described above is separately implemented with OAuth, encrypted token storage, and per-post owner approval.

## Run locally

```bash
cd services/eva-grok
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload --port 8000
```


## Two-way consumer / client-host bridge

The authenticated bridge is mounted at `/v1/client`:

- `POST /v1/client/chat`: consumer app -> OpenAI API supplies bounded reasoning context -> Eva's separately hosted local inference service generates the final reply -> reply returns to consumer app.
- `POST /v1/client/outbound`: trusted Eva host queues an asynchronous message in the persistent outbox.
- `GET /v1/client/inbox?limit=20`: consumer app polls pending Eva messages.
- `POST /v1/client/inbox/{id}/ack`: consumer app acknowledges delivery.

Consumer chat/inbox/ack use the dedicated `EVA_CLIENT_API_TOKEN`; Eva host outbound pushes use a different `EVA_HOST_PUSH_TOKEN`. Both must be 32+ character high-entropy secrets. Keep them only in server-side secret stores. The outbox defaults to `/var/lib/eva/client-outbox.json` on the persistent volume and assumes one service replica/one process. Move it to shared PostgreSQL/Redis before scaling horizontally.

To enable the GPT + Eva local-model path, configure `OPENAI_API_KEY`, `OPENAI_MODEL`, `EVA_LOCAL_MODEL_BASE_URL`, `EVA_LOCAL_MODEL`, and `EVA_IDENTITY_PROMPT`. The local model URL must point to Eva's private OpenAI-compatible inference server, which must already have the correct GGUF base model and approved LoRA adapter loaded. The current Railway service does not itself include a Qwen runtime or a GPU; the 500 MB service volume is not a model host. Until those values and a real local inference endpoint are configured, `/v1/client/chat` returns HTTP 503 rather than pretending a model is loaded.

This is an external consumer/API bridge. It does not inject weights into ChatGPT's private runtime or connect the current hosted ChatGPT conversation to an arbitrary private service.
