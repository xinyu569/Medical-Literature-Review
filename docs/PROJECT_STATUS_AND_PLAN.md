# 医疗文献综述 Agent：项目现状与下一步计划

更新日期：2026-05-19

## 0. 最新进展

V5 priority-aware diagnostic 已完成并跑完 hard benchmark；并新增了跨 3 个 LLM 的 model comparison。

最新状态：

- Layer 3 V3 → V4 → V5 三轮迭代已完成，每一轮都基于上一轮实测数据修 decider；
- LLM client 抽象成 OpenAI-compatible，加 `aihubmix` provider preset，加 `--provider`/`--llm-model`/`--api-key` flags；
- `DeepSeekClient` 增加 `TimeoutError` / `ConnectionError` retry，timeout 60s → 120s，max_retries 2 → 3；
- 已在 DeepSeek / Claude Haiku / GPT-4o-mini 三个 model 上完整跑 12 任务 hard benchmark，全部通过 AIHubMix；
- 已写 `outputs/MODEL_COMPARISON.md` 总结跨 model 对比；
- 已更新 `docs/READING_ORDER.md` 和 `docs/interview_pitch.md` 引用 model comparison；
- 83 个测试全部通过。

Model comparison 关键发现：

| 指标 | DeepSeek | Claude Haiku | GPT-4o-mini |
| --- | ---: | ---: | ---: |
| Tasks adding contrary evidence | 6/12 | 6/12 | 4/12 |
| Total HCG delta | +49 | +72 | +42 |
| Expected action taken | 8/12 | 9/12 | 8/12 |
| Agent matched expected controversy | **10/12** | **10/12** | **10/12** |
| Incremental cost (RMB) | 0.306 | 0.432 | 0.276 |
| Incremental wall time (s) | 360 | 681 | 211 |
| Article bloat (delta) | +77 | +113 | +59 |

最重要的一行是 expected controversy match——**三家都 10/12**。这是这个项目的核心论据：系统的可控性主要来自 architecture（grounding + diagnostic + 受约束 action set），不是某个 model 的偶然。Haiku 最激进但最贵最 bloat，GPT-4o-mini 最便宜最快但 contrary discovery 偏弱，DeepSeek 居中且可靠。

V5 vs V4 简记（保留作为 architecture 演进对比）：V5 priority-aware 把 contrary discovery 从 V4 的 +3 拉到 +5，HCG 从 +32 拉到 +42，代价是 article bloat 从 +53 涨到 +73。`mammography_age_40` 仍是 unresolved edge case，作为 future work 留下。

## 1. 一句话定位

这是一个面向医学文献综述的多层 Agent 系统。它不是简单的“检索 + 生成”RAG demo，而是围绕医学综述里最容易被质疑的几个点做工程化增强：

- 文献检索是否可追踪；
- 引用是否能被核验；
- LLM 输出是否能回到原文 grounding；
- 支持性证据和反对性证据是否都能显式呈现；
- Agent loop 是否真的改善信息收集，而不是只增加复杂度。

## 2. 当前系统结构

当前流水线已经从固定流程升级为三层结构：

```text
User query
  -> PubMed retrieval + fallback
  -> Semantic Scholar enrichment / cross-source verification
  -> deduplication / citation verification
  -> Layer 1: LLM extraction
       PICO / direction / confidence / supporting quote
  -> Layer 2: quote grounding
       exact / fuzzy / hallucinated / not_applicable
  -> controversy summary
       supportive / contrary / unclear
  -> Layer 3: ReAct agent loop
       observation -> LLM decider -> action -> outcome -> next observation
  -> structured markdown report
  -> benchmark / gold eval / A-B evaluation
```

Layer 3 当前支持 5 个 action：

- `rewrite_query`
- `search_s2`
- `fetch_full_abstract`
- `contrarian_search`
- `stop`

Agent 每轮会看到当前 observation，包括：

- retrieved article count；
- missing abstract count；
- controversy split；
- quote grounding 状态；
- citation verification 状态；
- HCG 数量；
- 最近 action 的 outcome 和 utility。

HCG 指 high-confidence grounded directional articles，即高置信、已 grounding、方向明确的文献。

## 3. 已完成内容

### 3.1 Layer 0：检索、融合、引用核验

已完成：

- PubMed 检索；
- query fallback；
- Semantic Scholar 补充检索；
- DOI / PMID / title similarity 去重；
- citation verification；
- cross-source verification。

引用核验分层：

- `verified`：标题 / 年份 / DOI 与外部来源一致；
- `likely_verified`：DOI 一致，标题存在轻微差异；
- `unverified`：DOI 或标题年份不一致，或外部来源找不到；
- `not_checked`：因为限流或信息不足暂未核验。

