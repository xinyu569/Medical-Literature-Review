# Model Comparison Findings

Generated: 2026-05-18

## TL;DR

- **Claude Haiku is the most aggressive evidence expander.** It adds the most HCG (+72) and contrary evidence (+15), and takes the expected action most often (9/12), but it also adds the most articles (+113), unclear evidence (+41), iterations (42), latency, and estimated cost.
- **GPT-4o-mini is the best cost/control trade-off in this run.** It matches DeepSeek and Haiku on expected controversy (10/12), has the lowest wall time and lowest incremental estimated cost (+0.276 RMB), while still adding +42 HCG.
- **DeepSeek is balanced but less efficient here.** It adds more HCG than GPT-4o-mini (+49 vs +42) and more contrary evidence (+8 vs +6), but takes longer and costs slightly more in this AIHubMix run.
- **Model choice changes agent behavior.** Same retrieval, same prompts, same grounding, same diagnostic logic, but different models choose different action patterns.

## Setup

All three runs used:

- benchmark: `benchmarks/hard_queries.json`
- tasks: 12
- max iterations: 4
- max results: 8
- same PubMed / Semantic Scholar retrieval code
- same LLM extraction prompt
- same Layer 3 priority-aware diagnostic + constrained decider
- same A/B report renderer with cost / latency tracking
- provider: AIHubMix OpenAI-compatible API

Models:

- `deepseek-chat`
- `claude-3-5-haiku-20241022`
- `gpt-4o-mini`

## Cross-Model Headline Table

| Metric | DeepSeek | Claude Haiku | GPT-4o-mini |
| --- | ---: | ---: | ---: |
| Tasks adding contrary evidence | 6/12 | 6/12 | 4/12 |
| Tasks adding HCG | 10/12 | 10/12 | 9/12 |
| Total contrary delta | +8 | +15 | +6 |
| Total HCG delta | +49 | +72 | +42 |
| Expected action taken | 8/12 | 9/12 | 8/12 |
| Agent matched expected controversy | 10/12 | 10/12 | 10/12 |
| Total agent iterations | 33 | 42 | 39 |
| Agent article delta | +77 | +113 | +59 |
| Agent unclear delta | +30 | +41 | +18 |
| Incremental LLM calls | +102 | +144 | +92 |
| Incremental estimated cost | +0.306 RMB | +0.432 RMB | +0.276 RMB |
| Incremental wall time | +360.3s | +681.3s | +211.2s |
| Cost per added HCG | +0.006 RMB | +0.006 RMB | +0.007 RMB |

## Per-Failure-Mode Breakdown

| Failure mode | DeepSeek | Claude Haiku | GPT-4o-mini | Read |
| --- | --- | --- | --- | --- |
| `sparse_retrieval` | HCG +12, contrary +1, expected action 2/3 | HCG +10, contrary +0, expected action 1/3 | HCG +9, contrary +0, expected action 1/3 | DeepSeek is best on action fit and HCG without Haiku-level bloat. |
| `contrary_underrepresented` | HCG +13, contrary +2, expected action 2/3 | HCG +36, contrary +10, expected action 3/3 | HCG +20, contrary +4, expected action 2/3 | Haiku is strongest but also most expansion-heavy. |
| `implicit_controversy` | HCG +21, contrary +4, expected action 3/3 | HCG +15, contrary +4, expected action 3/3 | HCG +11, contrary +1, expected action 3/3 | DeepSeek and Haiku both surface more controversy than GPT-4o-mini. |
| `abstract_missing` | HCG +1, contrary +0, expected action 1/2 | HCG +6, contrary +0, expected action 2/2 | HCG +0, contrary +0, expected action 2/2 | Haiku works hardest on missing abstracts; GPT-4o-mini follows actions but gets little gain. |
| `needs_contrarian_search` | HCG +2, contrary +1, expected action 0/1 | HCG +5, contrary +1, expected action 0/1 | HCG +2, contrary +1, expected action 0/1 | None selected the labeled expected action, but all added contrary evidence. |

## Decider Behavior Differences

**DeepSeek** is relatively balanced. It often follows the diagnostic structure, uses `search_s2` for breadth, and stops earlier than Haiku. It did surface a transient failure on `salk_polio_vaccine` where the decider call failed and safely stopped. That is a useful robustness signal, but it also means one abstract-missing case was under-explored.

**Claude Haiku** is the most proactive. It frequently chains `contrarian_search`, `search_s2`, `rewrite_query`, and `fetch_full_abstract` in the same task. This produces the largest HCG and contrary gains, especially on `omega3_atrial_fibrillation`, `statin_muscle_pain`, and `vitamin_d_mortality`. The downside is visible: article delta +113 and unclear delta +41.

**GPT-4o-mini** is more concise. It often chooses reasonable actions but stops with less expansion. It has the lowest wall time and lowest incremental estimated cost. It is also less aggressive at surfacing contrary evidence on implicit controversy, especially compared with DeepSeek/Haiku.

## Cost vs Quality Trade-Off

The best resume-friendly conclusion is not "one model wins everywhere."

The useful conclusion is:

> On the same 12-task hard benchmark, Claude Haiku produced the largest evidence expansion (+72 HCG, +15 contrary) but at the highest cost, latency, and retrieval bloat. GPT-4o-mini matched the same expected-controversy score (10/12) with the lowest incremental wall time and cost, while DeepSeek sat between them with stronger controversy expansion than GPT-4o-mini but less bloat than Haiku.

If choosing a default model for a practical demo, **GPT-4o-mini is the best efficiency baseline** from this run.

If choosing a model for maximum evidence discovery, **Claude Haiku is the most aggressive**, but it needs stronger budget and bloat controls.

If choosing a model for a balanced medical-review narrative, **DeepSeek remains defensible** because the rest of the system was developed and debugged on it, and its behavior is less expansion-heavy than Haiku.

## Limitations

- 12 tasks is still too small for statistical claims.
- This is one run per model, not an averaged multi-seed evaluation.
- All three models are routed through AIHubMix, not direct vendor APIs, so latency includes provider routing overhead.
- AIHubMix may route `deepseek-chat` to an internal flash variant; exact backend behavior is provider-dependent.
- Baseline and agent share caches and retrieval code, but model-specific extraction and decider outputs can still change both baseline and agent metrics.
- Estimated cost is call-level, not token-level. It is useful for relative budget tracking but not billing-grade accounting.

## How To Reproduce

Run sequentially, not in parallel. Parallel runs caused SSL / upstream timeout failures.

```powershell
$env:AIHUBMIX_API_KEY = "..."

python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "deepseek-chat" `
  --output outputs/agent_vs_baseline_hard_deepseek.md

python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "claude-3-5-haiku-20241022" `
  --output outputs/agent_vs_baseline_hard_haiku.md

python -m med_review_agent.ab_eval `
  --gold benchmarks/hard_queries.json `
  --max-iterations 4 --max-results 8 `
  --provider aihubmix --llm-model "gpt-4o-mini" `
  --output outputs/agent_vs_baseline_hard_gpt4omini.md
```

For local use without printing or saving the key:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_model_comparison_with_key.ps1
```
