# Interview Pitch

## 60-Second Version

我做了一个面向医学文献综述的 RAG Agent。它不是让 LLM 直接写综述，而是把医学综述拆成可审计的多层流水线：先用 PubMed 检索和 fallback 拿文献，再用 Semantic Scholar 做跨源核验，然后让 LLM 抽取 PICO、结论方向、置信度和 supporting quote，最后把 quote 回查 source abstract，标成 exact、fuzzy 或 hallucinated。我也在 DeepSeek、Claude Haiku、GPT-4o-mini 三个 model 上做了对照 benchmark，验证 controversy match 10/12 在三家都成立——说明可控性来自架构本身。

核心是可靠性。每篇文献都有 citation verification status，每条 LLM quote 都有 grounding status，争议点也不会被压平，而是按 supportive、contrary、unclear 分开展示。

我还加了 Layer 3 Agent loop。Agent 每轮观察当前 retrieved count、missing abstract、grounding quality、citation status、controversy split、HCG count 和上一步 action utility，然后在 `rewrite_query`、`search_s2`、`fetch_full_abstract`、`contrarian_search`、`stop` 里选择下一步。最新版本是两阶段 decider：先由 deterministic diagnostic layer 判断 failure mode，再让 LLM 在受约束 action set 里决策。

评测上我没有只挑好看的结果。omega-3 grounded demo 里，LLM supporting quote 6/6 exact match，hallucination rate 是 0%。普通 gold benchmark 上，Agent 没有改善 unclear rate，说明 easy query 上扩检索会引入噪声。然后我做了 12-task hard benchmark，专门测 sparse retrieval、abstract missing 和 contrary evidence underrepresented。V4 two-stage decider 把 expected action taken 从 6/12 提到 8/12，article bloat 从 +69 降到 +53，但 expected controversy match 从 9/12 回到 8/12，说明系统更可控但更保守。

最后我把整套 pipeline 抽象成 OpenAI-compatible client，通过 AIHubMix 在 DeepSeek、Claude Haiku、GPT-4o-mini 三个 model 上跑同一份 hard benchmark。结论是 controversy match 三家都是 10/12——说明系统的可控性主要来自 architecture（grounding + diagnostic + 受约束 action set），不是某个 model 的偶然。

## 3-Minute Version

这个项目的起点是：医学文献综述里最危险的不是“能不能生成一段话”，而是引用是否可靠、LLM 有没有编 quote、反对证据有没有被漏掉、检索失败是否可解释。

所以我把系统做成三层。

Layer 0 是 retrieval 和 verification。系统以 PubMed 为主检索源，记录原始 query 和 fallback query，解析 PMID、DOI、年份、期刊、abstract 和 publication type。然后用 Semantic Scholar 做补充和 cross-source verification，把引用标成 `verified`、`likely_verified`、`unverified` 或 `not_checked`。标题匹配不用精确字符串，而是轻量相似度，避免大小写、标点、连字符和缩写差异造成误判。

Layer 1 是 LLM extraction。DeepSeek extractor 对每篇文献输出 PICO、direction、confidence 和 supporting quote。相比 rule baseline，它不会因为简单关键词误判，比如把 “no significant drug interactions” 错当成 “no treatment effect”。

Layer 2 是 grounding。系统把 LLM supporting quote 回查原 abstract，标成 exact、fuzzy、hallucinated 或 not_applicable。hallucinated quote 会被降权。最终报告按 supportive、contrary、unclear 展示争议点，不静默丢掉不一致证据。

Layer 3 是 Agent loop。最开始我做的是纯 LLM decider，让 LLM 看 observation 后选择 action。真实 A/B 发现它确实会行动，但也会过度行动，尤其喜欢在 supportive evidence 很多时反复做 `contrarian_search`。后来我加了 action utility feedback，让它看到上一步到底加了多少高质量证据、多少 contrary、多少 unclear。再后来做了 V4 两阶段 decider：系统先诊断当前 failure mode，比如 sparse retrieval、abstract missing、contrary underrepresented、implicit controversy 或 sufficient，再限制 LLM 只能从对应候选 action 里选。

评测结果比较诚实。Layer 1/2 的 omega-3 demo 中，6 条 LLM supporting quote 全部 exact match 原 abstract，hallucination rate 0%。但普通 5-task gold benchmark 上，Agent 没有提升 unclear rate，说明 easy query 上 Agent 不一定有增量，甚至会引入噪声。于是我构造了 12-task hard benchmark，专门测 Agent 应该发挥作用的场景。V4 相比 V3，expected action taken 从 6/12 提升到 8/12，article bloat 从 +69 降到 +53，unclear delta 从 +26 降到 +20，同时仍然增加 +32 个 high-confidence grounded directional articles。代价是它更保守，contrary delta 从 +6 降到 +3，expected controversy match 从 9/12 回到 8/12。

我对这个结果的理解是：这个 Agent 不是“无条件提高准确率”的魔法层。它的价值是在检索失败、abstract 缺失、证据不平衡时做可审计的补救。当前下一步不是再加 action，而是调 failure-mode diagnostic 和 escalation rule，比如 search_s2 后如果 HCG 增加但 contrary 仍然为 0，再允许一次 contrarian_search。

## Demo Case

推荐展示 omega-3 cardiovascular benefit / cardiovascular outcomes。

理由：

- 心血管领域通用，面试官容易理解；
- omega-3 既有 cardiovascular benefit 叙事，也有风险/反方证据；
- 能同时展示 citation verification、PICO、quote grounding、evidence level、controversy split 和 agent action trace；
- 不像骨科过于专业，也不像太简单的 query 那样看不出 Agent 价值。

重点文件：

- `outputs/demo_omega3_llm_grounded.md`
- `outputs/agent_omega3_cardiovascular.md`
- `outputs/HARD_AB_FINDINGS_V5.md`
- `outputs/agent_vs_baseline_hard_v5.md`
- `outputs/MODEL_COMPARISON.md`
- `outputs/FINAL_DEMO_CASE.md`

## If Asked About Limitations

- Agent 在 easy query 上不一定有用，普通 gold benchmark 已经暴露了这个负结果。
- V4 两阶段 decider 提升了 action selection 和成本控制，但因为更保守，contrary evidence discovery 下降；V5 priority-aware diagnostic 又把 contrary discovery 拉回来，但 article bloat 上升，是 trade-off。
- Model comparison 是 single run per model，不是 multi-seed 平均；12 任务也偏小，结论是趋势性的而不是统计显著。所有 model 都通过 AIHubMix 路由，所以延迟里包含 provider overhead，AIHubMix 也可能把 deepseek-chat 路由到 flash 变体。
- Semantic Scholar 公共 API 会限流，所以系统把这类情况标成 `not_checked` 或记录为 transient failure，不伪装成 verified。
- 当前 benchmark 衡量的是检索可靠性、引用核验、grounding 和争议证据行为，不声称评估临床结论正确性。
- 下一步会调 failure-mode diagnostic 和 escalation rule，而不是盲目增加更多 action。
