# 拆书总工 · novel-deconstruct-master

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release](https://img.shields.io/badge/release-v2.3.0-blue.svg)](https://github.com/zeno-Tse/novel-deconstruct-master/releases/tag/v2.3.0)
[![Python](https://img.shields.io/badge/python-3.7%2B-brightgreen.svg)](scripts/chaishu.py)
[![Tests](https://img.shields.io/badge/tests-77%20passed-brightgreen.svg)](tests/run_tests.py)

**让 AI 拆书从「写一篇读后感」变成「做一次可回查的取证」。**

给它一本书的正文，它产出逐章事实层、跨章证据账本、六道机器门禁和一份每条结论都能回到原文某一章的报告。

- **你拿到什么**：逐章 JSON + 聚合报告 + CSV 表 + `gate` 通过记录，不是一段散文。
- **它凭什么可靠**：引文必须精确命中原文（2–25 个非空白字符，近似命中不算）、原文与逐章与索引三级 SHA-256 绑定（改一个字就失效）、冲突必须写进报告否则门禁阻断。
- **成本**：Python 3.7+ 标准库，零第三方依赖，零 API Key。脚本负责确定性与校验，LLM 负责阅读与判断，两者不互相冒充。

## English

An evidence-backed deconstruction workbench for Chinese web novels and novels. It turns "have an AI write a book review" into a reproducible, auditable analysis pipeline: deterministic chapter indexing with SHA-256 binding, a per-chapter structured fact layer, a claim ledger with evidence grades, exact-quote verification, and six machine quality gates. Everything is standard-library Python; the LLM reads and judges, the script indexes, cross-checks and blocks.

Keywords: novel analysis, book deconstruction, Chinese web novel, webnovel teardown, story structure analysis, LLM agent skill, evidence ledger, quality gates.

## 真实输出（不是示意）

```text
$ python3 scripts/chaishu.py profile --out 拆文库/书名
体检 1 章 → metrics.md｜平均章长 98.0｜对话占比 0.102｜章末有钩率 1.0

$ python3 scripts/chaishu.py verify --out 拆文库/书名 --analysis \
    --report 拆文库/书名/拆文报告.md --claims assets/claims.example.json
引文回查：28 条（claims+报告+逐章）｜精确 28｜近似但不通过 0｜未命中/不合规 0 → PASS

$ python3 scripts/chaishu.py gate --out 拆文库/书名 --report 拆文库/书名/拆文报告.md
  门3：0 条 C 级冲突已全部并列呈现 ✓
质检（第1–1章 / 全书1章）→ PASS
```

`PASS` 的含义是：引文在原文里找得到、字段类型合法、冲突已披露、报告模板没缺块。它**不**证明"这段原文真的支持这个文学判断"——那是人的活，报告里必须标出来。

## 和「让 AI 写读后感」差在哪

| | 一键读后感 | 本方案 |
|---|---|---|
| 结论能不能回查 | 不能，全靠模型口气 | 每条关键事实挂章节定位，引文机器逐字回查 |
| 改稿后旧结论 | 静默失效，没人知道 | 原文/逐章/索引 hash 绑定，改一个字 `verify` 就过期，`gate` 拒绝复用 |
| 遇到矛盾的伏笔、设定 | 被模型自动抹平 | 进 `conflicts.json`，必须在报告里并列披露，否则阻断 |
| 覆盖范围 | 常把前 3 章说成全书 | 范围写死传参，报告必须声明实际分析了哪些章 |

## 适用 / 不适用

**适合**：开篇值不值得追、学一本的写法、给作品做结构诊断、跨章查设定崩坏、几本书做机制对比、把拆解结果交给团队复用。

**不适合**：指望它直接写出一段可发布的书评或推荐文案（它只做拆解，不代写）；只想听一句"这书好不好看"；没有正文只有书名的场合（会降级并明确说哪些结论没正文支撑）；想拿它续写或仿写同款正文（明确不做）。

## 项目结构

```text
novel-deconstruct-master/
├── SKILL.md                              # Agent 主流程与运行契约
├── scripts/chaishu.py                    # 10 个子命令；零第三方依赖
├── tests/run_tests.py                    # 回归测试
├── references/
│   ├── 00-pathway-comparison.md          # 方法路径对比与取舍
│   ├── 01-chapter-schema.md              # L1 逐章 12 个固定字段 + 1 个可选推断字段
│   ├── 02-crosscheck.md                  # L2 多视角复核、独立性与复读
│   ├── 03-aggregation.md                 # L3 聚合方法
│   ├── 04-genre-router.md                # 类型权重与附加维度
│   ├── 05-quality-gates.md               # 六道门与人工审计边界
│   ├── 06-report-template.md             # 报告结构
│   ├── 07-failure-modes.md               # 崩点、降级和熔断
│   ├── 08-provenance.md                  # 来源编目
│   ├── 09-agent-orchestration.md         # 多 Agent 分工、上下文隔离与交接
│   ├── 10-evidence-and-claim-ledger.md   # 证据等级、Claim ledger 与矛盾账本
│   └── 11-runtime-and-recovery.md        # 文件安全、执行、断点续跑
└── assets/
    ├── chapter.example.json              # 单章 L1 示例
    ├── claims.example.json               # Claim 与证据示例
    ├── 拆文报告模板.md
    ├── 示例原文.txt
    ├── agent_task_packet.example.json       # Agent 标准任务包模板
    └── run_manifest.example.json            # 运行状态/断点记录模板
```

## 安装与依赖

将整个目录放进 Agent 可读取的技能目录（例如 Claude Code 的 `.claude/skills/novel-deconstruct-master/`，或任何以 `SKILL.md` 为入口的 Agent 技能目录）。脚本要求 Python 3.7+，仅用标准库，不需要 API Key。若 Agent 运行环境不支持 shell/Python，仍可使用 SKILL.md 与 references，但不能声称执行过机器校验。

```bash
git clone https://github.com/zeno-Tse/novel-deconstruct-master.git
python3 novel-deconstruct-master/tests/run_tests.py   # 自检，应为 77 通过 / 0 失败
```

## 快速启动

```bash
S=scripts/chaishu.py
python3 "$S" prepare --src 原文.txt --out 拆文库/书名
python3 "$S" profile --out 拆文库/书名
python3 "$S" batch --out 拆文库/书名 --budget 24000
python3 "$S" status --out 拆文库/书名
cp assets/run_manifest.example.json 拆文库/书名/run_manifest.json
# 总控按任务包模板拆分任务；按 windows.json 逐章读取并保存 analysis/NNNN.json
# 再做 L2/L3、Red Team 审计与报告
python3 "$S" sample --out 拆文库/书名 --scope 1-全书章数
# 按 recheck_plan.json 完成复读，落盘至复读/analysis/
python3 "$S" recheck --out 拆文库/书名 --second 复读/analysis --scope 1-全书章数
python3 "$S" verify --out 拆文库/书名 --analysis \
  --report 拆文库/书名/拆文报告.md --scope 1-全书章数
python3 "$S" gate --out 拆文库/书名 \
  --report 拆文库/书名/拆文报告.md --scope 1-全书章数
python3 "$S" export --out 拆文库/书名 --scope 1-全书章数
```

`verify` 必须在报告最终版之后运行；报告或正文有变化就必须重跑。`verify` 与 `gate` 的范围、报告路径必须一致。

## 10 个 CLI 子命令

| 命令 | 作用 |
|---|---|
| `prepare` | 编码识别、切章、卷名识别、索引、原文与逐章 SHA-256 指纹；`--force` 会归档旧派生结果（含无 meta 的残缺目录） |
| `profile` | 逐章/全书量化体检（段长、句长、对话占比、章末落点等） |
| `batch` | 按有效字符数切窗口；**预算单位是去空白字符，不是模型 token** |
| `status` | L1 进度与缺口 |
| `sample` | 生成确定性复读抽样计划，默认约 5%，3–10 章 |
| `xcheck` | 通道 n-gram 文本重合预警；不证明认知独立 |
| `recheck` | 强制检查全部计划样本，输出一致率或 INCOMPLETE |
| `verify` | 精确引文回查，包含 claims、报告与逐章 locator；绑定范围、章节正文与 L1 文件指纹 |
| `gate` | 六道门：覆盖、证据、冲突、反空话、模板、口径 |
| `export` | 导出逐章表/片段表 CSV（utf-8-sig，Excel 可直接打开） |

## 关键可靠性设计

1. **不静默丢章**：短而非空的章节保留；切章告警必须人工抽查。
2. **版本可追溯**：记录原文 hash、逐章正文 hash 和索引 hash；`--force` 将旧派生数据移至 `_archive/`，即使目录缺 meta 也不会混入残留章节。
3. **严格证据门**：单引文 2–25 个非空白字符，必须精确命中；模糊命中不算通过。
4. **验证结果防过期**：报告 hash、章节库指纹和 scope 都与 verify 结果绑定；改报告必须重跑。
5. **字段真正校验**：硬字段类型、枚举、ratio、locator 和嵌套结构不合规均 BLOCK；确无人物变化可写原因，不逼模型编造。
6. **冲突不能藏**：`conflicts.json` 必须存在；每条 unresolved 必须在报告中披露。
7. **复读计划完整性**：固定抽样名单；少样本只报告描述性结果；首轮与第二轮文件一旦变化，旧结果失效。
8. **切分完整性**：逐章 hash 与索引 hash 绑定；不能无声篡改章节副本或沿用残缺目录。
9. **Agent 不伪装独立**：xcheck 仅查字面重合；没有真正上下文隔离就标为顺序复核。
10. **复读不只看章纲**：同时对照功能、钩子、冲突、事件因果、人物变化、实体和伏笔；一致率是稳定性代理指标，不是准确率。
11. **漂移必须披露**：局部漂移或小样本复读若未在报告明示，gate 阻断。
12. **验证成本有上界**：章节正文按章缓存；近似命中仅作诊断，长文本最多抽查 256 个候选窗口。

## 测试

在项目根目录运行：

```bash
python3 tests/run_tests.py
```

本次优化版本（v2.3）回归测试：**77 项通过，0 项失败**。测试覆盖切章与短章保留、编码处理、完整/残缺工作库的重建归档、字段门禁、引文长度/精确命中/范围、重复 Claim ID、外部来源 URL 格式、报告与 L1 hash 失效、原文 hash 漂移、冲突、复读样本完整性及版本绑定、事件/冲突/人物状态/实体/伏笔多维复读对照、漂移披露门禁、带行号 locator 回查、短文本与大小写不敏感的中英文字面重合检测、孤儿章节与空源文件阻断及 CSV 导出。

## 重要限制

- 自动验证证明的是文件、字段、定位和版本一致性，不证明“这段原文真正支持这个文学判断”。
- 读者体验通道是基于文本的预测，不是真实读者实验。
- 类型权重是分析预算先验，不是跨平台实证评分。
- 市场、收入、流量和爆款因果需要外部数据，不能只靠文本推断。
- 原文引文只保留短证据，不摘录长段落；整份报告不得替代原作阅读。

优化记录见 `OPTIMIZATION_REPORT.md`，版本变化见 `CHANGELOG.md`。方法对比与来源说明见 `references/00-pathway-comparison.md` 与 `references/08-provenance.md`。

## 许可证与来源

- 代码与文档：MIT，见 `LICENSE`。
- 方法来源：本包的脚本、references、assets 均为原创写作，未复制任何第三方仓库的代码或整段文档。方法论参考了 GitHub 上 12 个公开仓库（含 MIT / GPL-3.0 / AGPL-3.0 / 未标注许可证），逐仓库的取用方式与排除理由见 `references/08-provenance.md`；对 GPL / AGPL 仓库仅阅读公开文档提炼思路，未分发其文件。
- 本技能只做文本分析，不续写、不仿写、不复制原作专名体系与桥段顺序。使用者需自行确保所拆解文本的合法来源。
