# 来源编目（可复核）

拉取日期：**2026-11-26**（star 为当日值，会变）。全部以 `git clone --depth 1` 落到本技能同级 `github_sources/`，可现场复核。

| 仓库 | ★ | 许可证 | 最近推送 | 本方案取用 | 取用方式 |
|---|---:|---|---|---|---|
| `zenstory-ai/oh-story-claudecode` | 8958 | MIT | 2026-11-24 | 量化体检指标集、阶段化+幂等续跑、BLOCK/WARN 分级、原文语感切片、"聚合只读落盘产物" | 方法论重构，未复制代码 |
| `XTmingyue/harnessNovel` | 208 | GPL-3.0 | 2026-08-23 | 仅作对照（拆书为仿写服务的思路），未取用 | 阅读后排除 |
| `xiaotiewinner/xt-webnovel-writing` | 25 | 未标注 | 2026-04-30 | 前200/500/1000字段段拆、梗四段式、泛化模板、"未检出"纪律 | 方法论重构 |
| `sanshanjianke/ai-webnovel-workflow` | 17 | MIT | 2026-05-20 | 「情绪→视角/节奏/话语模式」映射（并入 03-aggregation） | 摘录改写 |
| `XTmingyue/StoryAgent` | 8 | GPL-3.0 | 2026-07-15 | 逐章四件套字段、片段 ≤10 章、底层循环公式 | 字段设计复用，未用其管线 |
| `jackiechou1/web-novel-structre-` | 6 | 未标注 | 2026-07-19 | 稳定 ID、置信度 F/I2/I1/U/C、别名归一、冲突并列、批次增量 | **本方案证据层骨架** |
| `elecfish-yxf/novel-deconstructor` | 4 | MIT | 2026-07-11 | 六种章节分析模式的划分、system prompt 的反空话禁令 | 明确改写 |
| `wj-stup/deconstruction-analyzer` | 4 | MIT | 2026-07-07 | 11 大类权重矩阵、额外维度、交叉类型识别 | 数据重排 |
| `a546211224/novel-style-analysis-zh-skill` | 1 | 未标注 | 2026-07-23 | 文风四步链、I-A-E-R-S-Q-K 序列、感官/标点/意象三维 | 方法论重构 |
| `mouseart2025/AI-Reader-V2` | 23 | AGPL-3.0 | 2026-11-19 | 未取用（B 层桌面应用） | 阅读后排除 |
| `qQAQq-bot/Narrative-Loom` | 1 | 未标注 | 2026-03-18 | 未取用（B 层桌面应用） | 阅读后排除 |
| `T-Tenma/novel-craft` | 1 | 未标注 | 2026-11-11 | 未取用（无方法论文本） | 阅读后排除 |

## 使用边界

- **只取方法论**：本技能的 `scripts/chaishu.py`、全部 `references/`、`assets/` 均为本次原创写作，未从上述仓库复制代码或整段文档。
- **GPL/AGPL 仓库**（`StoryAgent` `harnessNovel` `AI-Reader-V2`）：仅阅读其公开文档提炼思想，未复制代码、未分发其文件，避免传染性条款问题。
- **star 数不作质量证据**：`wj-stup` 只有 4★ 但权重体系是这批里最实用的；`AI-Reader-V2` 23★ 但对"拆技法"无用。判断依据是机制，不是星数。
- 本机保留 `github_sources/` 仅为复核用，可随时删除（约 230MB）。

## 复核命令

```bash
# 重新拉 star 与最近推送
curl -s https://api.github.com/repos/zenstory-ai/oh-story-claudecode | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['stargazers_count'],d['pushed_at'],d['license']['spdx_id'])"
```
GitHub 未认证 API 限流 10 次/分钟，批量查询需 `sleep 7`。
