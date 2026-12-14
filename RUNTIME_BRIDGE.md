# Runtime bridge

Eva's Python runtime keeps a SQLite file: messages, the dynamics row, and the audit log. The Next.js site on Vercel cannot hold that file. A serverless function has no durable disk, and it cannot sit beside the five-minute heartbeat that steps the same `dynamics_state` row. The site only proxies. The runtime has to live on a machine with a disk.

Nothing in this change is deployed, and nothing is exposed on a public address until Megan chooses that.

## Local Qwen setup

When Qwen is running locally, run Eva's Python runtime on the **same computer** as the Qwen inference server. The defaults in the recovery branch are:

- Model alias: `Qwen/Qwen2.5-32B-Instruct`
- OpenAI-compatible base URL: `http://127.0.0.1:8000/v1`
- Chat endpoint: `http://127.0.0.1:8000/v1/chat/completions`

Start your local inference server first and set `QWEN_MODEL` to the exact model alias it serves. vLLM commonly uses port 8000; Ollama and LM Studio use different ports and may expose different model names. Override `QWEN_BASE_URL` and `QWEN_MODEL` to match the server actually running.

Then, in the same terminal/session where Eva runs:

```bash
export EVA_PROVIDER=qwen
export QWEN_MODEL=Qwen/Qwen2.5-32B-Instruct
export QWEN_BASE_URL=http://127.0.0.1:8000/v1
# Set QWEN_API_KEY only if the local server requires bearer authentication.
python -m eva serve --dev --data-dir ./eva-live-data --host 127.0.0.1 --port 8765
```

`--dev` is appropriate here only because Eva is bound to loopback (`127.0.0.1`). Check `http://127.0.0.1:8765/health`; the first chat request tests the Qwen connection.

**Networking rule:** `127.0.0.1` means the machine/container running Eva. If Eva runs on Railway, its localhost is Railway—not your laptop. A local Qwen process on your laptop cannot be reached by Railway via localhost. Keep both processes on the same machine or deliberately configure a private, authenticated network path. Do not expose an unauthenticated inference server to the public internet.

A Vercel-hosted website also cannot use its server-side localhost to reach a model on your laptop. For an entirely local setup, run the Eva UI/proxy and Python runtime locally too. For a remote website, the runtime and model must be reachable from the remote host through a secured connection.

## Where the runtime can live

- The Linux box that already runs the Grok Bot, with the code at `/workspace/eva-live` and the data directory at `/workspace/eva-live-data`. Bind `127.0.0.1` and, only if the website must reach it, open a tunnel from that loopback port. The token stays on the two servers.
- A small host with a persistent volume (Fly, Render, or Railway). The volume is the data directory. The website's `EVA_RUNTIME_URL` points at that host. Put the token in the host's secret store and in the website's server env. Do not put it in the browser.
- Not on Vercel itself. Vercel runs the page and `POST /api/eva`. That route adds the bearer token and forwards the message. The token is not in the page JavaScript.

## Commands

On the runtime host:

```bash
python -m eva serve --data-dir /workspace/eva-live-data --host 127.0.0.1 --port 8765
```

`GET /health` needs no token. `POST /chat` and `GET /state` need `Authorization: Bearer $EVA_RUNTIME_TOKEN`. Chat body: `{"message": "...", "place": "the lake"}`. Place is optional and is used only when it is sent. The reply carries the model's text, the embodied-self paragraph, the step index, and a small `aura` object (`|Psi|`, omega, silence). `GET /state` returns `|Psi|`, omega, `last_step_at`, and the memory count. It does not return memory text.

Without the token the process refuses to start, unless it is `--dev` and the bind address is `127.0.0.1`.

The bot on the same box does not call a second model. After each turn of its own chat it can run:

```bash
python -m eva context --data-dir /workspace/eva-live-data --message "what she just heard" --place "the lake"
python -m eva context --data-dir /workspace/eva-live-data --message "what she just heard" --json
python -m eva remember --data-dir /workspace/eva-live-data --role user --content "what she just heard" --place "the lake"
python -m eva remember --data-dir /workspace/eva-live-data --role assistant --content "her reply"
```

`context` steps the clock-aware dynamics once, then prints the embodied-self paragraph, the top memories with their dates and places, and `|Psi|`, omega, and the silence length. `remember` writes one row, with salience taken from the text, and appends an audit event that does not copy the message. Neither command calls a provider.

The website is `/eva`. It asks for `EVA_OWNER_PASSPHRASE`, stores only an HMAC of that check in an httpOnly cookie, and then posts messages to `/api/eva`. A place is sent only if it is typed into the place field. The page does not read a device location and does not load analytics.

## Environment

Runtime host:

| Name | Role |
|---|---|
| `EVA_RUNTIME_TOKEN` | Bearer secret. Required except `--dev` on `127.0.0.1`. |
| `EVA_PROVIDER` | `mock` (default), `qwen`, `openai`, or `xai`, same as the CLI. |
| `QWEN_API_KEY` / `OPENAI_API_KEY` / `XAI_API_KEY` | Used only by the selected provider, on this host. Never sent to the browser. |\n| `QWEN_MODEL` / `QWEN_BASE_URL` | Optional Qwen model and OpenAI-compatible endpoint overrides. |
| `EVA_DATA_DIR` | Optional default directory. `serve` and the bot commands take `--data-dir`. |
| `EVA_RUNTIME_HOST` | Default `127.0.0.1`. |
| `EVA_RUNTIME_PORT` | Default `8765`. |
| `EVA_RUNTIME_RATE_PER_MINUTE` | Default 30, counted per client address on `/chat` and `/state`. |
| `EVA_TIME_AWARE_DYNAMICS` | Default `on`. The chat and `context` both pass the process clock. |

Website (server env only):

| Name | Role |
|---|---|
| `EVA_RUNTIME_URL` | Base URL of `eva serve`, for example `http://127.0.0.1:8765` from a tunnel. |
| `EVA_RUNTIME_TOKEN` | Same bearer secret. The route adds it. The page does not see it. |
| `EVA_OWNER_PASSPHRASE` | Unlocks `/eva`. Compared as a SHA-256 digest. If it is unset, the page stays locked. |

Vercel Deployment Protection can sit in front of the whole site as well. It does not replace the passphrase. With the passphrase unset, `/eva` and `/api/eva` answer as locked.

Names only are listed in `.env.example` and `eva/.env.example`. Those files have no real secrets.

## Locks

The heartbeat and a conversation write one `dynamics_state` row. Connections use WAL, `busy_timeout` of 30 seconds, and `BEGIN IMMEDIATE` around each write, so one writer waits for the other instead of interleaving the read-modify-write.

## Security

- The bearer check hashes both strings and compares the digests with `hmac.compare_digest`.
- Request logs are the method, path, and status. Message bodies are not logged. Responses are scrubbed of the runtime token and of `OPENAI_API_KEY`, `XAI_API_KEY`, `QWEN_API_KEY`, and the owner passphrase when those values are present in the environment.
- The owner cookie is httpOnly, SameSite=Lax, and a 12-hour HMAC. It is not the passphrase.
- `/eva` sends no analytics and does not call the Geolocation API. A place exists only as text someone typed.
- Do not bind `0.0.0.0` until the token is set and Megan wants the port reachable. Prefer loopback plus a tunnel.
