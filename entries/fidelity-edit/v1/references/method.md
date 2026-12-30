# 方法与决策规则

ai-e194e609

## 目标

只改写编辑圈定的编号目标段（E01—E08，公开开发案例 E01—E09；或黄色高亮所在段）。每个特征命中只是候选，不是结论；每次改动都有 span、规则、理由与 meaning_risk；每个目标段交付可直接替换的成稿与保真核对表。

## 流程

1. 读取 `case.json`、`task.md` 与材料，记录语言、体裁、锁定范围、作者要求与 `output_contract`。
2. 定位目标：显式 `targets`/`candidates` → Word 中 `E01` 等编号段（前缀保留在改后文本之外）→ 含黄色高亮 run 的段落（整段为可替换单元，高亮记入 `highlight`）→ 含特征段落（并写明）。无目标时处理全稿并说明。
3. 检测特征：9 类自动检测（formulaic_transition、inflated_claim、empty_triad、not_x_but_y、generic_summary、excessive_hedging、em_dash_overuse、unsupported_generalization、mechanical_sequence）；另 5 类（repetition_reporting、nominalization_verbosity、vague_evaluative、superficial_tail、novelty_padding）由代理逐段判断。维度定义见 `features.py` 的 `FEATURE_DIMENSIONS` 与 `SKILL.md` 清单。
4. 在改动前分配全局特征号 `F0001`…，保证台账稳定可回指。
5. 取最小侵入动作：`rewrite`（改 span）、`delete`（删 span）、`delete_sentence`（仅当剩余句无命题）、`keep`（承载意义）、`flag`（需作者裁定）。基线规则：删不承载关系的连接词与空框架；中性化拔高；合并双层情态；not-X-but-Y 改为 Y rather than X 且两项保留；破折号改逗号；三连与无出处泛化标 flag；机械序号默认 keep。
6. 代理按 `SKILL.md` 写 `/app/work/edits.json`（`targets` 整段覆盖或 `features` 逐特征覆盖）并可重跑 `run.py` 得到完整成稿。整段覆盖后仍须过保真核对表与 `validate.py`。
7. 输出台账、逐句对照、核对表、替换稿、diff、统计与 `result.json`。即使没有改动也写出这些文件并说明。

## 保真检查

`fidelity.check_target` 对改写前后做 11 组多重集比较：

| 组 | 变化 | 处理 |
|---|---|---|
| numbers 数字/单位 | 丢失或新增 | error |
| citations 引文编号 | 丢失或新增 | error |
| quotes 引语原文 | 丢失或新增 | error |
| terms 术语/缩写 | 丢失或新增 | error |
| negation 否定 | 新增 | error |
| negation 否定 | 减少超出台账解释 | review；未超出记 expected |
| hedges 限定语 | 新增或超量减少 | review；台账解释的双层情态合并记 expected |
| claim_strength 论断强度 | 新增强动词 | error；减少 review |
| causal 因果 | 新增因果表述 | error；减少 review |
| conditions 条件/适用对象 | 丢失 | error；新增 review |
| boundary 外推边界/局限 | 丢失 | error；新增 review |
| research_status 研究状态 | 计划/示例标记丢失、计划句被写成已完成 | error；观测/解释标记变化 review |

`expected_deltas` 从已记录的改写动作（`not_x_but_y`、双层情态的 `before`/`replacement`）估算允许的否定、限定减少量，只抵消台账能解释的部分。

## 优先级与阈值

| 规则 | 值 |
|---|---|
| 自动特征族 | transition、inflated、triad、not_x_but_y、generic_summary、hedging、em_dash、unsupported_generalization、mechanical_sequence |
| 去重优先级 | inflated / not_x_but_y / triad / unsupported_generalization > hedging > em_dash / mechanical > transition > generic |
| 目标段 | 编号段或高亮段落整段可替换；未编号段落只读 |
| 改写粒度 | 句内重组/压缩，不跨目标段合并，不改只读段落 |
| 状态 | `ok` 无保真错误且无 flag/待复核；`partial` 有 flag、待复核或保真错误；`empty` 无输入；`error` 读不到输入 |

## 红线（重大错误）

- 新增或篡改关键数据、研究活动、对象、方法或引文；把计划、构造示例或解释写成已完成研究。
- 改反核心比较方向；把描述性关系写成因果；把引文移到另一项主张；把有限发现扩大为普遍结论。
- 删除条件、例外、适用边界或必要限定语；新增否定或把否定改反。

## 为什么保守

漏掉一个风格问题只是少改一处；误删一个数字、条件、引文落点或必要性限定语会直接改变研究含义。因此不确定时保留原文并标 `keep`/`flag`/`needs_review`，不静默改动，不编造文献或数据。

## 复现

同一输入产生相同顺序的 id 与字节；排序不依赖随机种子或墙钟时间。规则变更须同步更新 `references/method.md`、`validate.py` 与 `selftest.py`。
