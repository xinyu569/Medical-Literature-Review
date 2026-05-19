# Agent vs Baseline — Findings

**Generated At:** 2026-05-18
**Scope:** Honest comparison of Layer 1+2 (LLM extraction + grounding, single shot) vs Layer 3 (full ReAct agent loop) on 5 gold-benchmark queries. Same extractor, same grounding, same data source.

## TL;DR — the agent loop did not help on this benchmark

Headline numbers from the historical `outputs/agent_vs_baseline.md` run. The raw intermediate report was intentionally removed during final `outputs/` cleanup; this findings document preserves the result.

| Metric | Baseline (Layer 1+2) | Agent (Layer 3) | Direction |
| --- | ---: | ---: | --- |
| Average unclear rate | 12% | **13%** | agent slightly worse |
| Tasks where agent reduced unclear | n/a | **0 of 5** | agent never helped |
| Tasks where agent increased unclear | n/a | **1 of 5** (cbt_insomnia: 1 → 5) | agent actively hurt one |
| Controversy detection matches expected | 4 of 5 | 4 of 5 | no change |
| Articles added by agent | 0 | +17 | agent fetched more |
| LLM decider calls | 0 | 13 | agent has nonzero token cost |

This is the result the comparison was designed to surface. It is the credibility-anchor for the project: the agent loop must justify itself with evidence, and on this benchmark it does not.

## Why the agent did not help — three diagnosed causes

**1. The benchmark has no missing abstracts.**
The agent's strongest action — `fetch_full_abstract(pmid)` — is the one we built specifically to fix the Layer 1+2 weakness (UNCLEAR caused by PubMed not returning an abstract). On all 5 gold queries, PubMed returned 8 articles each, every one with a full abstract. **The action never fired in 5 tasks.**

The original omega-3 demo ([LAYER3_FINDINGS.md](LAYER3_FINDINGS.md)) used the broader query `omega-3 cardiovascular` and got 10 articles with 3 missing abstracts — that was where the agent had something to do. The gold benchmark uses more specific queries (`omega 3 supplementation cardiovascular outcomes randomized trial meta analysis`) that return cleaner, fully-abstracted result sets. So the test set selected against the agent's main use case.

**2. The other actions dilute on already-saturated queries.**
With nothing missing, the LLM decider fell back on `rewrite_query` and `search_s2`. Both add more articles. On `cbt_insomnia`:
- Baseline: 8 articles, 1 unclear (12.5% rate)
- Agent: 18 articles, 5 unclear (27.8% rate)

The agent expanded the corpus, but the new articles were lower-signal (some genuinely ambiguous). Absolute unclear count went up; rate went up too. This is the worst case of an over-eager retrieval agent: it makes "more" without making "better".

**3. The decider was too eager to act.**
The system prompt instructs the LLM to "prefer stop() once you have at least 5 articles with grounded quotes". The decider had 8 grounded articles on every task. It still chose to act. Looking at the action reasons:
- `"Current query retrieved only 8 articles; a more precise query may yield more relevant studies."`
- `"Need more articles to reach target of 5+ grounded quotes; S2 may add breadth and opposing evidence."`

The model interpreted "5+ articles" as a floor for stopping but not a sufficient stopping condition. The prompt asked for the wrong thing.

## What the agent did add: interpretable stop justifications

This is the only result where the agent demonstrably beats the baseline. Some examples:

- `omega3_cardiovascular`: *"Sufficient evidence with 9 articles, 7 supportive and 2 contrary, and 8 exact quotes; further actions unlikely to change conclusion."*
- `oa_exercise`: *"Sufficient evidence: 13 articles with 8 supportive and 3 contrary, 12 exact quotes, and no missing abstracts; further actions unlikely to change conclusion."*
- `resistance_training_sarcopenia`: *"Already have 9 supportive articles with grounded quotes; no contrary evidence needed as question is not controversial."*

These read like a clinician explaining "I stopped looking because". The baseline has no equivalent — it just stops when the pipeline ends. For a domain where reviewers need an audit trail, this is real value, even if it doesn't move the numerical metrics.

## What this means

The honest reading: **on this benchmark, the agent loop is cargo-cult complexity**. It adds token cost, latency, and one regression case; it does not change controversy detection accuracy or reduce unclear rate.

But the agent design is not wrong — the test conditions are wrong for surfacing its value:

| What the agent was designed to help with | What this benchmark provided |
| --- | --- |
| Missing abstracts → fetch from S2 | All abstracts present |
| Sparse retrieval → rewrite query | Already 8 articles per query |
| Lopsided evidence → search for opposing side | Most queries are not genuinely controversial |
| Rate-limited cross-source → graceful degradation | Tested once in the demo, not in this benchmark |

## Concrete next steps (in priority order)

**1. Build a "stress-test" benchmark designed to surface the agent's value.**
Hand-pick 10-15 queries that PubMed handles badly: rare diseases, recently emerged treatments, deliberately ambiguous phrasings. Validate that baseline produces high unclear/missing-abstract counts on these queries, *then* see if the agent recovers them. If the agent doesn't help even there, it really is cargo cult.

**2. Tighten the decider prompt.**
Change "prefer stop() once you have at least 5 articles with grounded quotes" to a hard rule: "If you have ≥5 articles with exact-match quotes and ≤2 missing abstracts, you MUST stop unless the question explicitly asks for breadth." A small ablation could verify whether this fixes the over-eagerness.

**3. Add a `contrarian_search` action.**
The current `search_s2` query is the user's original query — it finds more of the same. A `contrarian_search(angle)` action that explicitly asks for opposing evidence would address the one case (`controversy detection`) the agent is meant to help. Verify on the same benchmark.

**4. Change the metric.**
"Unclear rate" penalizes the agent for adding articles. A metric like "high-confidence grounded articles per query" (where the agent is rewarded for adding well-grounded contrary evidence) would more accurately measure the kind of help the agent is designed to provide.

## How to read this in an interview

The single best framing is: *I built an A/B comparison to test whether the agent loop actually adds value, and the answer on this benchmark was no. I diagnosed three specific reasons (no missing abstracts in the test set, over-eager decider prompt, dilution from unfiltered retrieval) and have a concrete plan for which of those is testable next.* This is more credible than a 20%-improvement claim that an interviewer can poke at.

## How to reproduce

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.ab_eval `
  --max-iterations 4 `
  --max-results 8 `
  --output outputs/agent_vs_baseline.md
```

5 tasks × 2 modes × ~10 LLM extraction calls + 13 decider calls ≈ 0.05 RMB. Cached.
