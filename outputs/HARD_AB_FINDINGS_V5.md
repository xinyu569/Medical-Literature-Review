# Hard Benchmark V5 Findings: Priority-Aware Diagnostic

Generated: 2026-05-18

## Question

Does priority-aware diagnostic fix the V4 failure where `abstract_missing` masked an unresolved `implicit_controversy` problem?

V5 changes diagnostic from a single failure mode:

```text
failure_mode = abstract_missing
allowed_actions = fetch_full_abstract / rewrite_query / stop
```

to a blocking + unresolved structure:

```text
blocking = abstract_missing
unresolved = implicit_controversy
allowed_actions = fetch_full_abstract / rewrite_query / search_s2 / contrarian_search / stop
```

The goal is to preserve the blocking action while still allowing escalation toward unresolved controversy or contrary-evidence gaps.

## Result

V5 partially works. It restores more evidence expansion and contrary discovery, but it does not fix the specific `mammography_age_40` controversy miss.

| Metric | V4 two-stage | V5 priority-aware | Interpretation |
| --- | ---: | ---: | --- |
| Expected action taken | 8/12 | 8/12 | No change |
| Agent matched expected controversy | 8/12 | 8/12 | No change |
| Tasks adding contrary evidence | 2/12 | 4/12 | Improved |
| Total contrary delta | +3 | +5 | Improved |
| Total HCG delta | +32 | +42 | Improved |
| Total article delta | +53 | +73 | More retrieval bloat |
| Total unclear delta | +20 | +31 | More noise |

## The Specific Dropped Task

`mammography_age_40` remains unresolved:

| Version | Expected / baseline / agent | Contrary | HCG | Articles |
| --- | --- | --- | --- | --- |
| V3 | yes / no / yes | 0->2 | 6->12 | 8->23 |
| V4 | yes / no / no | 0->0 | 6->9 | 8->18 |
| V5 | yes / no / no | 0->0 | 6->7 | 8->15 |

V5 trace:

```text
1. search_s2
2. fetch_full_abstract
3. fetch_full_abstract
4. fetch_full_abstract
```

So the candidate-set bottleneck was removed, but the LLM still prioritized the blocking `abstract_missing` actions over unresolved `implicit_controversy`.

## Interpretation

The V4 diagnosis was right: single-mode diagnostic was too narrow.

The V5 fix is directionally right because it restores union candidates and improves contrary discovery overall. But the specific mammography miss shows that candidate union alone is not enough. The LLM needs an escalation policy:

```text
If unresolved contains implicit_controversy
AND search_s2 has already been tried
AND fetch_full_abstract failed or added low utility
AND contrary remains 0
THEN prefer contrarian_search over another fetch_full_abstract.
```

Without that policy, the decider can spend all remaining turns on blocking cleanup even when the unresolved controversy is more important.

## Recommendation

Keep the priority-aware diagnostic architecture.

Do not revert to single failure mode.

Next change should be small:

1. Add an escalation hint to the observation when unresolved controversy remains after low-utility fetch attempts.
2. Optionally rank allowed actions into `preferred_actions` and `allowed_actions`, instead of one flat union.
3. Stop after at most two failed `fetch_full_abstract` attempts for the same blocking episode.

This keeps the V5 flexibility while preventing missing abstracts from consuming the entire agent budget.
