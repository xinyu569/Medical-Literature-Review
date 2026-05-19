# Medical Literature Review Agent

一个面向医学文献综述的多层 RAG Agent。它不是简单的“检索 + 生成”demo，而是把医学综述拆成可审计的检索、引用核验、LLM 抽取、quote grounding、争议证据呈现和 Agent 决策循环。

## System Architecture

```text
User query
  -> PubMed retrieval + fallback
  -> Semantic Scholar enrichment / cross-source verification
  -> DOI / PMID / title similarity deduplication
  -> Citation verification
       verified / likely_verified / unverified / not_checked
  -> Layer 1: LLM extraction
       PICO / direction / confidence / supporting quote
  -> Layer 2: quote grounding
       exact / fuzzy / hallucinated / not_applicable
  -> Controversy summary
       supportive / contrary / unclear
  -> Layer 3: ReAct agent loop
       priority-aware diagnostic -> constrained LLM decider -> action -> outcome
  -> Structured markdown report
```

Layer 3 supports five actions:

- `rewrite_query`
- `search_s2`
- `fetch_full_abstract`
- `contrarian_search`
- `stop`

The latest agent uses a priority-aware two-stage decider. A deterministic diagnostic layer identifies the current blocking issue and any unresolved lower-priority issues, then the LLM chooses from the union of allowed actions.

## Core Improvements

- **Citation reliability:** PMID / DOI / title / year checks are surfaced as `verified`, `likely_verified`, `unverified`, or `not_checked`; uncertain citations are not silently dropped.
- **Grounded LLM extraction:** the LLM extracts PICO, direction, confidence, and supporting quote, then the quote is checked against the source abstract.
- **Explicit controversy handling:** supportive, contrary, and unclear evidence are displayed separately so disagreement in the literature is visible.
- **Agent loop with audit trail:** each action has a reason, outcome, and utility signal, making the loop inspectable rather than a black-box agent.
- **Cost / latency tracking:** A/B reports include wall-clock time, extractor calls, decider calls, estimated LLM cost, and incremental cost per added HCG article.

## Benchmark Summary

Layer 1+2 omega-3 grounded demo:

- 6/6 LLM supporting quotes exact-match the original abstract.
- Hallucination rate: 0%.
- Main limitation: LLM extraction is conservative and may classify missing-abstract or weakly stated evidence as `UNCLEAR`.

Ordinary 5-task Gold A/B:

- Agent did not improve unclear rate on easy/complete queries.
- This negative result exposed that an agent loop can add noise when baseline retrieval is already sufficient.
- See `outputs/AB_FINDINGS.md`.

25-task gold benchmark:

- `benchmarks/gold_25_tasks.json` expands the hand-labeled task set to 25 medical queries.
- It covers negative controls plus sparse retrieval, abstract-missing, contrary-underrepresented, implicit-controversy, and contrarian-search cases.
- PMID-level labels are kept optional so the benchmark can support both task-level A/B evaluation now and finer direction-label evaluation later.
- A/B output now includes cost and latency accounting so the agent can be evaluated as a trade-off, not just an accuracy score.

12-task hard benchmark:

| Metric | V3 prompt + utility | V4 two-stage | V5 priority-aware |
| --- | ---: | ---: | ---: |
| Expected action taken | 6/12 | 8/12 | 8/12 |
| Article delta | +69 | +53 | +73 |
| Unclear delta | +26 | +20 | +31 |
| HCG delta | +41 | +32 | +42 |
| Contrary delta | +6 | +3 | +5 |
| Expected controversy match | 9/12 | 8/12 | 8/12 |

Interpretation: V4 improves action control and reduces retrieval bloat, but is more conservative and finds fewer contrary articles. V5 restores more contrary discovery with priority-aware diagnostics, but also increases article bloat and unclear evidence. This is a control-system trade-off, not a universal accuracy win.

Known limitation:

- `mammography_age_40` is an unresolved edge case. V4/V5 correctly identify it as an implicit controversy task and allow broader search, but the agent still fails to surface contrary evidence. In V5, the candidate set includes `contrarian_search`, yet the LLM spends remaining turns on `fetch_full_abstract`.
- We intentionally stop here instead of adding another escalation policy just to rescue one benchmark task. The next principled improvement would be action ranking or an escalation rule, e.g. after low-utility abstract fetches, unresolved controversy should outrank more fetch attempts.

Key reports:

- `docs/READING_ORDER.md`
- `outputs/agent_vs_baseline_hard_v5.md`
- `outputs/HARD_AB_FINDINGS_V5.md`
- `outputs/LAYER1_2_FINDINGS.md`
- `outputs/LAYER3_FINDINGS.md`
- `outputs/AB_FINDINGS.md`
- `outputs/MODEL_COMPARISON.md` — same hard benchmark, three LLMs (DeepSeek / Claude Haiku / GPT-4o-mini) via AIHubMix; verifies the controversy-match score (10/12) holds across all three, indicating the win comes from architecture rather than model choice.
- `outputs/FINAL_DEMO_CASE.md`

## Quick Start

Run tests:

```powershell
python -m pytest
```

Run the non-LLM omega-3 demo:

```powershell
python -m med_review_agent.cli "omega 3 supplementation cardiovascular outcomes randomized trial meta analysis" --max-results 5 --min-results 5 --output outputs/demo_omega3_cardiovascular.md
```

Run the LLM grounded demo:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.cli "omega 3 supplementation cardiovascular outcomes randomized trial meta analysis" --max-results 5 --min-results 5 --direction-extractor llm --output outputs/demo_omega3_llm_grounded.md
```

Run the Layer 3 agent:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.agent "omega 3 cardiovascular benefit" --max-iterations 4 --max-results 8 --min-results 3 --output outputs/agent_omega3_cardiovascular.md
```

Run hard benchmark A/B:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.ab_eval --gold benchmarks/hard_queries.json --max-iterations 4 --max-results 8 --output outputs/agent_vs_baseline_hard_v5.md
```

Run 25-task gold A/B:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.ab_eval --gold benchmarks/gold_25_tasks.json --max-iterations 4 --max-results 8 --output outputs/agent_vs_baseline_gold25.md
```

Override the approximate call-level cost used in reports:

```powershell
python -m med_review_agent.ab_eval --gold benchmarks/gold_25_tasks.json --llm-cost-per-call-rmb 0.003 --output outputs/agent_vs_baseline_gold25.md
```

For local development, `scripts/run_hard_benchmark_with_key.ps1` opens a local password-style prompt for the DeepSeek key so it does not need to be pasted into chat or committed.

## Safety Boundary

This project is for literature review assistance only. It does not provide diagnosis, treatment, or medication advice. The benchmark evaluates retrieval behavior, citation reliability, grounding, and controversy surfacing; it does not claim clinical correctness.