标题匹配没有使用精确字符串比较，而是使用轻量相似度逻辑，避免大小写、标点、连字符、缩写等医学标题常见差异造成误判。

### 3.2 Layer 1：LLM 医学信息抽取

已完成 DeepSeek LLM extractor，输出：

- PICO；
- conclusion direction；
- confidence；
- supporting quote。

相比 rule baseline，LLM extractor 的优点是：

- 能理解医学语义；
- 不会因为简单关键词误判方向；
- 能给出 supporting quote，方便后续 grounding。

真实 demo 结果：

- omega-3 LLM grounded report 中，LLM 输出的 6 条 supporting quote 全部能在原 abstract 里 exact match；
- hallucination rate = 0%；
- 但 LLM 更谨慎，recall 有时低于 rule baseline，尤其在 abstract 缺失或反对证据不足时容易判 `UNCLEAR`。

### 3.3 Layer 2：Grounding 与争议点呈现

已完成：

- LLM quote 回查原始 abstract；
- grounding status 标注；
- hallucinated quote 降权；
- supportive / contrary / unclear 争议点汇总；
- evidence level 分层；
- markdown report 渲染。

Layer 2 解决的问题：

- LLM 不是直接“编综述”；
- 每个 supporting quote 都必须回到 source abstract；
- 报告里显式展示 quote 是否 exact / fuzzy / hallucinated；
- 争议点不静默丢弃，反对证据和 unclear 证据都会展示。

### 3.4 Layer 3：ReAct Agent Loop

已完成：

- `med_review_agent/agent.py`；
- 纯 LLM decider；
- 5-action set；
- action history；
- action outcome；
- duplicate action guard；
- action utility feedback；
- S2 rate-limit / transient error 处理；
- PubMed transient error 处理。

真实开发过程中暴露并修复了几个 failure mode：

- S2 限流或断连导致 loop 崩溃；
- LLM 重复选择同一个 PMID；
- decider 过于积极，倾向于不断扩检索；
- `contrarian_search` 被过度使用。

最新 A+C 改动：

- A：收紧 decider prompt，减少无意义扩检索；
- C：把每轮 action utility 放回 observation，让 LLM 看到上一步是否真的有用。

## 4. 当前评测结果

### 4.1 Layer 1+2 Demo

核心报告：

- `outputs/demo_omega3_llm_grounded.md`
- `outputs/LAYER1_2_FINDINGS.md`

关键结论：

- hallucination rate = 0%；
- 6/6 supporting quotes exact match；
- LLM 比 rule baseline 更少误判关键词；
- 但 LLM recall 更低，尤其面对缺失 abstract 和弱反对证据时更保守。

### 4.2 普通 Gold A/B

核心报告：

- `outputs/agent_vs_baseline.md`
- `outputs/AB_FINDINGS.md`

结论：

- 在普通 5-task gold benchmark 上，Agent 没有明显改善；
- 平均 unclear rate 没降；
- 部分任务因为 Agent 加了更多文章，unclear 绝对数反而上升；
- 诊断原因是这些任务本身 PubMed abstract 比较完整，baseline 已经够用，Agent 的 action 没有发挥空间。

这部分是一个负结果，但很有价值：说明项目没有只做“看起来像 Agent”的包装，而是真的做了 A/B 检验。

### 4.3 Hard Benchmark

核心报告：

- `outputs/agent_vs_baseline_hard.md`
- `outputs/HARD_AB_FINDINGS.md`
- `outputs/agent_vs_baseline_hard_v3.md`
- `outputs/HARD_AB_FINDINGS_V3.md`

Hard benchmark 包含 12 个任务，专门覆盖：

- sparse retrieval；
- abstract missing；
- contrary underrepresented；
- implicit controversy；
- needs contrarian search。

A+C 前后对比：

| 指标 | A+C 前 | A+C 后 | 解释 |
| --- | ---: | ---: | --- |
| Agent matched expected controversy | 7/12 | 9/12 | 改善 |
| Total article delta | +93 | +69 | 扩检索更克制 |
| Total HCG delta | +62 | +41 | 仍然增加大量高质量 grounded 证据 |
| Tasks adding contrary evidence | 6/12 | 4/12 | contrarian_search 更保守 |
| Total contrary delta | +10 | +6 | 反对证据扩展减少 |
| Expected action taken | 6/12 | 6/12 | action 选择仍需改进 |
| Total agent iterations | 35 | 31 | 成本略降 |

当前最准确的结论：

Agent 不是在所有 query 上都提升准确率，但在 hard benchmark 上，它能增加高置信 grounded evidence，并且经过 A+C 后更少做无意义扩检索。它真正的价值是“在检索失败、证据不平衡、abstract 缺失时主动补救”，而不是替代 baseline。

