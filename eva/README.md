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

For Qwen through Alibaba Cloud DashScope, set these in the host's secret/environment configuration:

- `EVA_PROVIDER=qwen`
- `QWEN_API_KEY` to your DashScope API key
- `QWEN_MODEL=qwen2.5-32b-instruct` (the default in this runtime)

The configured default targets Qwen2.5 32B Instruct. If your account or serving endpoint exposes a different model identifier, override `QWEN_MODEL` with that exact identifier. The default endpoint is DashScope's OpenAI-compatible endpoint. To use a self-hosted Qwen server that implements the OpenAI chat-completions API, set `QWEN_BASE_URL` to its base URL. The adapter appends `/chat/completions` unless that path is already present.

The Qwen adapter only sends the configured system instructions and conversation messages. Eva's local tool hooks remain local and are not forwarded as provider tools. Missing credentials fail before a network request. Never commit API keys or put them in browser code.

## Run

```bash
python -m eva --list-identities
python -m eva --once "hello"
python -m pytest eva/tests -v
```

See `eva/.env.example` for environment variable names. This package does not load that example file automatically.
