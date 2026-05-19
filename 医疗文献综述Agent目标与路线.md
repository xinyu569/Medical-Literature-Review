# 医疗文献综述 Agent 目标与路线

## 1. 项目目标

构建一个面向医疗文献综述场景的 RAG Agent，重点解决普通 Deep Research 在医疗场景中的三个问题：

- 引用不可靠：可能生成不存在、信息不完整或无法核验的文献引用。
- 证据不可分层：不同研究类型的证据强度没有被区分，导致结论可信度不清晰。
- 覆盖不可评估：系统生成了综述，但很难判断检索是否充分、结论是否有依据。

第一版目标不是做“医疗专家级诊疗助手”，而是做一个可以在面试中讲清楚工程价值的文献综述 Agent：

- 能检索真实医学文献。
- 能验证引用真实性。
- 能标注文献证据等级。
- 能生成结构化综述。
- 能用 benchmark 量化对比 baseline。

## 2. 项目边界

### 第一版必须做

- PubMed 检索。
- Semantic Scholar 检索或补充。
- Query fallback 策略。
- PMID / DOI / 标题 / 年份等引用字段核验。
- 研究类型识别与证据等级分级。
- 结构化综述输出。
- benchmark 与自动评测报告。

### 第一版谨慎做

- 文献争议点显式呈现。
- 只做直接冲突或方向相反的结论聚合。
- 不承诺复杂医学因果推理。

### 第一版暂不做

- 临床诊断或治疗建议。
- Google Scholar 强依赖。
- 全量条件矛盾推理。
- 复杂多轮医学专家系统。
- 大规模私有医学知识库建设。

## 3. 当前完成到哪一步

截至当前阶段，项目已经从“方案确定与任务收敛”进入 Milestone 1 的工程起步阶段。

已经完成：

- 明确了项目方向：从 Coding Agent 扩展到医疗文献 RAG Agent。
- 明确了求职叙事：引用可靠性、证据等级、评测体系是核心卖点。
- 初步确定系统架构：检索层、引用验证、证据分级、综述生成、评测体系。
- 明确了第一版范围：先做可靠检索与评测闭环，再做争议处理。
- 明确了风险控制：医疗安全边界、Google Scholar 不作为核心依赖、矛盾推理暂时收敛。
- 初始化了 Python 项目骨架。
- 实现了 PubMed 检索与 efetch 文献详情获取。
- 实现了 PubMed XML 解析，支持 PMID、标题、期刊、年份、DOI、摘要、Publication Type。
- 实现了基础引用字段完整性校验，并输出 PMID / DOI 解析级别。
- 实现了基于 Publication Type 的初版证据等级分级。
- 实现了 Markdown 综述报告生成。
- 生成了一份真实 PubMed 查询样例报告：`outputs/knee_oa_exercise.md`。
- 实现了 PubMed query fallback：自然语言查询结果不足时自动移除常见停用词、改写为关键词查询，并在报告中展示 Search Trace。
- 生成了一份 fallback 样例报告：`outputs/knee_oa_exercise_fallback.md`。
- 实现了 benchmark 框架：支持批量任务、baseline 与 improved 策略对比、Markdown 评测报告输出。
- 添加了内置 benchmark 任务：骨科、老年医学、数字健康三个方向。
- 实现了 Semantic Scholar 跨源引用校验的三层状态：`verified`、`likely_verified`、`unverified`，并保留 `not_checked` 处理第三方限流。
- 报告中会显式展示 Cross-source status、Cross-source URL 和校验原因，不静默丢弃不一致文献。
- 为 Semantic Scholar 查询增加了本地文件缓存、429 限流退避重试和 benchmark 跨源状态指标。
- 实现了争议点呈现 MVP：按 supportive / contrary / unclear 分层展示文献方向。
- 实现了多源数据融合 MVP：PubMed 结果不足时尝试 Semantic Scholar search 补充，并按 DOI / Reference ID / 标题相似度去重。
- 报告中新增 Source mix，用于展示 PubMed 与 Semantic Scholar 的来源分布。
- 将争议点方向识别升级为可插拔抽取器接口，当前默认实现为规则抽取器，并在报告中标注 extractor 来源。
- benchmark 增加了争议点指标：supportive / contrary / unclear 计数、controversy detected、unclear rate、source mix、extractor name。
- 生成了新版 benchmark 报告：`outputs/benchmark_with_controversy.md`。
- 扩展 benchmark 到 10 个任务，覆盖骨科、老年医学、数字健康、风湿、内分泌、睡眠医学、心理健康、心血管、康复等方向。
- 将 benchmark 报告改成问题驱动结构，回答引用核验率、fallback 相比 naive baseline 的提升，以及争议点识别在哪些任务上有效/失效。
- 生成最终问题驱动 benchmark 报告：`outputs/benchmark_final_questions.md`。
- README 增加了项目亮点、demo report、benchmark report 和中英文简历 bullet。
- 固定最终 demo case 为 `omega3_cardiovascular`，生成报告：`outputs/demo_omega3_cardiovascular.md`。选择原因：心血管领域通用、争议点明显、证据等级高、引用大部分可跨源核验。
- README 已整理为面试展示版，只保留项目定位、系统架构、核心改进点、benchmark 摘要和快速运行说明。
- 增加 5 任务小规模人工标注争议点评估：`benchmarks/gold_controversy.json` 与 `outputs/gold_controversy_eval.md`。
- Gold eval 当前结果：controversy precision 100%、recall 67%、PMID-labeled direction accuracy 80%，并显式记录 low-carb 漏检和 omega-3 个别 PMID 方向误判。
- 添加了基础解析与证据分级测试，当前测试通过。

