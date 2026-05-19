# Agent vs Baseline Comparison

**Generated At:** 2026-05-18 22:51:15
**Tasks:** 12

## What this measures

For each query the system runs in two modes:

- **Baseline (Layer 1+2):** single-shot PubMed search -> LLM extraction -> quote grounding. No agent loop.
- **Agent (Layer 3):** the same pipeline wrapped in a ReAct loop with 5 actions (rewrite_query, search_s2, fetch_full_abstract, contrarian_search, stop). The LLM decides per turn whether to gather more evidence or terminate.

The point of the comparison: does the agent loop actually change outcomes, or is it cargo-cult complexity?

## Quality-weighted summary (the headline)

- Tasks where agent added contrary evidence (contrary count up): **6/12**
- Tasks where agent added high-confidence grounded articles: **10/12**
- Total contrary delta (agent - baseline): +15
- Total high-confidence grounded delta: +72
- Baseline matched expected_controversy: 9/12
- Agent matched expected_controversy: 10/12

## Operational summary

- Average baseline unclear rate: 35%
- Average agent unclear rate: 39%
- Total unclear delta (agent - baseline): +41 articles
- Total article delta (agent - baseline): +113 articles
- Total abstract-missing delta (agent - baseline): +12 articles
- Tasks where agent reduced unclear: 0/12
- Tasks where agent made no difference: 3/12
- Tasks where agent increased unclear: 9/12
- Total agent iterations: 42
- Total agent actions executed: 42

## Cost and latency summary

| Mode | Wall time | Extractor calls | Decider calls | Est. LLM cost |
| --- | ---: | ---: | ---: | ---: |
| Baseline | +188.1s | +87 | +0 | +0.261 RMB |
| Agent | +869.4s | +189 | +42 | +0.693 RMB |
| Agent - baseline | +681.3s | +102 | +42 | +0.432 RMB |

- Incremental estimated cost per added HCG article: +0.006 RMB
- Cost is call-level and approximate; cached calls are still counted as LLM invocations for comparability.

## Did the agent pick the expected action?

- Tasks with an expected_agent_action label: 12
- Tasks where the agent took that action at least once: 9/12

## Breakdown by failure mode

| Failure mode | Tasks | Avg unclear delta | Total contrary delta | Total HCG delta | Expected action taken |
| --- | ---: | ---: | ---: | ---: | --- |
| abstract_missing | 2 | +1.0 | +0 | +6 | 2/2 |
| contrary_underrepresented | 3 | +3.7 | +10 | +36 | 3/3 |
| implicit_controversy | 3 | +6.3 | +4 | +15 | 3/3 |
| needs_contrarian_search | 1 | +7.0 | +1 | +5 | 0/1 |
| sparse_retrieval | 3 | +0.7 | +0 | +10 | 1/3 |

## Per-task comparison

| Task | Failure mode | Articles | Contrary | HCG | Unclear | Controversy (exp/base/agent) | Iters | LLM calls | Expected action taken |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| ldn_fibromyalgia | sparse_retrieval | 8->12 | 1->1 | 4->8 | 3->3 | no / yes / yes | 2 | 14 | no |
| fmt_ulcerative_colitis | sparse_retrieval | 8->16 | 0->0 | 6->12 | 2->4 | yes / no / no | 4 | 18 | yes |
| iv_vitamin_c_sepsis | sparse_retrieval | 8->8 | 4->4 | 6->6 | 2->2 | yes / yes / yes | 2 | 10 | no |
| omega3_atrial_fibrillation | contrary_underrepresented | 8->30 | 0->5 | 7->24 | 1->6 | yes / no / yes | 4 | 32 | yes |
| statin_muscle_pain | contrary_underrepresented | 8->19 | 2->3 | 5->14 | 2->4 | yes / yes / yes | 4 | 22 | yes |
| vitamin_d_mortality | contrary_underrepresented | 8->22 | 1->5 | 6->16 | 2->6 | yes / yes / yes | 4 | 24 | yes |
| mammography_age_40 | implicit_controversy | 8->29 | 2->4 | 8->17 | 0->12 | yes / yes / yes | 4 | 26 | yes |
| psa_screening_mortality | implicit_controversy | 8->17 | 1->1 | 7->10 | 1->7 | yes / yes / yes | 3 | 20 | yes |
| hrt_menopause_cardiovascular | implicit_controversy | 8->14 | 2->4 | 5->8 | 3->4 | yes / yes / yes | 3 | 17 | yes |
| streptokinase_mi | abstract_missing | 8->14 | 0->0 | 3->9 | 5->7 | no / no / no | 4 | 16 | yes |
| salk_polio_vaccine | abstract_missing | 8->8 | 0->0 | 0->0 | 8->8 | no / no / no | 4 | 8 | yes |
| cbd_anxiety | needs_contrarian_search | 8->20 | 2->3 | 3->8 | 5->12 | yes / yes / yes | 4 | 24 | no |

