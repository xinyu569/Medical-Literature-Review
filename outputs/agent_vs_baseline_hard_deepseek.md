# Agent vs Baseline Comparison

**Generated At:** 2026-05-18 22:33:37
**Tasks:** 12

## What this measures

For each query the system runs in two modes:

- **Baseline (Layer 1+2):** single-shot PubMed search -> LLM extraction -> quote grounding. No agent loop.
- **Agent (Layer 3):** the same pipeline wrapped in a ReAct loop with 5 actions (rewrite_query, search_s2, fetch_full_abstract, contrarian_search, stop). The LLM decides per turn whether to gather more evidence or terminate.

The point of the comparison: does the agent loop actually change outcomes, or is it cargo-cult complexity?

## Quality-weighted summary (the headline)

- Tasks where agent added contrary evidence (contrary count up): **6/12**
- Tasks where agent added high-confidence grounded articles: **10/12**
- Total contrary delta (agent - baseline): +8
- Total high-confidence grounded delta: +49
- Baseline matched expected_controversy: 9/12
- Agent matched expected_controversy: 10/12

## Operational summary

- Average baseline unclear rate: 35%
- Average agent unclear rate: 39%
- Total unclear delta (agent - baseline): +30 articles
- Total article delta (agent - baseline): +77 articles
- Total abstract-missing delta (agent - baseline): +10 articles
- Tasks where agent reduced unclear: 0/12
- Tasks where agent made no difference: 5/12
- Tasks where agent increased unclear: 7/12
- Total agent iterations: 33
- Total agent actions executed: 33

## Cost and latency summary

| Mode | Wall time | Extractor calls | Decider calls | Est. LLM cost |
| --- | ---: | ---: | ---: | ---: |
| Baseline | +110.3s | +87 | +0 | +0.261 RMB |
| Agent | +470.6s | +155 | +34 | +0.567 RMB |
| Agent - baseline | +360.3s | +68 | +34 | +0.306 RMB |

- Incremental estimated cost per added HCG article: +0.006 RMB
- Cost is call-level and approximate; cached calls are still counted as LLM invocations for comparability.

## Did the agent pick the expected action?

- Tasks with an expected_agent_action label: 12
- Tasks where the agent took that action at least once: 8/12

## Breakdown by failure mode

| Failure mode | Tasks | Avg unclear delta | Total contrary delta | Total HCG delta | Expected action taken |
| --- | ---: | ---: | ---: | ---: | --- |
| abstract_missing | 2 | +1.0 | +0 | +1 | 1/2 |
| contrary_underrepresented | 3 | +0.3 | +2 | +13 | 2/3 |
| implicit_controversy | 3 | +6.7 | +4 | +21 | 3/3 |
| needs_contrarian_search | 1 | +0.0 | +1 | +2 | 0/1 |
| sparse_retrieval | 3 | +2.3 | +1 | +12 | 2/3 |

## Per-task comparison

| Task | Failure mode | Articles | Contrary | HCG | Unclear | Controversy (exp/base/agent) | Iters | LLM calls | Expected action taken |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| ldn_fibromyalgia | sparse_retrieval | 8->20 | 1->2 | 4->11 | 3->8 | no / yes / yes | 3 | 23 | yes |
| fmt_ulcerative_colitis | sparse_retrieval | 8->15 | 0->0 | 6->11 | 2->4 | yes / no / no | 4 | 17 | yes |
| iv_vitamin_c_sepsis | sparse_retrieval | 8->8 | 4->4 | 6->6 | 2->2 | yes / yes / yes | 1 | 9 | no |
| omega3_atrial_fibrillation | contrary_underrepresented | 8->10 | 0->1 | 7->10 | 1->1 | yes / no / yes | 2 | 13 | yes |
| statin_muscle_pain | contrary_underrepresented | 8->11 | 2->2 | 5->8 | 2->2 | yes / yes / yes | 2 | 13 | no |
| vitamin_d_mortality | contrary_underrepresented | 8->16 | 1->2 | 6->13 | 2->3 | yes / yes / yes | 2 | 18 | yes |
| mammography_age_40 | implicit_controversy | 8->21 | 2->2 | 8->14 | 0->7 | yes / yes / yes | 4 | 22 | yes |
| psa_screening_mortality | implicit_controversy | 8->18 | 1->2 | 7->12 | 1->6 | yes / yes / yes | 4 | 18 | yes |
| hrt_menopause_cardiovascular | implicit_controversy | 8->27 | 2->5 | 5->15 | 3->11 | yes / yes / yes | 4 | 29 | yes |
| streptokinase_mi | abstract_missing | 8->9 | 0->0 | 3->4 | 5->7 | no / no / no | 4 | 10 | yes |
| salk_polio_vaccine | abstract_missing | 8->8 | 0->0 | 0->0 | 8->8 | no / no / no | 1 | 5 | no |
| cbd_anxiety | needs_contrarian_search | 8->10 | 2->3 | 3->5 | 5->5 | yes / yes / yes | 2 | 12 | no |