尚未完成：

- Git 仓库初始化。
- Semantic Scholar API 调通。
- 更严格的引用真实性验证。
- 更稳健的 Semantic Scholar 检索 fallback。
- Semantic Scholar API 缓存清理策略与批量复跑优化。
- 更系统的 query fallback 策略评估。
- 增加 LLM 或结构化摘要抽取器实现。
- benchmark 争议点指标与人工标注集对齐。
- 更大规模 benchmark 数据集构建。
- baseline 与 improved agent 多轮对比实验。
- README、demo、简历描述。

## 4. 当前完成度评估

按完整可展示项目计算，当前完成度约为 95%。

| 模块 | 完成度 | 状态 |
| --- | ---: | --- |
| 项目定位与叙事 | 80% | 已基本明确 |
| 功能范围收敛 | 70% | 已确定 MVP 方向 |
| 系统架构设计 | 60% | 已有基础模块拆分 |
| 数据结构设计 | 40% | 已有 Article / CitationCheck / EvidenceAssessment |
| 检索模块 | 45% | PubMed 初版和 query fallback 已跑通，缺 Semantic Scholar |
| 引用验证模块 | 70% | 已实现 PubMed + Semantic Scholar 三层跨源校验、缓存和限流退避 |
| 证据等级模块 | 30% | 已基于 Publication Type 做规则分级 |
| 综述生成模块 | 25% | 已能生成基础 Markdown 报告 |
| 评测体系 | 90% | 已有 10 任务问题驱动 benchmark、小规模人工标注 gold eval、跨源指标和争议点有效/失效分析 |
| 争议点呈现 | 60% | 已有 supportive/contrary/unclear 分层、多源 source mix 和可插拔抽取器 |
| 多源数据融合 | 40% | 已有 S2 search 补充、去重和限流可解释记录 |
| Demo 与 README | 90% | 已固定 omega-3 demo，并将 README 收敛为面试展示版 |

整体判断：

项目方向已经比较稳，并且已经跑通了 PubMed 到 Markdown 报告的最小工程链路。当前版本已经具备初步“失败可解释”、“可量化评测”、“跨源引用核验”、“争议点呈现”和“多源数据融合”能力。下一步最重要的是最后工程收尾：初始化 git、检查文件清单、保留必要 demo 输出，并准备最终项目展示话术。

## 5. 下一步可选方案

### 方案 A：先做最小可运行闭环

内容：

- 初始化项目结构。
- 调通 PubMed 检索。
- 输入一个医学问题，返回真实文献列表。
- 输出基础 Markdown 综述。
- 每条引用带 PMID、标题、年份、期刊、DOI。

优点：

- 最快看到成果。
- 风险最低。
- 方便后续逐步加引用验证、证据等级、评测。
- 避免一开始设计过重。

缺点：

- 第一阶段亮点不够强。
- 暂时还体现不出完整差异化。

适合场景：

- 当前项目刚起步。
- 需要尽快从 0 进入可运行状态。

### 方案 B：先做引用验证与证据等级核心模块

内容：

- 先不追求完整 Agent。
- 重点实现文献元数据核验。
- 实现 PMID / DOI / 标题一致性检查。
- 实现研究类型分类和证据等级打标。

优点：

- 直接切中项目最大卖点。
- 面试叙事强。
- 后续接入任何检索或生成模块都能复用。

缺点：

- 没有完整 demo 时，展示效果偏底层。
- 对 API 和数据字段理解要求更高。

适合场景：

- 已经有一批文献输入。
- 想优先打磨技术差异化。