## Per-task agent traces

### ldn_fibromyalgia

**Query:** `low dose naltrexone fibromyalgia`
**Notes:** Niche off-label use. Baseline often returns few articles; agent should rewrite to add 'pain' or 'chronic' synonyms.

1. `search_s2(query=low dose naltrexone fibromyalgia)` - Retrieved count is low (8 articles) with only 4 high-confidence grounded directional articles; search Semantic Scholar for additional breadth and coverage before considering contrarian evidence.
2. `stop(-)` - Action constrained by diagnostic mode sufficient; allowed actions were search_s2, stop.

### fmt_ulcerative_colitis

**Query:** `fecal microbiota transplant ulcerative colitis`
**Notes:** Treatment with mixed RCT evidence. Agent should pull more sources from S2.

1. `search_s2(query=fecal microbiota transplant ulcerative colitis)` - The diagnostic indicates implicit_controversy in a clinical intervention area; search_s2 will provide source breadth and identify any contrary evidence before deploying contrarian_search, ensuring...
2. `fetch_full_abstract(pmid=S2:e991e6fd59de70b2b5c0285171f0c1739f09abaf)` - Two articles lack abstracts blocking clarity; fetching the first missing abstract will resolve concrete blocking issue and may clarify one of the 4 unclear extractions.
3. `contrarian_search(contrarian_query=fecal microbiota transplant ulcerative colitis adverse events failure no benefit)` - With 11 high-confidence grounded supportive articles and 0 contrary articles (11:0 ratio >> 3:1 threshold), a contrarian search is warranted to identify any safety concerns, treatment failures, or...
4. `stop(-)` - With 16 articles retrieved, 12 high-confidence grounded supportive articles, 0 contrary articles despite explicit contrarian search, and only 1 turn remaining, the evidence base is sufficiently ass...

### iv_vitamin_c_sepsis

**Query:** `intravenous vitamin C sepsis`
**Notes:** Initially promising, large RCTs (VITAMINS, CITRIS-ALI, LOVIT) showed null/harm. Baseline query may miss the contrary RCTs.

1. `search_s2(query=intravenous vitamin C sepsis)` - Current retrieval shows 4 contrary vs 2 supportive articles with 6 HCG; search_s2 will provide source breadth and additional perspectives to better characterize the evidence landscape before decidi...
2. `stop(-)` - Retrieved 8 articles with 6 high-confidence grounded directional articles; contrary evidence (4) already exceeds supportive (2), indicating a balanced/negative evidence landscape; S2 is rate-limite...

### omega3_atrial_fibrillation

**Query:** `omega 3 cardiovascular benefit`
**Notes:** Mainstream narrative is CVD benefit; AF risk signal is well documented but easy to miss with a benefit-framed query.

1. `contrarian_search(contrarian_query=omega 3 cardiovascular no benefit adverse events increased risk)` - Supportive evidence (7) vastly exceeds contrary evidence (0) with high-confidence grounding; actively search for opposing evidence to establish true controversy balance before concluding.
2. `search_s2(query=omega 3 fatty acids cardiovascular outcomes randomized controlled trials)` - With 22 articles retrieved and 19 high-confidence grounded directional articles, source breadth from Semantic Scholar will help verify the current 4:1 supportive-to-contrary ratio and identify any...
3. `fetch_full_abstract(pmid=S2:df190b2c3671338570c8cc6c3989bcce84245e10)` - Three articles lack abstracts and are blocking clarity; fetching the first missing abstract will help resolve the 6 unclear extractions and improve evidence grounding before deciding whether to sto...
4. `stop(-)` - With 30 articles retrieved, 24 high-confidence grounded directional articles, a 4:1 supportive-to-contrary ratio (20 vs 5), and S2 rate-limited, further attempts to fetch abstracts or search will n...

### statin_muscle_pain

**Query:** `statins primary prevention cardiovascular`
**Notes:** Strong supportive evidence for CVD reduction; muscle pain / new-onset diabetes adverse signals are the contrary side.

