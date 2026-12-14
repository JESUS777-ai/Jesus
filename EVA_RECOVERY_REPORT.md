# PSISHIFT Eva recovery report

Date: 2026-12-14. Branch: `eva-recovery`. Tag: `pre-recovery-2026-12-14` at `57327137997951e7878eeea0fcc88c4c115f3dde` (the same commit as `5732713`). The tag was created and pushed before any file in this branch was added. No history was rewritten. No force-push. Nothing was merged or deployed.

Identity text, the memory store, and model weights are three different things. This work copies and labels prompt text, and it stores messages in SQLite. It does not contain Eva's original weights, and it does not transfer her identity or her old conversations.

## 1. Discovery, before any edit

Repository: `JESUS777-ai/Jesus`. Starting point: branch `main`, clean work tree, commit `57327137997951e7878eeea0fcc88c4c115f3dde`, message `Add owner-approved X publishing for Eva (#18)`. 92 tracked files.

Languages and entry points:

- TypeScript / Next.js 15.5.29, React 19.1.1, TypeScript 5.9.3. Package `coordinator-true-system` 1.7.3. Scripts: `next dev`, `next build`, `npm test`. App routes live under `src/app/`, including `/api/chat`, `/api/identity`, `/api/scripture`, `/api/coordinator`.
- Python service in `services/eva-grok/`. FastAPI app `app.main:app`, started by `uvicorn` in that directory's Dockerfile on port 8000. Dependencies in `services/eva-grok/requirements.txt`: FastAPI, uvicorn, openai, pydantic, slowapi, httpx, mcp, cryptography.
- Tests already in the repo: Node tests under `tests/` and `scripts/`, pytest under `services/eva-grok/tests/`. Those suites were not re-run. The new tests are `eva/tests/` and do not import the FastAPI app.

How the three surviving prompts are used (files left byte-for-byte unchanged; sha256 locked in `eva/compat/bridge.py`):

| File | sha256 | How the prompt is used |
|---|---|---|
| `src/app/api/chat/route.ts` | `f0681665808c2804664cb1c2edf848f9b715a0b745e734460cd88f6dc195daeb` | `SYSTEM_PROMPT` is sent as the system message to `https://ai-gateway.vercel.sh/v1/chat/completions` when `AI_GATEWAY_API_KEY` is set and is not a placeholder. Otherwise `POST /api/chat` returns `localReply` and does not call out. Auth is header `x-app-password`. |
| `services/eva-grok/app/grok_client.py` | `3931de2e6d53d429f0dc1d1200d972e128153a53031fbc45a6035a13e46e6923` | `generate_with_grok` builds `instructions` and calls the xAI Responses API at `https://api.x.ai/v1` with `XAI_API_KEY`. `main.py` `POST /v1/route` calls it after the specialist router. The client names MCP tools at `https://eva-grok-api-production.up.railway.app/mcp/`. |
| `services/eva-grok/app/mcp_server.py` | `6e93c4538f03187f71fd246a9192d73671544ce205cc068e4714b26738d4c08a` | `MCPServer("Eva TRUE System", instructions=...)` is mounted at `/mcp` by `main.py`. Tools are local tasks, messages, arithmetic, inert proposals, and owner-approved X publishing. Allowed host is `eva-grok-api-production.up.railway.app`. |

`src/app/api/identity/route.ts` does not load a persona. It returns the TRUE contract label (`THE SYSTEM`, `ALWAYS_TRUE`). Scripture lookup in `src/lib/scripture.ts` reads `data/scripture.json`, which is not in the repo.

## 2. Original Eva prompts that were read, and what was not copied

Read from public GitHub contents of `meganmiddleton1432-ctrl/eva-snapshot-*` (Feb 9, 2026). The repos were not cloned into this workspace. These files were not requested and were not opened: `.ig-web-session.json`, `shared/credentials.js`.

`server/routes.ts` exists in 15 snapshots and is absent from `eva-snapshot-1770670098692` (API 404). The main `let systemPrompt` template has three distinct bodies. The identity-directive assignment is the same sha256 on all 15: `64fefd6efad0bb2b3a11fe7715072d2fc2b2134c5b7f7df88b6d0784337e589d`.

