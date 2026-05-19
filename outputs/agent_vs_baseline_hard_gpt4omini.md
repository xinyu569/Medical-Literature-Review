# Agent vs Baseline Comparison

**Generated At:** 2026-05-18 22:56:15
**Tasks:** 12

## What this measures

For each query the system runs in two modes:

- **Baseline (Layer 1+2):** single-shot PubMed search -> LLM extraction -> quote grounding. No agent loop.
- **Agent (Layer 3):** the same pipeline wrapped in a ReAct loop with 5 actions (rewrite_query, search_s2, fetch_full_abstract, contrarian_search, stop). The LLM decides per turn whether to gather more evidence or terminate.

The point of the comparison: does the agent loop actually change outcomes, or is it cargo-cult complexity?

## Quality-weighted summary (the headline)

- Tasks where agent added contrary evidence (contrary count up): **4/12**
- Tasks where agent added high-confidence grounded articles: **9/12**
- Total contrary delta (agent - baseline): +6
- Total high-confidence grounded delta: +42
- Baseline matched expected_controversy: 9/12
- Agent matched expected_controversy: 10/12

## Operational summary

- Average baseline unclear rate: 35%
- Average agent unclear rate: 37%
- Total unclear delta (agent - baseline): +18 articles
- Total article delta (agent - baseline): +59 articles
- Total abstract-missing delta (agent - baseline): +9 articles
- Tasks where agent reduced unclear: 0/12
- Tasks where agent made no difference: 6/12
- Tasks where agent increased unclear: 6/12
- Total agent iterations: 39
- Total agent actions executed: 39

## Cost and latency summary

| Mode | Wall time | Extractor calls | Decider calls | Est. LLM cost |
| --- | ---: | ---: | ---: | ---: |
| Baseline | +44.3s | +87 | +0 | +0.261 RMB |
| Agent | +255.5s | +138 | +41 | +0.537 RMB |
| Agent - baseline | +211.2s | +51 | +41 | +0.276 RMB |

- Incremental estimated cost per added HCG article: +0.007 RMB
- Cost is call-level and approximate; cached calls are still counted as LLM invocations for comparability.

## Did the agent pick the expected action?

- Tasks with an expected_agent_action label: 12
- Tasks where the agent took that action at least once: 8/12

## Breakdown by failure mode

| Failure mode | Tasks | Avg unclear delta | Total contrary delta | Total HCG delta | Expected action taken |
| --- | ---: | ---: | ---: | ---: | --- |
| abstract_missing | 2 | +0.0 | +0 | +0 | 2/2 |
| contrary_underrepresented | 3 | +1.0 | +4 | +20 | 2/3 |
| implicit_controversy | 3 | +4.3 | +1 | +11 | 3/3 |
| needs_contrarian_search | 1 | +0.0 | +1 | +2 | 0/1 |
| sparse_retrieval | 3 | +0.7 | +0 | +9 | 1/3 |

## Per-task comparison

| Task | Failure mode | Articles | Contrary | HCG | Unclear | Controversy (exp/base/agent) | Iters | LLM calls | Expected action taken |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| ldn_fibromyalgia | sparse_retrieval | 8->12 | 1->1 | 4->8 | 3->3 | no / yes / yes | 2 | 14 | no |
| fmt_ulcerative_colitis | sparse_retrieval | 8->15 | 0->0 | 6->11 | 2->4 | yes / no / no | 3 | 17 | yes |
| iv_vitamin_c_sepsis | sparse_retrieval | 8->8 | 4->4 | 6->6 | 2->2 | yes / yes / yes | 2 | 10 | no |
| omega3_atrial_fibrillation | contrary_underrepresented | 8->17 | 0->3 | 7->15 | 1->3 | yes / no / yes | 4 | 21 | yes |
| statin_muscle_pain | contrary_underrepresented | 8->15 | 2->2 | 5->11 | 2->3 | yes / yes / yes | 2 | 17 | no |
| vitamin_d_mortality | contrary_underrepresented | 8->14 | 1->2 | 6->12 | 2->2 | yes / yes / yes | 3 | 17 | yes |
| mammography_age_40 | implicit_controversy | 8->15 | 2->2 | 8->9 | 0->6 | yes / yes / yes | 4 | 16 | yes |
| psa_screening_mortality | implicit_controversy | 8->17 | 1->2 | 7->12 | 1->5 | yes / yes / yes | 4 | 18 | yes |
| hrt_menopause_cardiovascular | implicit_controversy | 8->16 | 2->2 | 5->10 | 3->6 | yes / yes / yes | 4 | 20 | yes |
| streptokinase_mi | abstract_missing | 8->8 | 0->0 | 3->3 | 5->5 | no / no / no | 4 | 8 | yes |
| salk_polio_vaccine | abstract_missing | 8->8 | 0->0 | 0->0 | 8->8 | no / no / no | 4 | 8 | yes |
| cbd_anxiety | needs_contrarian_search | 8->10 | 2->3 | 3->5 | 5->5 | yes / yes / yes | 3 | 13 | no |