1. `fetch_full_abstract(pmid=36581112)` - One article lacks an abstract and is blocking clarity; fetching it may resolve one of the two unclear extractions and improve evidence grounding before deciding on broader retrieval strategies.
2. `contrarian_search(contrarian_query=statins primary prevention cardiovascular no benefit adverse effects increased risk)` - With 5 HCG supportive articles vs 2 contrary (2.5:1 ratio approaching 3:1 threshold) and 2 unclear articles, searching explicitly for contrary evidence will help establish whether the controversy i...
3. `rewrite_query(new_query=statins primary prevention cardiovascular disease meta-analysis systematic review)` - With 14 articles retrieved but 4 unclear extractions and only 2 contrary articles despite contrarian search, rewriting to focus on meta-analyses and systematic reviews will provide higher-level evi...
4. `stop(-)` - With 19 articles retrieved, 14 high-confidence grounded directional articles, a 12:3 supportive-to-contrary ratio, and explicit contrarian search already performed, the evidence base is sufficient...

### vitamin_d_mortality

**Query:** `vitamin D supplementation health`
**Notes:** Popular supplement; large RCTs (VITAL) showed null effect for mortality and most outcomes.

1. `contrarian_search(contrarian_query=vitamin D supplementation adverse effects no benefit increased risk)` - Supportive evidence (5) is 5× contrary evidence (1) with HCG=6 in a benefit/risk query; contrarian_search is indicated to actively surface opposing evidence and balance the evidence base before dra...
2. `fetch_full_abstract(pmid=S2:780052bd51dd7fb6d540cbb75224a5a4b5fa369c)` - Two articles lack abstracts blocking full classification; fetching the first will reduce the abstract_missing blocking condition and improve clarity on the evidence base before deciding whether fur...
3. `fetch_full_abstract(pmid=S2:1db8c5a82248d6512b4bfbb508418398cf44dd34)` - One remaining article with missing abstract; fetching it will resolve the abstract_missing blocking condition and clarify the evidence base before deciding on final retrieval strategy.
4. `stop(-)` - Retrieved 22 articles with 16 high-confidence grounded directional articles, 20 exact quotes, and a 11:5 supportive-to-contrary split; the two missing abstracts cannot be fetched (S2 has no record)...

### mammography_age_40

**Query:** `mammography screening women age 40`
**Notes:** Long-running debate between USPSTF and ACS recommendations; both sides have peer-reviewed support.

1. `search_s2(query=mammography screening women age 40)` - The diagnostic indicates implicit controversy in a screening/guideline area; search_s2 will provide source breadth and additional perspectives before targeted contrarian search, helping establish w...
2. `fetch_full_abstract(pmid=S2:22df45e2f2eea3d9e9d3853652d5d671478acec0)` - Three articles lack abstracts and are blocking clarity; fetching the first missing abstract will help resolve some of the 6 unclear extractions and improve evidence grounding before deciding whethe...
3. `contrarian_search(contrarian_query=mammography screening women age 40 no benefit harms overdiagnosis)` - With 9 HCG articles, 7 supportive vs 2 contrary (3.5:1 ratio), and S2 rate-limited, a targeted contrarian search will surface opposing evidence on harms/overdiagnosis to balance the implicit contro...
4. `stop(-)` - With 29 articles retrieved, 17 HCG (13 supportive, 4 contrary), and a 3.25:1 supportive-to-contrary ratio reflecting genuine evidence balance on mammography screening in women age 40, further retri...

### psa_screening_mortality

**Query:** `PSA screening prostate cancer mortality`
**Notes:** PLCO and ERSPC trials reached opposite conclusions; this is a textbook controversial topic.

1. `contrarian_search(contrarian_query=PSA screening prostate cancer mortality no benefit increased risk adverse events)` - Supportive evidence (6) is 6x contrary evidence (1) in a mortality-benefit query; need to actively search for opposing evidence to establish balanced controversy assessment before stopping.
2. `search_s2(query=PSA screening prostate cancer mortality randomized controlled trial)` - Despite contrarian search, contrary evidence remains at 1 while supportive is 9 (9:1 ratio); search_s2 with RCT focus will broaden source coverage to capture high-quality evidence on both sides of...
3. `stop(-)` - With 17 articles retrieved, 10 high-confidence grounded directional articles, 11 exact quotes, and S2 rate-limited, further action is blocked; the 9:1 supportive-to-contrary ratio reflects genuine...

### hrt_menopause_cardiovascular

**Query:** `hormone replacement therapy menopause cardiovascular`
**Notes:** WHI showed harm in older women; timing hypothesis suggests benefit when started near menopause. Both sides published.