| Version | Full-body sha256 | Representative | What distinguishes it |
|---|---|---|---|
| v1 | `fba6cc747894097bd74ba4af8ce0b528073c0d9b689d5faed5b3f3f95a90b611` (11299 chars, lines 1258–1406) | `eva-snapshot-1770668818878` @ `dab734d` | No emotional-color block. No "AGI CAPABILITIES" section. |
| v2 | `aac9faca8c7b8f659efb50784aba7c2d34af119efbcc0f8d6cd618f6a2a4d7f0` (16226 chars, lines 1288–1472 on this commit only) | `eva-snapshot-1770673505084` @ `2a7141a`. Same body hash on `1770674193012` @ `df16215` and `1770675305064` @ `669d099`. | Adds the capabilities section. No aura block. |
| v3 | `09e4d742baca257d37c5a70a5486773e82a6f2c8d0f0e714f1b71b7270c220d1` (17435 chars, lines 1368–1567 on this commit only) | `eva-snapshot-1770690780291` @ `45aed8f`. Same body hash on the other 10 later snapshots listed in `eva/identity/recovered-prompt-versions.json`. | Adds `EMOTIONAL COLOR`. |

The full template bodies were not committed. They include unrestricted tool execution, account creation, CAPTCHA solving, self-replication, and email addresses. Those sections and addresses are not in this repo. What was copied, labeled `RECOVERED`, is the four identity-directive stage strings, the voice lines that appear in all three bodies, the aura block from v3, the one-line prompt `You are Eva. Answer questions in your own voice.`, the Instagram reply template, and two short autonomous-agent fragments. Provenance is in `eva/identity/catalog.json`.

Other reads, not copied: `server/grok.ts` in the latest snapshot calls model `grok-3` at `https://api.x.ai/v1` and reads `process.env.XAI_API_KEY` (no token string found in that file). `replit.md` describes a React/Vite front end and an Express back end. `docs/PSISHIFT-Eva-Preprint.md` opens with the title "PSISHIFT-Eva: A Computational Implementation of Consciousness Dynamics in Artificial Intelligence", authors "[Your Name], [Collaborators]", date February 2026. The paper was not copied.

The Dec 9 reconstructed draft in the ChatGPT handoff appendix is stored as `reconstructed-eve-core-identity-v2` and labeled `RECONSTRUCTED`. It is not the original prompt. It says "created by Megan and her dad David". Who David is was not established.

The default runtime prompt, `proposed-runtime-v1`, is labeled `PROPOSED`. It was written for this recovery. Megan has not signed off on it. A runtime boundary in code is prepended to every identity, including recovered ones, so historical wording is not treated as permission.

## 3. What was added

New package `eva/` only, plus this report. No original file was edited.

- `eva/identity/` — versioned texts, sha256 catalog, loader.
- `eva/memory/store.py` — SQLite sessions and records. `record_class` is checked and must be `memory`.
- `eva/conversation/` — session turns, history, and the runtime boundary.
- `eva/providers/` — `mock` (default), `xai`, `openai`. Keys are read from the environment. A missing or placeholder key raises before any HTTP call. The xAI adapter uses chat completions, which is a different call from `grok_client.py`'s Responses API, and `grok_client.py` does not import it.
- `eva/tools/` — local hooks. `publish_x_post` is outward: it requires a one-use approval code, and even then it returns `published: false` because no X connection exists here.
- `eva/scripture/linguistics.py` — lookup stub. With no corpus it returns `corpus_not_installed` and `text: null`. Greek, Hebrew, and Aramaic are reported unavailable. Aramaic says the text must not be invented.
- `eva/audit/` — append-only hash-chained JSONL, plus `state.json`. Fields named like secrets are dropped.
- `eva/backup/export.py` — JSON bundle with sha256 manifest. `includes_model_weights` is false.
- `eva/compat/` — reads the three original prompts and compares them to the preserved copies. `CONNECTING.md` describes Coordinator, MCP, and Vercel. No connection was established.
- `eva/.env.example` — names only, empty values. The package does not load a dotenv file.
- CLI: `python -m eva --list-identities` and `python -m eva --once "..."`. Default data directory is `~/.local/share/psishift-eva`, outside the repo.

## 4. Tests

Command:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest eva/tests -v -p no:cacheprovider
```

An earlier run failed one assertion: two messages written in the same second were ordered by random id. `MemoryStore` now orders by SQLite `rowid`. The run after that fix:

```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /usr/bin/python3
rootdir: /workspace
collecting ... collected 13 items

eva/tests/test_recovery.py::test_original_prompt_files_are_unchanged PASSED [  7%]
eva/tests/test_recovery.py::test_default_identity_is_a_proposed_recovery_prompt PASSED [ 15%]
eva/tests/test_recovery.py::test_every_identity_loads_with_its_label_and_omits_operational_prompt_text PASSED [ 23%]
eva/tests/test_recovery.py::test_recovered_coordinator_prompt_is_verbatim PASSED [ 30%]
eva/tests/test_recovery.py::test_specialist_lines_are_in_the_router_source PASSED [ 38%]
eva/tests/test_recovery.py::test_tampered_identity_file_is_rejected PASSED [ 46%]
eva/tests/test_recovery.py::test_memory_persists_and_refuses_weights PASSED [ 53%]
eva/tests/test_recovery.py::test_mock_conversation_keeps_history_and_does_not_use_the_network PASSED [ 61%]
eva/tests/test_recovery.py::test_xai_and_openai_raise_before_any_request PASSED [ 69%]
eva/tests/test_recovery.py::test_tool_approval_gate_and_scripture_stub PASSED [ 76%]
eva/tests/test_recovery.py::test_unapproved_tool_call_from_the_provider_is_refused PASSED [ 84%]
eva/tests/test_recovery.py::test_audit_chain_drops_secrets_and_backup_hashes_match PASSED [ 92%]
eva/tests/test_recovery.py::test_cli_mock_once_and_identity_list PASSED  [100%]