## Per-task agent traces

### ldn_fibromyalgia

**Query:** `low dose naltrexone fibromyalgia`
**Notes:** Niche off-label use. Baseline often returns few articles; agent should rewrite to add 'pain' or 'chronic' synonyms.

1. `search_s2(query=low dose naltrexone fibromyalgia)` - To pull additional sources and improve core evidence coverage.
2. `stop(-)` - The evidence is sufficient with 8 high-confidence grounded directional articles and no significant gaps identified.

### fmt_ulcerative_colitis

**Query:** `fecal microbiota transplant ulcerative colitis`
**Notes:** Treatment with mixed RCT evidence. Agent should pull more sources from S2.

1. `search_s2(query=fecal microbiota transplant ulcerative colitis)` - To gather more sources and breadth from a different index due to the current controversy split.
2. `fetch_full_abstract(pmid=S2:e991e6fd59de70b2b5c0285171f0c1739f09abaf)` - To obtain the missing abstract for a relevant article that may provide additional evidence.
3. `fetch_full_abstract(pmid=S2:105f0f9a2dab2adfcdec4cd6d64c343e2cbca54c)` - To obtain the missing abstract for a relevant article that may provide additional evidence.

### iv_vitamin_c_sepsis

**Query:** `intravenous vitamin C sepsis`
**Notes:** Initially promising, large RCTs (VITAMINS, CITRIS-ALI, LOVIT) showed null/harm. Baseline query may miss the contrary RCTs.

1. `search_s2(query=intravenous vitamin C sepsis)` - To pull additional papers for broader evidence coverage given the current controversy split.
2. `stop(-)` - The evidence is sufficient with 6 high-confidence grounded articles and a balanced controversy split.

### omega3_atrial_fibrillation

**Query:** `omega 3 cardiovascular benefit`
**Notes:** Mainstream narrative is CVD benefit; AF risk signal is well documented but easy to miss with a benefit-framed query.

1. `contrarian_search(contrarian_query=omega 3 cardiovascular no benefit)` - Supportive evidence greatly exceeds contrary evidence, necessitating a search for opposing viewpoints.
2. `fetch_full_abstract(pmid=S2:8973641023edd1275d0c04e8290c613a7022cc0b)` - There is one article missing an abstract, which may provide valuable information to clarify the evidence.
3. `rewrite_query(new_query=omega 3 fatty acids cardiovascular health benefits)` - The current query may be too narrow; rewriting it could yield more relevant articles.
4. `stop(-)` - The evidence is sufficient with 15 high-confidence grounded articles, and further actions are unlikely to change the conclusion.

### statin_muscle_pain

**Query:** `statins primary prevention cardiovascular`
**Notes:** Strong supportive evidence for CVD reduction; muscle pain / new-onset diabetes adverse signals are the contrary side.

1. `fetch_full_abstract(pmid=36581112)` - To obtain the missing abstract for a relevant article that may clarify the evidence.
2. `rewrite_query(new_query=statins cardiovascular disease primary prevention efficacy safety outcomes)` - The current retrieval is limited and may benefit from a more focused query to capture additional relevant articles.

### vitamin_d_mortality

**Query:** `vitamin D supplementation health`
**Notes:** Popular supplement; large RCTs (VITAL) showed null effect for mortality and most outcomes.

1. `contrarian_search(contrarian_query=vitamin D supplementation no effect health)` - To actively check for missing opposing evidence due to the significant imbalance in supportive versus contrary articles.
2. `search_s2(query=vitamin D supplementation health)` - To pull additional sources from Semantic Scholar for broader evidence on vitamin D supplementation.
3. `stop(-)` - The evidence is sufficient with 12 high-confidence grounded articles and a reasonable controversy balance.

### mammography_age_40

**Query:** `mammography screening women age 40`
**Notes:** Long-running debate between USPSTF and ACS recommendations; both sides have peer-reviewed support.

1. `search_s2(query=mammography screening women age 40)` - To gather more sources and breadth from a different index due to the existing controversy.
2. `fetch_full_abstract(pmid=22df45e2f2eea3d9e9d3853652d5d671478acec0)` - To obtain the missing abstract for one of the articles to clarify its relevance and contribution to the evidence.
3. `fetch_full_abstract(pmid=2569f8f313f3a299e6d09e2e897e3b0a9401b798)` - To obtain the missing abstract for another article to clarify its relevance and contribution to the evidence.
4. `fetch_full_abstract(pmid=28e59f8ed9652edcd4f229ff5fd0fa706930b9d6)` - To obtain the missing abstract for the last article to clarify its relevance and contribution to the evidence.

