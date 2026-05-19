# Handoff: Model Comparison Phase

Status as of last Claude session. Pick up from here.

## Goal

Run the 12-task `benchmarks/hard_queries.json` A/B benchmark on 3 LLMs through AIHubMix, produce a side-by-side comparison report, write `outputs/MODEL_COMPARISON.md`.

Selected models (all routed through AIHubMix, OpenAI-compatible):
- `deepseek-chat`
- `claude-3-5-haiku-20241022`
- `gpt-4o-mini`

## What is already done

1. **Provider abstraction wired** in `med_review_agent/llm_extractor.py`:
   - `PROVIDER_PRESETS` dict with `deepseek` and `aihubmix` entries (base_url, default_model, env_var, cache_dir).
   - `build_openai_compatible_client(provider, api_key, model, base_url, cache_dir)` builds a `DeepSeekClient` with the right settings.
   - `build_openai_compatible_extractor(...)` wraps that into an LLMDirectionExtractor.
   - `build_extractor("llm", provider=..., base_url=...)` extended to route through the new helpers.

2. **CLI flags added** in `med_review_agent/ab_eval.py`:
   - `--provider {deepseek,aihubmix}` (default `deepseek`)
   - `--api-key` (generic; also still accepts legacy `--deepseek-api-key`)
   - `--base-url` (override)
   - `--llm-model` (defaults to provider preset's default)
   - Cache dirs are per-provider (`.cache/aihubmix/`, `.cache/aihubmix_decider/`).

3. **Bug fixed** in `DeepSeekClient.chat_json`:
   - Now catches `TimeoutError` and `ConnectionError` in addition to `URLError` and `HTTPError`.
   - Default `timeout_seconds` bumped 60 → 120.
   - `max_retries` bumped 2 → 3, `retry_delay_seconds` 1.0 → 1.5.
   - This was the cause of the SSL read-timeout crashes observed when running the full 12-task benchmark.

4. **Smoke tests passed** on all 3 models (3-task subset):
   - `outputs/model_smoke_deepseek.md`
   - `outputs/model_smoke_haiku.md`
   - `outputs/model_smoke_gpt4omini.md`
   - All 3 reports rendered correctly, including the cost/latency table.
   - Early signal (3-task only, do not over-interpret):
     - DeepSeek: HCG delta +9, 7 iterations, ~0.07 RMB
     - Claude Haiku: HCG delta +6, 8 iterations
     - GPT-4o-mini: HCG delta +7, added HCG in 3/3 tasks

5. **All tests pass**: `python -m pytest` → 82/82.

## What is pending

### Step 1 — Run full 12-task benchmark on each model (sequentially, NOT parallel)

Parallel runs caused SSL timeouts even after the patch; AIHubMix appears to be sensitive to long-lived concurrent connections from one client. Sequential should work.

DeepSeek run is currently in progress as background task `b34kh5sa1` from the last Claude session. Its output is at:
`C:\Users\aseet\AppData\Local\Temp\claude\F--RAG\6554980b-7f3f-4cfc-8219-542a891f8bec\tasks\b34kh5sa1.output`

If it finished successfully, `outputs/agent_vs_baseline_hard_deepseek.md` already exists. Check it first; only re-run if missing or empty.

Commands (run one at a time, in this order):

```powershell
# 1. DeepSeek (skip if already done)
python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "deepseek-chat" `
  --api-key "<AIHUBMIX_KEY>" `
  --output outputs/agent_vs_baseline_hard_deepseek.md

# 2. Claude Haiku
python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "claude-3-5-haiku-20241022" `
  --api-key "<AIHUBMIX_KEY>" `
  --output outputs/agent_vs_baseline_hard_haiku.md

# 3. GPT-4o-mini
python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "gpt-4o-mini" `
  --api-key "<AIHUBMIX_KEY>" `
  --output outputs/agent_vs_baseline_hard_gpt4omini.md
```

Each takes ~7-10 minutes. Each costs roughly 2-5 RMB depending on model.

Security note: the AIHubMix key was leaked in chat. The user knows to rotate it; do not store it in the repo.

### Step 2 — Write `outputs/MODEL_COMPARISON.md`

Once all three `agent_vs_baseline_hard_<model>.md` reports exist, write a comparison doc that pulls headline numbers from each. Required structure:

1. **TL;DR**: 3-4 bullets, model rankings on the dimensions that actually matter (extraction quality, decider quality, cost).
2. **Setup**: same hard benchmark, same prompts, only the LLM model differs. Routed through AIHubMix.
3. **Cross-model headline table** with columns:
   - Tasks where agent added contrary evidence
   - Tasks where agent added HCG
   - Expected action taken (X/12)
   - Agent matched expected_controversy (X/12)
   - Total agent iterations
   - Total estimated cost (RMB)
   - Total wall-clock seconds
4. **Per-failure-mode breakdown**: which model is better on `sparse_retrieval`, `contrary_underrepresented`, `implicit_controversy`, `abstract_missing`, `needs_contrarian_search`. Pull from the per-model "Breakdown by failure mode" tables.
5. **Decider behavior differences**: e.g. does GPT-4o-mini use `contrarian_search` more? Does Haiku stop earlier? Pull from per-task agent traces.
6. **Cost vs quality trade-off paragraph**: what's the cheapest model that still delivers most of the value? This is the centerpiece of the resume narrative — "I chose X because it delivers Y% of GPT-4o-mini's value at Z% of the cost".
7. **Limitations**: 12-task benchmark too small, single run not averaged, all models via AIHubMix not direct API (slight latency floor), AIHubMix routes `deepseek-chat` to `deepseek-v4-flash` automatically.
8. **How to reproduce**: the 3 commands above.

Tone: match the existing FINDINGS docs (honest, surface negative results, no marketing language). Read `outputs/HARD_AB_FINDINGS_V5.md` for style reference.

### Step 3 — Update reading order

Add `outputs/MODEL_COMPARISON.md` to `docs/READING_ORDER.md` after the V5 hard findings. Update `docs/interview_pitch.md` 3-minute version to mention the model comparison ("I also ran the agent loop on DeepSeek vs Claude Haiku vs GPT-4o-mini through a unified OpenAI-compatible client to verify that the decider behavior wasn't just a quirk of one model.").

### Step 4 — Final sanity

```powershell
python -m pytest      # should stay 82/82
```

Update `docs/PROJECT_STATUS_AND_PLAN.md` Section 0 ("最新进展") with a line about the model comparison being completed.

## Files modified in this session

- `med_review_agent/llm_extractor.py` — provider presets, build_openai_compatible_*, retry/timeout patch
- `med_review_agent/ab_eval.py` — new CLI flags, provider-aware client construction
- `outputs/model_smoke_deepseek.md`, `model_smoke_haiku.md`, `model_smoke_gpt4omini.md` — smoke results

## Files NOT modified

- All existing tests still pass unchanged.
- Existing `DeepSeekClient`, `DeepSeekAuthError`, `DeepSeekTransientError`, `build_extractor` signatures are backward compatible.
