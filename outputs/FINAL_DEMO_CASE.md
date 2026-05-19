# Final Demo Case

Recommended demo: omega-3 cardiovascular benefit / cardiovascular outcomes.

## Why This Demo

Omega-3 is the best final demo case because it is:

- medically familiar enough for most interviewers;
- not too niche;
- connected to real evidence tension: cardiovascular benefit vs adverse/risk signals such as atrial fibrillation;
- strong for showing citation verification, evidence level, LLM extraction, quote grounding, and controversy presentation.

## Files To Show

Primary files:

- `outputs/LAYER1_2_FINDINGS.md`
- `outputs/LAYER3_FINDINGS.md`
- `outputs/agent_vs_baseline_hard_v5.md`
- `outputs/HARD_AB_FINDINGS_V5.md`

Supporting files:

- `outputs/AB_FINDINGS.md`
- `docs/READING_ORDER.md`
- `docs/PROJECT_STATUS_AND_PLAN.md`

## What To Point Out In 5 Minutes

1. The system does not let the LLM free-write a review.

   It first retrieves articles, verifies citations, extracts structured evidence, and grounds quotes back to abstracts.

2. Layer 1 extracts structured medical information.

   The LLM outputs PICO, direction, confidence, and a supporting quote.

3. Layer 2 verifies the supporting quote.

   In the omega-3 grounded demo, 6/6 LLM supporting quotes exact-match the original abstract, giving a 0% hallucination rate for that demo.

4. Layer 3 is a real agent loop.

   The agent observes missing abstracts, grounding quality, citation status, controversy split, HCG count, and prior action utility. It then chooses among `rewrite_query`, `search_s2`, `fetch_full_abstract`, `contrarian_search`, and `stop`.

5. The project includes honest evaluation.

   The ordinary gold benchmark showed a negative result: agent expansion can add noise when baseline retrieval is already sufficient. The hard benchmark then tested the intended failure modes. V5 priority-aware diagnostic restores more contrary discovery than V4, but also increases article bloat and unclear evidence. That trade-off is the honest final story.

## Best Demo Command

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.agent "omega 3 cardiovascular benefit" --max-iterations 4 --max-results 8 --min-results 3 --output outputs/agent_omega3_cardiovascular.md
```

For safer local use, prefer the popup script for benchmarks instead of pasting keys:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_hard_benchmark_with_key.ps1 -Limit 12 -MaxIterations 4 -MaxResults 8 -Output outputs\agent_vs_baseline_hard_v5.md
```

## What Not To Claim

Do not claim that the agent universally improves accuracy.

The correct claim is:

> The agent is most useful on failure modes like sparse retrieval, missing abstracts, and underrepresented contrary evidence. On easy queries, it can add noise. I measured that, then added action utility, priority-aware diagnostics, and cost/latency accounting to make the trade-off explicit.

That framing is more credible than a blanket accuracy claim.