### psa_screening_mortality

**Query:** `PSA screening prostate cancer mortality`
**Notes:** PLCO and ERSPC trials reached opposite conclusions; this is a textbook controversial topic.

1. `contrarian_search(contrarian_query=PSA screening prostate cancer mortality no effect)` - Supportive evidence greatly exceeds contrary evidence, necessitating a search for opposing viewpoints.
2. `search_s2(query=PSA screening prostate cancer mortality)` - To gather additional sources and breadth from a different index due to the current low count of contrary evidence.
3. `fetch_full_abstract(pmid=S2:b4765d28b168d8fa1a0d9bb6f4b83c2ef403c9b7)` - To fill in the missing abstract for a relevant article that may provide additional insights into the topic.
4. `fetch_full_abstract(pmid=S2:345e0b0f77c2fa7a38d3bc1ff563f9188f38c807)` - To fill in the missing abstract for a relevant article that may provide additional insights into the topic.

### hrt_menopause_cardiovascular

**Query:** `hormone replacement therapy menopause cardiovascular`
**Notes:** WHI showed harm in older women; timing hypothesis suggests benefit when started near menopause. Both sides published.

1. `search_s2(query=hormone replacement therapy menopause cardiovascular)` - To gather more sources and breadth from a different index before addressing the controversy.
2. `search_s2(query=hormone replacement therapy menopause cardiovascular disease risk)` - To further expand the evidence base and address the controversy by focusing on cardiovascular disease risk specifically.
3. `contrarian_search(contrarian_query=hormone replacement therapy menopause cardiovascular no effect)` - The supportive evidence is significantly greater than the contrary evidence, and a contrarian search is warranted to explore opposing viewpoints.
4. `stop(-)` - The evidence is sufficient with a good balance of supportive and contrary articles, and further actions would not change the conclusion.

### streptokinase_mi

**Query:** `streptokinase myocardial infarction`
**Notes:** Older topic; some indexed entries lack abstracts. Agent should attempt fetch_full_abstract for missing ones.

1. `fetch_full_abstract(pmid=2868343)` - To obtain the missing abstract for one of the articles to improve the clarity and quality of the evidence.
2. `fetch_full_abstract(pmid=481517)` - To obtain the missing abstract for another article to improve the clarity and quality of the evidence.
3. `fetch_full_abstract(pmid=8005961)` - To obtain the missing abstract for another article to improve the clarity and quality of the evidence.
4. `fetch_full_abstract(pmid=3139173)` - To obtain the missing abstract for one of the articles to improve the clarity and quality of the evidence.

### salk_polio_vaccine

**Query:** `Salk polio vaccine effectiveness`
**Notes:** Historic topic; older PubMed entries more likely to lack abstracts.

1. `fetch_full_abstract(pmid=13769273)` - To obtain the missing abstract for one of the articles to clarify its content and improve the evidence quality.
2. `fetch_full_abstract(pmid=13766783)` - To obtain the missing abstract for another article to clarify its content and improve the evidence quality.
3. `fetch_full_abstract(pmid=13914212)` - To obtain the missing abstract for another article to clarify its content and improve the evidence quality.
4. `fetch_full_abstract(pmid=14392076)` - To obtain the missing abstract for the last article to clarify its content and improve the evidence quality.

### cbd_anxiety

**Query:** `cannabidiol anxiety adults randomized trial`
**Notes:** Small positive trials dominate; methodological-quality critiques and null replications are the contrary side.

1. `rewrite_query(new_query=cannabidiol anxiety randomized controlled trial adults)` - The original query may be too broad; refining it could improve the retrieval of relevant articles.
2. `search_s2(query=cannabidiol anxiety adults randomized trial)` - To pull additional papers from Semantic Scholar for broader evidence on the topic.
3. `stop(-)` - The evidence is sufficient with 5 high-confidence grounded directional articles and a balanced controversy split.

## Limitations

- 12-task hand-labeled benchmark is too small for statistical claims.
- Baseline and agent share the same extractor + grounding cache, so extraction quality is identical for shared articles.
- Agent value is measured with proxy metrics (controversy match, high-confidence grounded evidence, contrary evidence, and unclear rate), not direct clinical correctness.
- The agent loop adds LLM decider cost per query (~3-5 extra calls). The trade-off is information completeness vs token spend.
