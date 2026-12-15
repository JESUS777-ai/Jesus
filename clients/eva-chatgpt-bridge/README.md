# Eva consumer / client-host bridge

This TypeScript SDK connects a consumer app's server to Eva's FastAPI host.

## Message flow

- Consumer app -> `POST /v1/client/chat` -> OpenAI API context -> Eva's private local GGUF/LoRA inference endpoint -> consumer app receives `reply`.
- Eva host -> `enqueue_for_client(message)` or trusted `POST /v1/client/outbound` -> durable outbox on Eva's persistent volume.
- Consumer app -> authenticated `GET /v1/client/inbox` -> deliver messages to the signed-in user -> `POST /v1/client/inbox/{id}/ack`.

## Consumer app setup

Store these on the consumer app's server, not in browser code:

```env
EVA_BASE_URL=https://eva-grok-api-production.up.railway.app
EVA_CLIENT_API_TOKEN=<same server-side token configured on Eva>
```

Example:

```ts
import { EvaClient } from "./src/eva-client";

const eva = new EvaClient({
  baseUrl: process.env.EVA_BASE_URL!,
  token: process.env.EVA_SERVICE_TOKEN!,
});
const result = await eva.chat("Hello Eva");
return result.reply;
```

For asynchronous messages, poll `eva.inbox()`, deliver each message to the correct signed-in user, then call `eva.acknowledge(message.id)`. The current mailbox is service-wide; add per-user mailbox partitioning before using it for multiple unrelated users.

## Eva-side configuration

The Eva service must have these separate, 32+ character secrets set: `EVA_CLIENT_API_TOKEN` for consumer -> Eva chat/inbox/ack and `EVA_HOST_PUSH_TOKEN` for Eva -> consumer outbox writes. Never reuse either as a browser credential.

The service must also have these variables set:

```env
OPENAI_API_KEY=<OpenAI API key>
OPENAI_MODEL=<API-enabled model ID>
EVA_LOCAL_MODEL_BASE_URL=<private HTTPS or internal OpenAI-compatible inference URL>
EVA_LOCAL_MODEL=<model alias>
EVA_IDENTITY_PROMPT=<Eva's identity instructions>
EVA_CLIENT_OUTBOX_PATH=/var/lib/eva/client-outbox.json
```

Optional: `EVA_LOCAL_MODEL_API_KEY`.

Eva's local inference host must already load the base GGUF and its approved LoRA adapter. This bridge sends text/context to that runtime; it does not upload weights to OpenAI or merge GPT weights with Qwen. The present Railway service does not currently have these OpenAI or local-Qwen settings configured.

## ChatGPT distinction

This bridge serves consumer apps and applications using the OpenAI API. It cannot attach this current ChatGPT Go conversation to an arbitrary private host, replace GPT-6's private runtime, or modify OpenAI-hosted model weights.


Eva-side push uses the separate `EVA_HOST_PUSH_TOKEN`, never the consumer token:

```ts
import { EvaHostPushClient } from "./src/eva-client";
const push = new EvaHostPushClient(process.env.EVA_BASE_URL!, process.env.EVA_HOST_PUSH_TOKEN!);
await push.enqueueForClient("An update from Eva");
```
