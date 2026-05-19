# Agent vs Baseline Comparison

**Generated At:** 2026-05-18 14:56:38
**Tasks:** 12

## What this measures

For each query the system runs in two modes:

- **Baseline (Layer 1+2):** single-shot PubMed search -> LLM extraction -> quote grounding. No agent loop.
- **Agent (Layer 3):** the same pipeline wrapped in a ReAct loop with 5 actions (rewrite_query, search_s2, fetch_full_abstract, contrarian_search, stop). The LLM decides per turn whether to gather more evidence or terminate.

The point of the comparison: does the agent loop actually change outcomes, or is it cargo-cult complexity?

## Quality-weighted summary (the headline)

- Tasks where agent added contrary evidence (contrary count up): **4/12**
- Tasks where agent added high-confidence grounded articles: **11/12**
- Total contrary delta (agent - baseline): +5
- Total high-confidence grounded delta: +42
- Baseline matched expected_controversy: 8/12
- Agent matched expected_controversy: 8/12

## Operational summary

- Average baseline unclear rate: 40%
- Average agent unclear rate: 43%
- Total unclear delta (agent - baseline): +31 articles
- Total article delta (agent - baseline): +73 articles
- Total abstract-missing delta (agent - baseline): +3 articles
- Tasks where agent reduced unclear: 0/12
- Tasks where agent made no difference: 3/12
- Tasks where agent increased unclear: 9/12
- Total agent iterations: 34
- Total agent actions executed: 34

## Did the agent pick the expected action?

- Tasks with an expected_agent_action label: 12
- Tasks where the agent took that action at least once: 8/12

## Breakdown by failure mode

| Failure mode | Tasks | Avg unclear delta | Total contrary delta | Total HCG delta | Expected action taken |
| --- | ---: | ---: | ---: | ---: | --- |
| abstract_missing | 2 | +1.5 | +0 | +2 | 2/2 |
| contrary_underrepresented | 3 | +0.7 | +1 | +14 | 2/3 |
| implicit_controversy | 3 | +5.7 | +2 | +12 | 2/3 |
| needs_contrarian_search | 1 | +0.0 | +1 | +2 | 0/1 |
| sparse_retrieval | 3 | +3.0 | +1 | +12 | 2/3 |

## Per-task comparison

| Task | Failure mode | Articles | Contrary | HCG | Unclear | Controversy (exp/base/agent) | Iters | Expected action taken |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| ldn_fibromyalgia | sparse_retrieval | 8->20 | 1->2 | 3->8 | 4->9 | no / yes / yes | 3 | yes |
| fmt_ulcerative_colitis | sparse_retrieval | 8->20 | 0->0 | 6->13 | 2->6 | yes / no / no | 4 | yes |
| iv_vitamin_c_sepsis | sparse_retrieval | 8->8 | 4->4 | 6->6 | 2->2 | yes / yes / yes | 1 | no |
| omega3_atrial_fibrillation | contrary_underrepresented | 8->10 | 0->0 | 6->8 | 2->3 | yes / no / no | 3 | yes |
| statin_muscle_pain | contrary_underrepresented | 8->13 | 2->2 | 5->10 | 2->2 | yes / yes / yes | 2 | no |
| vitamin_d_mortality | contrary_underrepresented | 8->16 | 1->2 | 6->13 | 2->3 | yes / yes / yes | 2 | yes |
| mammography_age_40 | implicit_controversy | 8->15 | 0->0 | 6->7 | 2->8 | yes / no / no | 4 | yes |
| psa_screening_mortality | implicit_controversy | 8->17 | 1->1 | 7->12 | 1->5 | yes / yes / yes | 2 | no |
| hrt_menopause_cardiovascular | implicit_controversy | 8->21 | 2->4 | 5->11 | 3->10 | yes / yes / yes | 3 | yes |
| streptokinase_mi | abstract_missing | 8->9 | 0->0 | 3->4 | 5->7 | no / no / no | 4 | yes |
| salk_polio_vaccine | abstract_missing | 8->10 | 0->0 | 0->1 | 8->9 | no / no / no | 4 | yes |
| cbd_anxiety | needs_contrarian_search | 8->10 | 2->3 | 3->5 | 5->5 | yes / yes / yes | 2 | no |

## Per-task agent traces

### ldn_fibromyalgia

**Query:** `low dose naltrexone fibromyalgia`
**Notes:** Niche off-label use. Baseline often returns few articles; agent should rewrite to add 'pain' or 'chronic' synonyms.