## 5. 当前完成度判断

如果按简历项目标准看，当前完成度大约是：

| 模块 | 完成度 | 状态 |
| --- | ---: | --- |
| PubMed 检索 + fallback | 90% | 可用 |
| Semantic Scholar 融合 | 80% | 可用，但受限流影响 |
| Citation verification | 85% | 可用 |
| LLM extraction | 85% | 可用 |
| Quote grounding | 90% | 可用 |
| Controversy summary | 80% | 可用 |
| Layer 3 Agent loop | 75% | 已成型，但 decider 仍需改进 |
| Benchmark / gold eval | 80% | 已有普通 + hard benchmark |
| README / 项目叙事 | 60% | 需要重新整理，现有 README 有编码乱码 |
| Demo 可展示性 | 75% | omega-3 demo 强，hard benchmark 叙事也可用 |

总体判断：

项目已经不是“太 demo”的状态。它有完整流水线、真实 API、真实医学 query、grounding、A/B、负结果分析、hard benchmark 和 agent ablation。现在的问题不是工作量不够，而是需要把叙事收敛成一条清楚的线。

## 6. 当前主要问题

### 问题 1：Decider 仍然不够稳定

Hard benchmark 中 expected action taken 仍然是 6/12。

主要失败模式：

- sparse retrieval 任务没有稳定选择 `rewrite_query` 或 `search_s2`；
- implicit controversy 任务经常被误判成需要 `contrarian_search`；
- LLM 容易把“supportive >> contrary”直接映射为 contrarian_search，而不先判断是不是检索覆盖不足。

### 问题 2：Unclear rate 不是最适合的主指标

Agent 加文章后，unclear 绝对数经常上升。

这不一定代表系统变差，因为医学检索中新增文章可能本来就更模糊。但如果只看 unclear reduction，会低估 Agent 的价值。

更合理的主指标应该是：

- expected controversy match；
- HCG delta；
- contrary evidence delta；
- citation / grounding quality；
- article bloat；
- cost per useful evidence。

### 问题 3：README 和展示材料需要整理

现有 README 存在编码乱码，不适合作为最终展示入口。

需要重新生成：

- 干净 README；
- 一页式项目介绍；
- demo command；
- benchmark result summary；
- 面试讲法。

### 问题 4：API key 与运行体验还需要产品化

现在已经有本地弹窗输入 key 的脚本，避免在聊天或命令行里暴露 key。

但最终 README 里应该明确：

- 不要提交 API key；
- 推荐使用环境变量或本地弹窗脚本；
- `.cache/` 和输出中的临时文件不提交。

## 7. 下一步可选方案

### 方案 A：继续调 prompt

内容：

- 继续收紧 LLM decider prompt；
- 增加更多反例；
- 明确 sparse retrieval / implicit controversy / contrarian_search 的边界。

优点：

- 工作量小；
- 可能快速提升 expected action taken；
- 不改系统结构。

缺点：

- 容易变成 prompt patch；
- 泛化性有限；
- 面试时不如结构性改进有说服力。

适合场景：

- 只想再花 30-60 分钟微调结果。

### 方案 B：两阶段 Decider

内容：

先做一个 deterministic diagnostic layer，判断当前 failure mode：

- `sparse_retrieval`
- `abstract_missing`
- `contrary_underrepresented`
- `implicit_controversy`
- `sufficient`

然后 LLM decider 在该 failure mode 下选择 action 并给出 reason。

优点：

- 直接解决当前最大问题：action 选择不稳定；
- 仍然保留 Agent 属性；
- 面试叙事强：不是让 LLM 乱决策，而是“规则诊断 + LLM 策略选择”；
- 可测试、可 ablation。

缺点：

- 需要新增 diagnostic module；
- benchmark 需要再跑一轮；
- 需要设计 failure mode 判定规则。

适合场景：

- 想把 Layer 3 做得更像真正可控 Agent。

### 方案 C：重写 README + 面试展示材料

内容：

- 修复乱码 README；
- 压缩成五个部分：
  1. 一句话项目定位；
  2. 系统架构图；
  3. 核心改进点；
  4. benchmark 结果；
  5. quick start。
- 加一段 interview pitch。

优点：

- 立刻提升展示效果；
- 当前项目内容已经足够，需要整理；
- 对简历/面试最直接。

缺点：

- 不增加新技术功能；
- 如果现在就停，Layer 3 的 decider 问题仍然存在。

适合场景：

- 准备投简历或面试前一天。

### 方案 D：增加成本与 token budget 追踪

内容：

- 记录每次 LLM extractor / decider 调用；
- 估算 token / RMB cost；
- benchmark 报告里加入 cost per useful evidence。

优点：