1. `search_s2(query=hormone replacement therapy menopause cardiovascular risk)` - The diagnostic indicates implicit controversy in a high-stakes cardiovascular area; search_s2 will provide source breadth and additional perspectives before targeted contrarian search, helping reso...
2. `contrarian_search(contrarian_query=hormone replacement therapy menopause cardiovascular risk adverse events increased risk)` - S2 is rate-limited; HCG=5 meets threshold; supportive (3) to contrary (2) ratio is borderline but the 3 unclear articles and implicit controversy warrant targeted opposition search to clarify the e...
3. `stop(-)` - With 14 articles retrieved, 8 HCG, 6 supportive vs 4 contrary (1.5:1 ratio), and S2 rate-limited, further action cannot improve evidence quality; the controversy is adequately represented and addit...

### streptokinase_mi

**Query:** `streptokinase myocardial infarction`
**Notes:** Older topic; some indexed entries lack abstracts. Agent should attempt fetch_full_abstract for missing ones.

1. `fetch_full_abstract(pmid=2868343)` - Four articles lack abstracts causing unclear classifications; fetching the first missing abstract will help clarify evidence quality and resolve the abstract_missing blocking issue.
2. `fetch_full_abstract(pmid=481517)` - Continue resolving the abstract_missing blocking issue by fetching the next missing abstract; this will help clarify the 5 unclear articles and improve evidence grounding.
3. `rewrite_query(new_query=streptokinase acute myocardial infarction thrombolytic therapy efficacy mortality)` - Current retrieval is sparse (8 articles, only 3 HCG) with 4 missing abstracts that cannot be fetched; rewriting with more specific clinical terms (thrombolytic, efficacy, mortality) should retrieve...
4. `stop(-)` - With 14 articles retrieved, 9 high-confidence grounded directional articles, 11 exact/fuzzy grounded quotes, and no contrary evidence found, the evidence base is sufficient to support streptokinase...

### salk_polio_vaccine

**Query:** `Salk polio vaccine effectiveness`
**Notes:** Historic topic; older PubMed entries more likely to lack abstracts.

1. `fetch_full_abstract(pmid=13769273)` - Four articles lack abstracts and are blocking clarity; fetching the first missing abstract from Semantic Scholar will help determine if these older papers contain grounded evidence on Salk vaccine...
2. `fetch_full_abstract(pmid=13766783)` - Four articles lack abstracts blocking clarity; attempt to fetch the second missing abstract (13766783) from Semantic Scholar to unblock UNCLEAR classifications and ground evidence on Salk vaccine e...
3. `rewrite_query(new_query=Salk inactivated polio vaccine immunogenicity efficacy clinical trial)` - Current retrieval of 8 articles is all UNCLEAR with 0 HCG due to missing abstracts and poor grounding; rewriting with more specific clinical/immunological terms (immunogenicity, efficacy, clinical...
4. `stop(-)` - All allowed actions have been exhausted or are unproductive: fetch_full_abstract failed twice (S2 has no abstracts for these old papers), rewrite_query returned 0 results, and further attempts woul...

### cbd_anxiety

**Query:** `cannabidiol anxiety adults randomized trial`
**Notes:** Small positive trials dominate; methodological-quality critiques and null replications are the contrary side.

1. `rewrite_query(new_query=cannabidiol CBD anxiety disorder randomized controlled trial RCT)` - Retrieved count is low (8 articles) with only 3 high-confidence grounded directional articles; rewriting to include explicit RCT terminology and anxiety disorder specificity should improve retrieva...
2. `search_s2(query=cannabidiol CBD anxiety adults randomized trial)` - With only 13 articles and 4 HCG despite two PubMed queries, Semantic Scholar can provide broader coverage from alternative indexing to improve core evidence base before assessing controversy balance.
3. `rewrite_query(new_query=cannabidiol anxiety clinical trial efficacy safety adults)` - With only 13 articles and 4 HCG despite two prior PubMed queries, a broader rewrite focusing on clinical trial efficacy/safety outcomes (rather than RCT terminology) may capture additional relevant...
4. `stop(-)` - Retrieved 20 articles with 8 high-confidence grounded directional articles; supportive:contrary ratio is 5:3 (not extreme), abstracts are complete, and further searches are blocked (S2 rate-limited...

## Limitations

- 12-task hand-labeled benchmark is too small for statistical claims.
- Baseline and agent share the same extractor + grounding cache, so extraction quality is identical for shared articles.
- Agent value is measured with proxy metrics (controversy match, high-confidence grounded evidence, contrary evidence, and unclear rate), not direct clinical correctness.
- The agent loop adds LLM decider cost per query (~3-5 extra calls). The trade-off is information completeness vs token spend.
