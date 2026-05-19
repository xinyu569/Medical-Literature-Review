# Layer 3 Findings — Agent Loop

**Generated At:** 2026-05-18
**Scope:** A multi-turn ReAct-style agent loop built on top of Layer 1 (LLM extraction) + Layer 2 (quote grounding). The agent now uses priority-aware diagnostics plus an LLM decider to pick from a constrained action set.

## TL;DR

- The agent ran 4 iterations on `omega-3 cardiovascular`, picked **three different PMIDs** for `fetch_full_abstract` (one per iteration, never repeating), then terminated with a medically reasoned stop justification.
- Building the loop surfaced **two real production failure modes**, both fixed: (a) an unhandled S2 rate-limit crashed the whole agent; (b) the LLM kept retrying the same PMID when its outcome wasn't visible in observation.
- The fix for (b) — surfacing per-action outcomes back into the next observation — was the single change that made the loop behave like an agent instead of a stuck retry. Documented as a transferable pattern.
- Cost per query: ~4 DeepSeek decider calls × ~600 tokens ≈ 2,400 tokens, well under 0.01 RMB. Cached at `.cache/deepseek_decider/`.

## Architecture

Single module: [med_review_agent/agent.py](../med_review_agent/agent.py).

```
run_agent(query):
    state = initialize(query)                # PubMed search + LLM extraction
    for _ in range(max_iterations):
        diagnostic = diagnose_failure_mode(state)
        observation = build_observation(state, diagnostic)
        action = decider.decide(observation, state.history)   # LLM call, JSON action
        if action.type == STOP: break
        if duplicate(action, state.history): break             # safety net
        state = execute_action(action, state)                  # mutates articles + extractions
    return build_review_report(state)
```

**5 actions:**
- `rewrite_query(new_query)` — re-run PubMed with a different query
- `search_s2(query)` — pull more papers from Semantic Scholar
- `fetch_full_abstract(pmid)` — fill a missing abstract from S2
- `contrarian_search(contrarian_query)` — actively search for opposing evidence
- `stop()` — terminate

**Decider:** [LLMDecider](../med_review_agent/agent.py) wraps a `DeepSeekClient`; returns a structured action via JSON mode. The latest version first diagnoses blocking and unresolved failure modes, then constrains the action set. Transient errors fall back to `stop()` rather than crashing.

**Observation** (the user-message text the LLM sees each turn):
- `Retrieved: N articles`
- `Articles missing abstract: K (PMIDs: ...)`
- Controversy split (supportive/contrary/unclear counts)
- Grounding split (exact/fuzzy/hallucinated/no_quote)
- Citation verification split (verified/likely/unverified/not_checked)
- Recent action history with **per-action outcome string**

**Safety nets:**
- `max_iterations` hard cap
- `duplicate-guard` (same action+args twice → break)
- S2 rate-limit / network errors swallowed into outcome strings, never raised

## Real Run Trace

Command:
```
python -m med_review_agent.agent "omega-3 cardiovascular" --max-iterations 4
```

Trace from the omega-3 agent demo run:

| Iter | Action | LLM reason | Outcome |
| ---: | --- | --- | --- |
| 0 | PubMed initial | original query | 10 articles, 3 missing abstract |
| 1 | `fetch_full_abstract(33549246)` | "Missing abstract for this article; retrieving it may clarify its stance and reduce unclear count." | S2 found paper but no abstract |
| 2 | `fetch_full_abstract(37968024)` | (same reason, different PMID) | S2 rate-limit |
| 3 | `fetch_full_abstract(38126490)` | "Two previous fetch attempts failed; try the last missing abstract to reduce unclear count." | S2 found paper but no abstract |
| 4 | `stop()` | "All missing abstracts could not be retrieved, but we have 6 supportive articles with exact quotes and no contrary evidence; further actions are unlikely to change the conclusion." | terminated |

What this trace demonstrates:

1. **The LLM did not repeat itself.** Each fetch targeted a different PMID. It saw the failure of fetch #1 in its history and picked PMID #2; saw two failures and explicitly mentioned them in the reason for fetch #3.
2. **The LLM gave a domain-appropriate stop justification.** "6 supportive + 0 contrary, missing abstracts won't change that conclusion" is a real clinical-evidence argument, not just "I'm out of ideas."
3. **The S2 rate limit (mid-loop) was handled gracefully.** Instead of crashing the agent, it became an outcome string the LLM read and routed around.

## Failure Modes Caught During Development