### 方案 C：先做 benchmark 和评测体系

内容：

- 先设计 10-20 个医学综述任务。
- 定义引用准确率、覆盖度、证据等级准确率等指标。
- 写自动评测报告生成器。
- 后续每加一个策略都能量化对比。

优点：

- 最符合“可量化改进”的求职叙事。
- 能避免项目变成普通 demo。
- 后期 README 和简历非常好写。

缺点：

- 前期看不到酷炫效果。
- 没有 agent pipeline 时，评测数据可能要先手工构造。

适合场景：

- 已有基础 agent。
- 或者非常重视实验结果和面试说服力。

### 方案 D：先做矛盾信息处理

内容：

- 抽取 intervention、population、outcome、direction。
- 聚合同一 intervention + outcome 下的正负结论。
- 输出争议点摘要。

优点：

- 差异化最强。
- 展示效果最亮。

缺点：

- 难度最高。
- 容易陷入医学语义判断。
- 如果检索和引用验证没做好，矛盾分析会建立在不可靠输入上。

适合场景：

- 前面基础模块已经跑通。
- 项目需要冲刺更高亮点。

## 6. 推荐方案

最推荐采用：方案 A + 方案 B 的组合，但执行顺序是先 A 后 B。

推荐路线：

1. 先用方案 A 跑通最小闭环。
2. 然后立刻接方案 B，把引用验证和证据等级做成核心能力。
3. 第三步再补方案 C，用 benchmark 把改进量化。
4. 最后只做轻量版方案 D，作为高级亮点。

推荐原因：

- 当前仓库还没有代码，最需要先建立可运行系统。
- 只做底层模块会缺少可展示 demo，面试时不够直观。
- 只做 demo 又容易变成普通 RAG 项目，缺少差异化。
- 先闭环、再增强引用可信度，是工程风险最低、产出最快、叙事最稳的路线。

## 7. 建议里程碑

### Milestone 1：最小闭环

目标：

- 输入医学问题。
- 检索 PubMed 文献。
- 整理文献元数据。
- 生成基础综述 Markdown。

完成标准：

- 能跑一个命令生成一份综述。
- 引用列表中的 PMID、标题、年份、期刊可追溯。

预计完成度提升：

- 从 10% 到 30%。

### Milestone 2：引用验证与证据分级

目标：

- 验证引用真实性。
- 标注文献来源。
- 识别研究类型。
- 输出证据等级摘要。

完成标准：

- 每条引用有 verified / unverified 状态。
- 综述中可以显示“高/中/低证据等级”。

预计完成度提升：

- 从 30% 到 55%。

### Milestone 3：评测体系

目标：

- 构建 benchmark。
- 对比 baseline 和 improved agent。
- 自动生成评测报告。

完成标准：

- 至少 10 个医学问题。
- 至少 3 个指标：引用准确率、覆盖度、证据等级准确率。
- README 中能展示量化结果。

预计完成度提升：

- 从 55% 到 75%。

### Milestone 4：争议点呈现与项目包装

目标：

- 做轻量版矛盾/争议检测。
- 优化报告结构。
- 完成 README、demo case、简历描述。

完成标准：

- 能展示支持/不支持/证据不足的文献分层。
- 有一份完整 demo 输出。
- 简历 bullet 可以直接使用。

预计完成度提升：

- 从 75% 到 90%。

## 8. 最小可展示版本定义

最小可展示版本应该包括：

- 一个 CLI 或脚本入口。
- 一个示例问题。
- 一份自动生成的医学文献综述。
- 一份引用验证结果。
- 一份证据等级统计。
- 一份 benchmark 对比报告。
- 一个 README 说明系统架构、工程取舍和实验结果。

如果只能做一个版本，应优先保证：

- 引用真实。
- 证据等级可解释。
- 评测结果可量化。

## 9. 下一步立即行动

建议下一步直接开始 Milestone 1：

1. 初始化项目结构。
2. 选择技术栈。
3. 定义文献数据结构。
4. 调通 PubMed API。
5. 用一个固定医学问题生成第一份基础综述。

建议技术栈：

- Python。
- Typer 或 argparse 做 CLI。
- requests 或 httpx 调 API。
- pydantic 定义数据结构。
- markdown 输出报告。
- pytest 做后续评测。

第一批示例问题建议选择非诊疗建议型、文献丰富、风险较低的问题：

- `What is the effect of exercise therapy on knee osteoarthritis pain?`
- `What is the evidence for vitamin D supplementation in preventing fractures in older adults?`
- `What is the effectiveness of telemedicine follow-up for diabetes management?`