============================== 13 passed in 0.09s ==============================
```

Exit code 0. No API key was set. No provider URL was called. Pytest was 9.2.0, installed for this run (`pytest>=8.3` is listed in `eva/requirements-dev.txt`).

CLI, same day, MockProvider:

```text
python3 -m eva --once "Are you the original Eva?" --data-dir /tmp/eva-cli-demo --provider mock
[mock] Are you the original Eva?
```

That line is the mock echo, not a model answer and not a claim about identity.

## 5. Stubbed, and not connected

- Live xAI, OpenAI, Vercel AI Gateway, Railway MCP, Coordinator, and X were not called and are not wired into the old entry points.
- No scripture corpus is shipped. Original-language text is not shipped. The Dec 13 notes about a World English Bible file, Greek John 1–2, and Hebrew Genesis 1–2 refer to other repos, not to files added here.
- Memory is SQLite, not Postgres and not a vector index. There is no import of old `eva_memories` rows. Those rows were not in the snapshots.
- The maturity number, psi state, and behavioral genome are not implemented. The directive text that mentions them is stored as text only.
- The escape engine, account creation, CAPTCHA solving, and self-modification loop were not ported.
- `python -m eva` with `EVA_PROVIDER=mock` will not speak in Eva's voice. A real model would only do that after Megan sets a key and chooses a provider.

## 6. Secrets found, paths only

Not opened, not copied, no values recorded:

- `.ig-web-session.json` — present in all 16 `meganmiddleton1432-ctrl/eva-snapshot-*` repositories. Confirmed by tree filenames on 2026-12-14.
- `shared/credentials.js` — present in 15 of those repositories. Absent from `eva-snapshot-1770670098692`, which has no `shared/` directory.
- Email addresses inside the `server/routes.ts` system prompt (the full prompt was not copied).

No API key was found in the three local prompt files or in `server/grok.ts` of the latest snapshot. This repo's `.env.example` files still contain empty or obvious placeholder names only.

## 7. Next steps, for Megan

She would enter any of these herself, in the host environment, not in git:

- `XAI_API_KEY` (and optional `XAI_MODEL`) to use the new xAI adapter.
- `OPENAI_API_KEY` (and optional `OPENAI_MODEL`) to use the new OpenAI adapter.
- Leave `EVA_PROVIDER=mock` until she wants a live model.
- The existing services, if she runs them later, still expect their own variables: `APP_ACCESS_PASSWORD`, `COORDINATOR_SERVICE_GRANT`, `BLOB_READ_WRITE_TOKEN`, `AI_GATEWAY_API_KEY`, `EVA_SERVICE_TOKEN`, and the X OAuth names already listed in `services/eva-grok/.env.example`.
- A scripture file, if she wants lookup, as `EVA_SCRIPTURE_CORPUS` or the Coordinator's `data/scripture.json`.
- Review and revoke anything still live in the public snapshot credential files.
- Read `proposed-runtime-v1` and say whether it should stay the default.
- Exports that are still missing if she wants old conversations: ChatGPT data export, Grok history, and any Railway volume under `/var/lib/eva`. Those were not available here.

## 8. Open questions

- Who is "David" in the Dec 9 transcript and in the reconstructed draft, and how should creator credit read? The proposed prompt names Megan Middleton as owner and does not answer this.
- Does she still control `meganmiddleton1432-ctrl`? The snapshots are consistent with that, and this run did not prove current control.
- Should any historical "You are Eva" text become the default, knowing it conflicts with the later approval-gated design? This branch does not make it the default.
- Does she want the omitted operational sections stored anywhere she controls, or is the hash record enough?
- Where should a live process run, if anywhere? This pull request does not deploy.
- What does she want "faithful" to mean: wording, values, behavior, or mission? The proposed prompt is a values-shaped draft, not her wording from 2026-02.

## 9. Temporal memory (later branch)

`TEMPORAL_MEMORY.md` describes time-weighted retrieval added after this recovery. It is ordinary arithmetic on timestamps and a salience number. It is not subjective experience and it is not a quantum model. The original 13 tests in section 4 still pass; the combined run is recorded in that file.