### Mode 1: Unhandled S2 exception crashed the whole agent

First real run with the new key:
```
SemanticScholarRateLimitError: Semantic Scholar API rate limit exceeded.
```
The agent had spent its turns, made decisions, and was killed by a non-fatal upstream error.

**Fix:** wrap `s2.search` and `s2.find_by_pmid` calls in `try/except (SemanticScholarRateLimitError, SemanticScholarTransientError)` inside `execute_action`. The exception becomes an outcome string. Verified by a new test (`test_search_s2_rate_limit_is_recorded_not_raised`, `test_fetch_full_abstract_rate_limit_is_recorded_not_raised`).

This is the kind of robustness that matters in production: any external dependency can fail; the agent loop must treat that as state, not as an exit signal.

### Mode 2: LLM kept retrying the same PMID

Initial run with the original observation builder: the agent picked `fetch_full_abstract(33549246)` twice in a row. The first call returned no abstract from S2, but the model's next observation only said "Articles missing abstract: 3 (PMIDs: 33549246, ...)" — the failure of the prior fetch wasn't surfaced. So from the model's perspective, the right move was still to fetch that PMID.

The duplicate guard caught this and stopped the loop after 1 useful iteration.

**Fix:** record an `outcome` string per executed action in `state.action_outcomes`, then render it back into the next observation's history section:
```
Recent action history:
1. fetch_full_abstract(pmid=33549246) -- reason -> outcome: S2 found paper but no abstract available
```
With this single change, the next run had 4 iterations of distinct, sensible decisions instead of 1.

**Transferable lesson:** any ReAct loop where the LLM's prior actions can fail silently will get stuck retrying. Always feed action outcomes back into the next observation.

## What the Agent Loop Adds vs Layer 1+2

| Capability | Layer 1+2 | Layer 3 |
| --- | --- | --- |
| Extract direction + PICO + quote per article | yes | yes (unchanged) |
| Verify quote against source abstract | yes | yes (unchanged) |
| **Recover from missing PubMed abstracts** | no — articles stay UNCLEAR | **yes — agent fetches from S2** |
| **Decide when more searching is worth it** | n/a — fixed pipeline | **yes — diagnostic + LLM decider per turn** |
| **Provide a stop justification** | n/a | **yes — interpretable narrative** |
| **Tolerate upstream API failures** | partial (cache fallback) | **yes — failures become observations** |

The most user-facing change: the agent's stop justification is now a paragraph the reviewer can audit ("here's why I stopped and what evidence I have"), not a silent end-of-pipeline.

## Limitations

- **DeepSeek `deepseek-chat` decisions are not deterministic across runs.** Cached at `.cache/deepseek_decider/` for reproducibility, but cache invalidates if observation text changes.
- **No tool / function-call API.** Actions are parsed from JSON. A schema-validated function-call API (Anthropic tool use, OpenAI tool calls) would be more robust against malformed output; current implementation falls back to `stop()` on parse failure.
- **Observation is text, not structured.** The LLM has to re-parse signals each turn. A separate structured-state representation could let the decider use deterministic features for cheaper actions.
- **Max iterations = 4 is conservative.** Suitable for demo but truncates exploration on harder queries.
- **Budget is tracked but not enforced.** A/B reports now include wall time, extractor calls, decider calls, estimated LLM cost, and incremental cost per added HCG article. The loop still does not enforce a hard monetary budget.
- **The 2-iteration retry pattern (different PMIDs) costs 2 wasted S2 calls per attempt.** A smarter agent could batch fetch_full_abstract requests in one action.

## How to Reproduce

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python -m med_review_agent.agent "omega-3 cardiovascular" `
  --max-iterations 4 `
  --output outputs/agent_omega3_cardiovascular.md
```

Decider responses are cached at `.cache/deepseek_decider/`; extractor responses at `.cache/deepseek/`. Reruns of an identical observation are free.

## Test Coverage

Current test suite passes. Agent-specific tests in [tests/test_agent.py](../tests/test_agent.py):
- Loop terminates on STOP, on duplicate, on max_iterations
- Each action executor mutates state correctly (`fetch_full_abstract` fills missing, `search_s2` adds articles, `rewrite_query` adds articles)
- Observation includes all key signals
- Malformed decider payloads fall back to STOP
- LLMDecider transient error returns STOP rather than raising
- S2 rate-limit errors become outcomes, not exceptions (both action paths)
- `build_report_from_state` produces a renderable ReviewReport with agent trace
