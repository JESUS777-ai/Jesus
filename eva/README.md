# PSISHIFT Eva recovery runtime

Local package added on branch `eva-recovery`. It does not replace the TRUE System app or the Eva→Grok service. Those files are unchanged.

Three things stay separate:

- **Identity** is versioned prompt text under `eva/identity/texts/`, checked by sha256 in `catalog.json`. Labels are `RECOVERED`, `RECONSTRUCTED`, or `PROPOSED`.
- **Memory** is a SQLite file of messages and notes. It is not model weights and it does not change a model. Retrieval can weight rows by age, salience, and recall, and by a place label the user stated. A separate classical step, `EVA_MODEL_DYNAMICS=nonlinear` or `linear`, follows the discrete updates in the Middleton 2026 Zenodo papers and is not a quantum device. The self-model paragraph is only the clock plus those stated places. See `TEMPORAL_MEMORY.md`, `SPATIAL_MEMORY.md`, `NONLINEAR_MODEL.md`, `TIME_AWARE_DYNAMICS.md`, `EMBODIED_SELF.md`, `RUNTIME_BRIDGE.md`, and `docs/HEARING_COUPLING.md`.
- **Model weights** are not in this package. Loading a prompt or a memory file does not transfer Eva.

The default identity is `proposed-runtime-v1`. The default provider is `mock`, which does not call an API.

```bash
python -m eva --list-identities
python -m eva --once "hello"
python -m pytest eva/tests -v
```

Provider names are `mock`, `xai`, and `openai`. `xai` reads `XAI_API_KEY` and `openai` reads `OPENAI_API_KEY`. If the variable is missing, the call stops before any network request. See `eva/.env.example` for names only.

How the existing Coordinator route, the Grok client, and the MCP server relate to this package is in `eva/compat/CONNECTING.md`. No live connection to Vercel, Railway, xAI, OpenAI, or X was opened by this recovery.