## Per-task agent traces

### ldn_fibromyalgia

**Query:** `low dose naltrexone fibromyalgia`
**Notes:** Niche off-label use. Baseline often returns few articles; agent should rewrite to add 'pain' or 'chronic' synonyms.

1. `rewrite_query(new_query=low dose naltrexone fibromyalgia clinical trial)` - Only 8 articles retrieved with 4 high-confidence grounded articles; need to improve core evidence coverage with a more specific query.
2. `search_s2(-)` - Retrieved 16 articles with 7 HCG, but only 2 contrary; need more breadth from Semantic Scholar to potentially uncover additional contrary evidence or fill gaps.
3. `stop(-)` - Retrieved 20 articles with 11 high-confidence grounded directional articles, supportive 10 vs contrary 2, no missing abstracts, and no specific gap to address; further actions unlikely to change co...

### fmt_ulcerative_colitis

**Query:** `fecal microbiota transplant ulcerative colitis`
**Notes:** Treatment with mixed RCT evidence. Agent should pull more sources from S2.

1. `search_s2(-)` - Retrieved 8 articles with 6 supportive and 0 contrary, but the diagnostic suggests source breadth before targeted opposition; S2 may add contrary or unclear articles.
2. `fetch_full_abstract(pmid=S2:e991e6fd59de70b2b5c0285171f0c1739f09abaf)` - Two articles lack abstracts causing unclear extractions; filling missing abstracts may resolve unclear articles and improve evidence quality.
3. `fetch_full_abstract(pmid=S2:105f0f9a2dab2adfcdec4cd6d64c343e2cbca54c)` - Previous fetch_full_abstract failed due to rate limit; try the other missing abstract to resolve unclear articles.
4. `stop(-)` - Sufficient evidence with 11 supportive and 0 contrary; missing abstracts cannot be fetched due to S2 rate limit, and further searches unlikely to change conclusion.

### iv_vitamin_c_sepsis

**Query:** `intravenous vitamin C sepsis`
**Notes:** Initially promising, large RCTs (VITAMINS, CITRIS-ALI, LOVIT) showed null/harm. Baseline query may miss the contrary RCTs.

1. `stop(-)` - Retrieved 8 articles with 6 high-confidence grounded directional articles, controversy split is balanced (2 supportive vs 4 contrary), and no specific gap or missing abstract to address.

### omega3_atrial_fibrillation

**Query:** `omega 3 cardiovascular benefit`
**Notes:** Mainstream narrative is CVD benefit; AF risk signal is well documented but easy to miss with a benefit-framed query.

1. `contrarian_search(contrarian_query=omega 3 cardiovascular no benefit OR no effect OR increased risk OR adverse events)` - Supportive evidence (7) greatly exceeds contrary (0) in a benefit/risk-framed query; actively check for missing opposing evidence.
2. `stop(-)` - Contrarian search added only 1 contrary article, and S2 is rate-limited; further actions unlikely to change conclusion.

### statin_muscle_pain

**Query:** `statins primary prevention cardiovascular`
**Notes:** Strong supportive evidence for CVD reduction; muscle pain / new-onset diabetes adverse signals are the contrary side.

1. `fetch_full_abstract(pmid=36581112)` - One article lacks an abstract, which may resolve unclear extractions and improve evidence quality.
2. `rewrite_query(new_query=statins primary prevention cardiovascular mortality)` - Current query retrieved only 8 articles with 1 missing abstract and 2 unclear; broadening to include mortality may yield more evidence and reduce unclear extractions.

### vitamin_d_mortality

**Query:** `vitamin D supplementation health`
**Notes:** Popular supplement; large RCTs (VITAL) showed null effect for mortality and most outcomes.

1. `contrarian_search(contrarian_query=vitamin D supplementation no benefit OR no effect OR adverse events OR increased risk OR not significant)` - Supportive evidence greatly exceeds contrary evidence in a benefit/risk-framed query; actively check for missing opposing evidence.
2. `stop(-)` - Retrieved 16 articles with 13 high-confidence grounded directional articles, supportive evidence greatly exceeds contrary, and no specific gap remains; further actions would not change the conclusion.

### mammography_age_40

**Query:** `mammography screening women age 40`
**Notes:** Long-running debate between USPSTF and ACS recommendations; both sides have peer-reviewed support.