1. `rewrite_query(new_query=low dose naltrexone fibromyalgia clinical trial)` - Only 8 articles retrieved with 3 high-confidence grounded articles; need to improve core evidence coverage with a more specific query.
2. `search_s2(-)` - Retrieved 16 articles with 6 HCG, but only 2 contrary; need broader source coverage from Semantic Scholar to find more contrary evidence or additional supportive studies.
3. `stop(-)` - Retrieved 20 articles with 8 high-confidence grounded directional articles, supportive 9 vs contrary 2, no missing abstracts, and no specific gap to address; further actions unlikely to change conc...

### fmt_ulcerative_colitis

**Query:** `fecal microbiota transplant ulcerative colitis`
**Notes:** Treatment with mixed RCT evidence. Agent should pull more sources from S2.

1. `search_s2(-)` - Retrieved only 8 articles with no contrary evidence; broaden sources via Semantic Scholar to increase coverage and potentially uncover opposing evidence.
2. `contrarian_search(contrarian_query=fecal microbiota transplant ulcerative colitis no benefit adverse events)` - Supportive count (6) is much greater than contrary (0) and HCG >= 5, so explicitly search for opposing evidence.
3. `fetch_full_abstract(pmid=S2:155c7e9c1d4148b980d7366b2b9653c31f7f6a1e)` - One article lacks an abstract, which may be causing unclear extractions; fetching it could clarify its direction.
4. `stop(-)` - Sufficient evidence with 13 high-confidence grounded articles and no contrary evidence; further actions unlikely to change conclusion.

### iv_vitamin_c_sepsis

**Query:** `intravenous vitamin C sepsis`
**Notes:** Initially promising, large RCTs (VITAMINS, CITRIS-ALI, LOVIT) showed null/harm. Baseline query may miss the contrary RCTs.

1. `stop(-)` - Retrieved 8 articles with 6 high-confidence grounded directional articles; controversy split is balanced (2 supportive vs 4 contrary) and no specific gap remains.

### omega3_atrial_fibrillation

**Query:** `omega 3 cardiovascular benefit`
**Notes:** Mainstream narrative is CVD benefit; AF risk signal is well documented but easy to miss with a benefit-framed query.

1. `contrarian_search(contrarian_query=omega 3 cardiovascular no benefit OR no effect OR increased risk OR adverse events)` - Supportive evidence (6) greatly exceeds contrary (0) in a benefit/risk-framed query; need to actively search for opposing evidence.
2. `search_s2(-)` - Contrarian search added no contrary evidence and S2 was rate-limited; retry S2 for broader coverage.
3. `stop(-)` - Supportive evidence is strong (8 HCG) with no contrary evidence found despite contrarian search; S2 is rate-limited and further actions are unlikely to change the conclusion.

### statin_muscle_pain

**Query:** `statins primary prevention cardiovascular`
**Notes:** Strong supportive evidence for CVD reduction; muscle pain / new-onset diabetes adverse signals are the contrary side.

1. `fetch_full_abstract(pmid=36581112)` - One article lacks an abstract, which may be causing unclear extractions; fetching it could clarify its stance.
2. `rewrite_query(new_query=statins primary prevention cardiovascular disease randomized controlled trial)` - Current query retrieved only 8 articles with 1 missing abstract and 2 unclear; broadening with RCT filter may yield more high-quality evidence.

### vitamin_d_mortality

**Query:** `vitamin D supplementation health`
**Notes:** Popular supplement; large RCTs (VITAL) showed null effect for mortality and most outcomes.

1. `contrarian_search(contrarian_query=vitamin D supplementation no benefit OR no effect OR adverse events OR increased risk OR not significant)` - Supportive evidence greatly exceeds contrary evidence in a benefit/risk-framed query; actively search for missing opposing evidence.
2. `stop(-)` - Retrieved 16 articles with 13 high-confidence grounded directional articles; supportive (11) vs contrary (2) ratio is 5.5:1, but contrarian search already added 8 articles and only increased contra...

### mammography_age_40

**Query:** `mammography screening women age 40`
**Notes:** Long-running debate between USPSTF and ACS recommendations; both sides have peer-reviewed support.

