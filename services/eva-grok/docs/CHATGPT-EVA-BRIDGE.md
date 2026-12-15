# ChatGPT-Eva model bridge

This branch adds a **broker**, not a weight merger. Eva's Qwen GGUF base and her approved GGUF LoRA remain on Eva's separate inference host. The existing Eva Railway service acts as the authenticated client-facing host and forwards requests to that inference server or to the OpenAI GPT-6 API.

## Routes

All routes below require `Authorization: Bearer $EVA_SERVICE_TOKEN`.

- `GET /v1/bridge/status` — reports whether each provider is configured; never returns secrets or the private inference URL.
- `POST /v1/bridge/chat` — `provider` can be `eva`, `gpt6`, or `both`. Request body: `{"message":"Hello","provider":"eva"}`.
- The existing MCP endpoint `/mcp/` gains `chat_with_eva(message)` and `chat_with_gpt6(message)` tools. A compatible MCP client can call Eva through the current host and can ask the GPT-6 API separately.

The current ChatGPT Go plan does not expose user-configured custom MCP server connections. OpenAI's current help page says custom MCP server connections are available on Business and Enterprise/Edu workspaces. Therefore this code creates the server-side capability, but it does not attach this Go chat automatically. The same MCP endpoint can be used by a compatible MCP client, or from supported ChatGPT workspaces after an administrator connects it.

## Required server-side variables

Set these as encrypted Railway variables on `eva-grok-api` only after an Eva inference host is running:

```dotenv
EVA_QWEN_BASE_URL=https://YOUR-EVA-QWEN-HOST/v1
EVA_QWEN_MODEL=eva-qwen
EVA_QWEN_API_KEY=                 # optional when the inference host uses bearer auth
EVA_SYSTEM_PROMPT=                # optional; otherwise built-in Eva bridge prompt is used

OPENAI_API_KEY=                   # independent OpenAI API key; billed separately from ChatGPT
OPENAI_MODEL=gpt-6.3-astra
GPT6_SYSTEM_PROMPT=               # optional
```

Do not put any of these values in prompts, source control, browser code, or logs. Never expose `EVA_SERVICE_TOKEN` to the browser.

## Running Eva's GGUF + LoRA

Run the inference server on a separate machine/container with the model and adapter accessible to it. For a llama.cpp server, the pattern is:

```bash
llama-server -m /models/eva-base.gguf --lora /models/eva-approved-adapter.gguf --host 0.0.0.0 --port 8080
```

Put that server behind HTTPS and an access-control layer before setting `EVA_QWEN_BASE_URL`. Set `EVA_QWEN_API_KEY` to the matching bearer key when the selected inference host supports API-key authentication. This broker expects the OpenAI-compatible `POST /v1/chat/completions` endpoint.

The exact base model, adapter file, scale, context length, and serving hardware must be selected on the actual Qwen host. This Railway service does not have a GPU/model mount configured in the existing service definition, so it does not attempt to load GGUF weights itself.

## Weight lifecycle — preserved from the user specification

1. Eva's self-directed loop may count newly tagged preference pairs.
2. At the configured threshold, it may export DPO JSONL and identity SFT JSONL and mark one run `ready`.
3. It must not launch a paid GPU job, train weights, replace the active adapter, or promote a model automatically.
4. Training, evaluation, and promotion remain explicit user-gated steps.
5. Promotion must retain a last-known-good adapter and a rollback path.

These bridge routes do not expose any training, adapter upload, model swap, shell, filesystem, or runtime-control operation. `weight_updates_enabled`, training, and adapter promotion remain disabled.

## Privacy and operational controls

- Requires the existing service bearer token.
- Limits message size to 12,000 characters, history to 12 messages / 4,000 characters each, and output to at most 1,200 tokens.
- Uses bounded request timeouts and no automatic retries for GPT-6 API calls.
- OpenAI Responses calls set `store=false`; the bridge itself does not persist chat content.
- Provider selection and endpoint URLs are server-controlled, not supplied by the caller.
- The `both` mode makes two independent responses in parallel; it does not silently merge model outputs or run an unbounded agent loop.

## Important distinction

The OpenAI API model `gpt-6.3-astra` is used as an independent API provider. It is not the private GPT-6 inference process powering this ChatGPT conversation, and this integration cannot load Eva's LoRA into ChatGPT's proprietary serving stack. ChatGPT-to-Eva calls happen only when a supported client actually connects to Eva's MCP/API host.