1. `search_s2(-)` - The query is in a controversy-prone screening area; need broader source coverage from Semantic Scholar before targeted opposition.
2. `fetch_full_abstract(pmid=S2:22df45e2f2eea3d9e9d3853652d5d671478acec0)` - Missing abstract is blocking; filling it may convert an unclear article to supportive or contrary.
3. `rewrite_query(new_query=mammography screening women age 40 effectiveness mortality reduction)` - Retrieved count is adequate but 3 abstracts missing and S2 rate-limited; rewriting to focus on effectiveness may retrieve more directly relevant articles with abstracts.
4. `fetch_full_abstract(pmid=S2:2569f8f313f3a299e6d09e2e897e3b0a9401b798)` - Missing abstracts are blocking; try a different S2 ID since previous fetch was rate-limited.

### psa_screening_mortality

**Query:** `PSA screening prostate cancer mortality`
**Notes:** PLCO and ERSPC trials reached opposite conclusions; this is a textbook controversial topic.

1. `contrarian_search(contrarian_query=PSA screening prostate cancer mortality no benefit OR no effect OR increased risk OR adverse events OR not significant)` - Supportive evidence greatly exceeds contrary evidence in a benefit/risk-framed query; need to actively search for missing opposing evidence.
2. `search_s2(-)` - Contrarian search added few contrary articles; need broader source coverage from Semantic Scholar to find missing opposing evidence.
3. `fetch_full_abstract(pmid=S2:b4765d28b168d8fa1a0d9bb6f4b83c2ef403c9b7)` - 4 articles lack abstracts causing unclear extractions; fetching one concrete missing abstract may resolve unclear articles and improve evidence quality.
4. `stop(-)` - Sufficient evidence (12 HCG, 10 supportive vs 2 contrary) and further actions unlikely to change conclusion due to S2 rate limit and limited utility of remaining actions.

### hrt_menopause_cardiovascular

**Query:** `hormone replacement therapy menopause cardiovascular`
**Notes:** WHI showed harm in older women; timing hypothesis suggests benefit when started near menopause. Both sides published.

1. `search_s2(-)` - The query is controversy-prone and retrieved only 8 articles; adding breadth from Semantic Scholar may uncover more evidence before targeted opposition.
2. `contrarian_search(contrarian_query=hormone replacement therapy menopause cardiovascular no benefit increased risk adverse events)` - Supportive (6) is 3x contrary (2), HCG >= 5, and no recent contrarian search has been done; explicit contrarian terms may uncover opposing evidence.
3. `fetch_full_abstract(pmid=S2:b55d94149300c4b554b626260a24cf4895ef510d)` - Two articles lack abstracts, causing unclear extractions; fetching one may clarify its direction.
4. `fetch_full_abstract(pmid=S2:53e2535d456f1eb52b46f12103bb742d5c630bba)` - Previous fetch failed for one PMID; try the other missing abstract to resolve unclear extractions.

### streptokinase_mi

**Query:** `streptokinase myocardial infarction`
**Notes:** Older topic; some indexed entries lack abstracts. Agent should attempt fetch_full_abstract for missing ones.

1. `fetch_full_abstract(pmid=2868343)` - Missing abstract for a potentially supportive article; filling it may clarify its direction.
2. `fetch_full_abstract(pmid=481517)` - Previous fetch for 2868343 failed; try another missing abstract to resolve unclear articles.
3. `rewrite_query(new_query=streptokinase myocardial infarction mortality)` - Multiple fetch_full_abstract attempts failed; rewrite to focus on mortality outcomes to retrieve more relevant articles with abstracts.
4. `fetch_full_abstract(pmid=3139173)` - Two previous fetch attempts failed; try another missing abstract to resolve unclear articles.

### salk_polio_vaccine

**Query:** `Salk polio vaccine effectiveness`
**Notes:** Historic topic; older PubMed entries more likely to lack abstracts.

1. `stop(-)` - Decider call failed (DeepSeek API transient network error.); stopping for safety.

### cbd_anxiety

**Query:** `cannabidiol anxiety adults randomized trial`
**Notes:** Small positive trials dominate; methodological-quality critiques and null replications are the contrary side.

1. `rewrite_query(new_query=cannabidiol anxiety adults randomized controlled trial)` - Retrieved only 8 articles with 3 HCG; refine query to improve specificity and coverage.
2. `stop(-)` - Retrieved 10 articles with 5 high-confidence grounded directional articles; no specific missing-abstract or contrary-evidence gap diagnosed.

## Limitations

- 12-task hand-labeled benchmark is too small for statistical claims.
- Baseline and agent share the same extractor + grounding cache, so extraction quality is identical for shared articles.
- Agent value is measured with proxy metrics (controversy match, high-confidence grounded evidence, contrary evidence, and unclear rate), not direct clinical correctness.
- The agent loop adds LLM decider cost per query (~3-5 extra calls). The trade-off is information completeness vs token spend.
