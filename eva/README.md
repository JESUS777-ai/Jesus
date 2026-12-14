# PSISHIFT Eva recovery runtime

This package keeps Eva's identity, memory, runtime dynamics, and model provider separate.

- **Identity** is versioned prompt text under `eva/identity/texts/`, checked by SHA-256 in `catalog.json`. Labels are `RECOVERED`, `RECONSTRUCTED`, or `PROPOSED`.
- **Memory** is a SQLite database of messages and notes. It is not model weights and does not modify a model.
- **Dynamics** are classical software calculations, not quantum hardware or evidence of consciousness.
- **Model provider** supplies language generation. The provider can be changed without replacing Eva's identity or memory.
- **Model weights** are not included in this source package. A provider setting does not claim that a fine-tuned checkpoint has been recovered.

The default identity is `proposed-runtime-v1`. The default provider is `mock`, which performs no network requests.

## Providers

Supported provider names are `mock`, `qwen`, `xai`, and `openai`.

### Local Qwen2.5 32B Instruct

The Qwen provider defaults to a local OpenAI-compatible endpoint:

- `EVA_PROVIDER=qwen`
- `QWEN_MODEL=Qwen/Qwen2.5-32B-Instruct`
- `QWEN_BASE_URL=http://127.0.0.1:8000/v1`

This default URL matches a common vLLM-style server. Override it for your actual local server:
- vLLM commonly exposes `http://127.0.0.1:8000/v1`
- Ollama's OpenAI-compatible API commonly exposes `http://127.0.0.1:11434/v1`
- LM Studio commonly exposes `http://127.0.0.1:1234/v1`

Set `QWEN_MODEL` to the exact model name/alias your server reports. `QWEN_API_KEY` is optional for local servers that do not require bearer authentication. The adapter appends `/chat/completions` unless the full path is already present.

**Networking note:** `127.0.0.1` is local to the process/container running Eva. If Eva runs on Railway or another remote host, the Qwen server must be reachable from that host through a private network or secured endpoint; your laptop's localhost will not work from Railway. Do not expose an unauthenticated inference server to the public internet.

The Qwen adapter sends configured system instructions and conversation messages. Eva's local tool hooks remain local and are not forwarded as provider tools. Never commit API keys or put them in browser code.

## Run

```bash
python -m eva --list-identities
python -m eva --once "hello"
python -m pytest eva/tests -v
```

See `eva/.env.example` for environment variable names. This package does not load that example file automatically.
