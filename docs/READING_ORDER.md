# Reading Order

如果你只有 5 分钟读这个项目，按这个顺序看。

## 1. README

先看仓库根目录的 `README.md`。

它回答三个问题：

- 这个项目不是普通 RAG demo，而是什么；
- 系统架构分几层；
- 当前 benchmark 结果和 trade-off 是什么。

## 2. Final Demo Case

再看 `outputs/FINAL_DEMO_CASE.md`。

它说明为什么最终 demo 选择 omega-3 / cardiovascular benefit，以及面试展示时应该强调哪些能力：

- citation verification；
- LLM quote grounding；
- supportive / contrary / unclear；
- Agent action trace；
- 负结果和 trade-off。

## 3. Layer 1/2 Findings

看 `outputs/LAYER1_2_FINDINGS.md`。

这一份解释基础能力：

- LLM extractor 如何输出 PICO / direction / confidence / supporting quote；
- quote 如何回查 source abstract；
- omega-3 demo 里 hallucination rate 为什么是 0%；
- LLM 相比 rule baseline 的优点和保守性。

## 4. Layer 3 Findings

看 `outputs/LAYER3_FINDINGS.md`。

这一份解释 Agent 为什么成立：

- ReAct loop 如何观察当前状态；
- action set 是什么；
- 为什么需要 `fetch_full_abstract`、`search_s2`、`contrarian_search`；
- 开发过程中暴露并修复了哪些真实 failure mode。

## 5. A/B Findings

看 `outputs/AB_FINDINGS.md`。

这一份很重要，因为它不是报喜文档。它说明：

- Agent 在普通 easy queries 上没有稳定收益；
- 扩检索会引入 unclear noise；
- 为什么需要 hard benchmark；
- 为什么项目没有停留在“看起来像 Agent”。

## 6. Hard Benchmark V5

接着看：

- `outputs/HARD_AB_FINDINGS_V5.md`
- `outputs/agent_vs_baseline_hard_v5.md`

这里是 Layer 3 当前迭代的最终评测结论：

- V5 priority-aware diagnostic 增加了 contrary discovery 和 HCG；
- 但也增加了 article bloat 和 unclear evidence；
- `mammography_age_40` 是已知 unresolved edge case；
- 项目选择停在 V5，把 action ranking / escalation policy 作为 future work，而不是继续为单个 case 堆规则。

## 7. Model Comparison

最后看 `outputs/MODEL_COMPARISON.md`。

同样的 12 任务 hard benchmark，同样的 prompt、retrieval、grounding、diagnostic，只换 LLM model（DeepSeek / Claude Haiku / GPT-4o-mini，全部通过 AIHubMix 路由）。

为什么这份重要：

- 它回答了 senior 面试官最尖锐的问题——"是 prompt 的功劳还是 model 的功劳"；
- 答案是 **controversy match 三家都 10/12**，说明 architecture 的贡献大于 model；
- 同时给出可读的 cost / quality trade-off：Haiku 最激进（+72 HCG, +15 contrary）但最贵最 bloat；GPT-4o-mini 最便宜最快但 contrary discovery 偏弱；DeepSeek 居中；
- 配套支撑数据：`outputs/agent_vs_baseline_hard_{deepseek,haiku,gpt4omini}.md`。

## One-Sentence Takeaway

这个项目的核心价值不是“Agent 一定提高准确率”，而是：

> 把医学文献综述拆成可审计的检索、引用核验、LLM grounding、争议证据呈现和 Agent 决策循环，并用 benchmark 诚实评估何时有用、何时会引入成本和噪声；跨 3 个 LLM 的对比进一步验证收益主要来自 architecture，不是 model 的偶然。