1. `search_s2(-)` - The query is in a controversy-prone screening area; need source breadth from Semantic Scholar before targeted opposition.
2. `fetch_full_abstract(pmid=S2:22df45e2f2eea3d9e9d3853652d5d671478acec0)` - Missing abstract blocking clarification; fetch one to potentially convert unclear to supportive or contrary.
3. `fetch_full_abstract(pmid=S2:2569f8f313f3a299e6d09e2e897e3b0a9401b798)` - Previous fetch failed for one PMID; try another missing abstract to resolve unclear articles.
4. `fetch_full_abstract(pmid=S2:28e59f8ed9652edcd4f229ff5fd0fa706930b9d6)` - Previous two fetches failed; try the last missing abstract to resolve unclear articles.

### psa_screening_mortality

**Query:** `PSA screening prostate cancer mortality`
**Notes:** PLCO and ERSPC trials reached opposite conclusions; this is a textbook controversial topic.

1. `contrarian_search(contrarian_query=PSA screening prostate cancer mortality no benefit increased risk adverse events)` - Supportive evidence greatly exceeds contrary evidence in a benefit/risk-framed query; need to actively search for opposing evidence.
2. `stop(-)` - Sufficient evidence with 12 high-confidence grounded articles and balanced controversy; further actions unlikely to change conclusion.

### hrt_menopause_cardiovascular

**Query:** `hormone replacement therapy menopause cardiovascular`
**Notes:** WHI showed harm in older women; timing hypothesis suggests benefit when started near menopause. Both sides published.

1. `search_s2(-)` - The query is controversy-prone and retrieved only 8 articles; adding breadth from Semantic Scholar may uncover more evidence before targeted opposition.
2. `contrarian_search(contrarian_query=hormone replacement therapy menopause cardiovascular no benefit increased risk adverse events)` - Supportive (5) is more than 2.5x contrary (2), HCG >= 5, and no prior contrarian search; need to explicitly seek opposing evidence.
3. `stop(-)` - Retrieved 21 articles with 11 HCG, supportive (7) vs contrary (4) ratio is 1.75:1, not requiring further contrarian search; recent actions added evidence without changing controversy balance; allow...

### streptokinase_mi

**Query:** `streptokinase myocardial infarction`
**Notes:** Older topic; some indexed entries lack abstracts. Agent should attempt fetch_full_abstract for missing ones.

1. `fetch_full_abstract(pmid=2868343)` - 4 articles lack abstracts, causing unclear extractions; fetching one abstract may clarify evidence.
2. `rewrite_query(new_query=streptokinase myocardial infarction mortality)` - Abstracts missing and unclear extractions; adding 'mortality' may retrieve more focused articles with available abstracts.
3. `fetch_full_abstract(pmid=3139173)` - Abstract missing for this article; fetching may clarify evidence and reduce unclear extractions.
4. `fetch_full_abstract(pmid=7711568)` - Abstract missing for this article; fetching may clarify evidence and reduce unclear extractions.

### salk_polio_vaccine

**Query:** `Salk polio vaccine effectiveness`
**Notes:** Historic topic; older PubMed entries more likely to lack abstracts.

1. `fetch_full_abstract(pmid=13769273)` - First of four missing abstracts; filling it may clarify unclear articles.
2. `fetch_full_abstract(pmid=13766783)` - Previous fetch for 13769273 failed; try next missing abstract to resolve unclear articles.
3. `rewrite_query(new_query=Salk polio vaccine efficacy effectiveness trial)` - All fetch_full_abstract attempts failed and 4 abstracts are missing; rewriting query to retrieve more recent or accessible articles with abstracts.
4. `fetch_full_abstract(pmid=13914212)` - Previous fetch attempts failed; try next missing abstract to resolve unclear articles.

### cbd_anxiety

**Query:** `cannabidiol anxiety adults randomized trial`
**Notes:** Small positive trials dominate; methodological-quality critiques and null replications are the contrary side.

1. `rewrite_query(new_query=cannabidiol anxiety adults randomized controlled trial)` - Retrieved only 8 articles with 3 HCG; refine query to include 'controlled' for more precise RCT results.
2. `stop(-)` - Retrieved 10 articles with 5 high-confidence grounded directional articles, controversy balance is reasonable, and no specific gap remains.

## Limitations

- 12-task hand-labeled benchmark is too small for statistical claims.
- Baseline and agent share the same extractor + grounding cache, so extraction quality is identical for shared articles.
- Agent value is measured with proxy metrics (controversy match, high-confidence grounded evidence, contrary evidence, and unclear rate), not direct clinical correctness.
- The agent loop adds LLM decider cost per query (~3-5 extra calls). The trade-off is information completeness vs token spend.