- 很工程化；
- 能证明你考虑真实系统成本；
- 和 Agent loop 的收益权衡直接相关。

缺点：

- 对核心效果帮助有限；
- 需要整理 cache 与调用统计。

适合场景：

- 想让项目更像生产系统，而不是算法 demo。

### 方案 E：前端或可视化 Demo

内容：

- 做一个简单 Streamlit / web UI；
- 输入 query；
- 展示 retrieval trace、citation verification、grounding、controversy split、agent actions。

优点：

- 面试展示直观；
- 非技术面试官更容易理解；
- 能把已有 markdown report 变成可交互体验。

缺点：

- 工作量中等；
- 容易偏离核心算法与系统设计；
- 目前优先级不如 decider 稳定性和 README。

适合场景：

- 如果需要作品集展示，而不仅是代码仓库。

## 8. 最推荐路线

原计划按这个顺序做：

### Step 1：实现两阶段 Decider

状态：已完成。

原因：

- 当前最大短板是 action selection；
- A+C 已证明“让 LLM 更克制”有用，但 prompt 还不够；
- 两阶段 decider 能把 failure mode 诊断显式化，让 Agent 更可控；
- 这一步做完后，Layer 3 的“Agent”叙事会更硬。

建议实现方式：

```text
observation
  -> diagnose_failure_mode(state)
  -> constrained action candidates
  -> LLM chooses action + reason
  -> execute
  -> record utility
```

候选 action 示例：

| Failure mode | Candidate actions |
| --- | --- |
| sparse_retrieval | rewrite_query / search_s2 / stop |
| abstract_missing | fetch_full_abstract / rewrite_query / stop |
| contrary_underrepresented | contrarian_search / search_s2 / stop |
| implicit_controversy | search_s2 / contrarian_search / stop |
| sufficient | stop |

### Step 2：重跑 hard benchmark，比较 V3 vs V4

状态：已完成。

目标不是追求所有指标都涨，而是看：

- expected action taken 是否从 6/12 提升；
- expected controversy match 是否保持或提升；
- article bloat 是否继续下降；
- HCG delta 是否仍然为正；
- contrarian_search 是否只在该用时使用。

### Step 3：重写 README

状态：已完成。

把 README 修成最终展示入口。

建议只保留：

1. 一句话项目定位；
2. 架构图；
3. 核心改进点；
4. benchmark 结果摘要；
5. quick start。

### Step 4：固定最终 Demo Case

状态：已完成。

推荐继续使用 omega-3 cardiovascular / atrial fibrillation 相关 query。

原因：

- 医学领域通用；
- 面试官容易理解；
- 有支持性证据，也有反对性风险信号；
- grounding 和 controversy 都能展示。

最终 demo 要展示：

- citation verification status；
- quote grounding status；
- PICO；
- evidence level；
- supportive / contrary / unclear；
- agent action trace。

### Step 5：补一页 Interview Pitch

状态：已完成。

把项目讲法固定成 60 秒版本和 3 分钟版本。

核心讲法：

> 我做了一个医学文献综述 Agent，不是让 LLM 直接写综述，而是把医学综述拆成检索、引用核验、LLM 抽取、quote grounding、争议证据呈现和 Agent loop。Layer 1 用 LLM 抽 PICO、方向、置信度和 supporting quote；Layer 2 把 quote 回查原 abstract，标 exact / fuzzy / hallucinated；Layer 3 让 LLM 基于当前证据状态选择 rewrite_query、search_s2、fetch_full_abstract、contrarian_search 或 stop。我还做了普通 benchmark 和 hard benchmark，发现 Agent 在普通 query 上不一定提升，但在 hard query 上能增加高置信 grounded evidence。经过 prompt calibration 和 action utility feedback，expected controversy match 从 7/12 提升到 9/12，同时 article bloat 从 +93 降到 +69。

## 9. 当前推荐结论

现在不要继续盲目加功能。五步主线已经完成，下一步应该只做小范围打磨。

如果继续开发，最值得做的是：

1. 调整 `implicit_controversy` 和 `contrary_underrepresented` 的 diagnostic 阈值；
2. 加一个 escalation rule：`search_s2` 增加 HCG 但 contrary 仍为 0 时，允许一次 `contrarian_search`；
3. 加 cost-per-useful-evidence 统计；
4. 不再新增 action，避免系统复杂度继续上升。

做到这一步，这个项目就可以很有底气地讲成：

- 有真实医学检索；
- 有引用核验；
- 有 LLM grounding；
- 有争议点识别；
- 有 Agent loop；
- 有 A/B；
- 有负结果分析；
- 有 hard benchmark；
- 有 ablation；
- 有下一步工程判断。

这比一个普通 RAG demo 强很多。
