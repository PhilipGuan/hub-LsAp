# PRD — Aletheia（AI 谘议系统）

> 版本：v1.0（作业1 · openai-agents 实现）
> 落盘位置：`Week15/AI-Aletheia-Philip/`
> 本文档由"三轮 Grill-Me 需求对齐"收敛而成，所有决策均已与需求方确认。

---

## 1. 项目概述

### 1.1 一句话定义
Aletheia 是一个**情感感知型谘议系统**：接收用户的一段文字，先识别其情绪（**忏悔/自责** 或 **自豪/成就感**），再以一位"**拒绝灌迷汤、逼你直面真相**"的睿智权威身份，给出**问责式**或**冷静献策式**的回应。

### 1.2 设计隐喻
参考天主教"向神父告解、神父劝解"的经典结构，但**淡化宗教色彩、保留其权威感与仪式感**：
- 面对**忏悔/自责**：先**正面接纳**情绪 → **批评过错** → 给出**睿智发人深省的引导**，目的不是消除负罪感，而是**激励其未来不再犯**（再犯 → 再忏悔 → 再批评 → 再激励）。
- 面对**自豪/成就感**：先**肯定成绩** → 给出**冷静克制的判断** → **激励再接再厉**。

### 1.3 反目标（明确不做）
- 不做"心灵鸡汤"、不做"意林/文摘"式的廉价抒情。
- 不做"爹味说教"；语气锚定**高管判断 / 投行与咨询公司**的克制、精准、有分量。
- 不堆砌宗教用语（不出现"我的孩子""阿门"等）。

### 1.4 作业背景
作业1：分别用 **openai-agents** 与 **LangGraph** 实现同一套逻辑。**本 PRD 仅覆盖 openai-agents 版**；LangGraph 版为后续作业，本仓库将预留目录与共享内核。

---

## 2. 命名与定位

| 项 | 取值 |
|---|---|
| 项目代号 | **Aletheia**（希腊语：真相 / 去遮蔽） |
| 面向用户角色名 | **The Counselor（谘议者）** |
| 分支身份标签 | 忏悔分支 → `Aletheia · Confessor`；自豪分支 → `Aletheia · Counselor`；中性 → `Aletheia` |
| 双语 | 中英双语，UI 可切换，输出语言跟随切换 |

---

## 3. 目标用户与使用场景

- **用户**：希望获得"高标准反馈"的个人（自我复盘、职业成长、创业者/管理者）。
- **场景**：用户在输入框写下当天的**懊悔之事**或**得意之事**，获得一段**有分量、不打太极**的回应。

---

## 4. 功能需求

系统由四个逻辑部件构成（术语沿用需求中的"进程"，落地形态见 §4.5）：

### 4.1 进程1 — 情感识别
- 输入：用户文本 + 目标输出语言。
- 输出：结构化情感结果 [`EmotionResult`](#62-emotionresult-schema)。
- 识别重点：**忏悔/愧疚/自责** 与 **自豪/成就感** 两类；其余归 **中性**。
- 实现：**纯 LLM 结构化输出**（单次 `deepseek-v4-flash` 调用，`output_type=EmotionResult`）；**不使用规则前置**。

### 4.2 进程2 — 人设回应
- 输入：用户文本 + 情感结果 + 目标输出语言（+ 可选历史）。
- 路由（**由代码按阈值裁决**，不由 LLM 直接决定分支）：
  - `confession` 分支 → **Confessor Agent**
  - `pride` 分支 → **Coach Agent**
  - `neutral` 分支 → **Neutral 处理**（极简、不谄媚、轻推用户说更多）
- `confession` 与 `pride` **同时过阈值**时 → **忏悔优先**（先问责、后肯定）。

### 4.3 后端进程 — 编排
- 串联进程1 → 路由 → 进程2。
- **确定性编排**：`Runner.run(情感Agent)` → 读取结构化结果 → 代码路由 → `Runner.run(人设Agent)`。

### 4.4 前端进程 — 用户输入
- 单输入框 + 对话流展示；EN/ZH 切换；顶部身份标签；情感结果折叠可见。

### 4.5 "进程"落地形态（决策：混合式）
- `core/` 内两阶段为**独立、可单测的纯函数/模块**；
- 额外提供**分阶段 CLI**（`scripts/run_sentiment.py` 仅跑进程1、`scripts/run_respond.py` 仅跑进程2）用于演示与验证；
- **Web 端在单进程内串联**（不做真实多进程/消息队列，避免过度工程）。

---

## 5. 情感分类体系与路由规则

### 5.1 三分类体系
| 家族 | 含义 | 典型子情绪 |
|---|---|---|
| `confession` | 忏悔 / 愧疚 / 自责 | guilt, remorse, self-blame, shame, regret |
| `pride` | 自豪 / 成就感 | pride, accomplishment, satisfaction, confidence |
| `neutral` | 中性 / 无关 | 寒暄、问天气、无明显情绪 |

### 5.2 路由规则（确定性，由代码执行）
```
confession_score, pride_score, confidence, intensity = 情感结果
触发 confession ⇔ confidence ≥ 0.6 且 intensity ≥ 0.4 且 confession_score > pride_score
触发 pride      ⇔ confidence ≥ 0.6 且 intensity ≥ 0.4 且 pride_score ≥ confession_score
两者同时满足    ⇒ 忏悔优先（confession）
两者都不满足    ⇒ neutral
```
- 阈值置于 `core/config.py`，可用 `.env` 覆盖。
- LLM 只产出分数与标签；**分支判定完全由代码完成**，保证可单测、可复现。

---

## 6. 数据契约

### 6.1 路由结果
```python
class Branch(str, Enum):
    CONFESSION = "confession"
    PRIDE = "pride"
    NEUTRAL = "neutral"
```

### 6.2 EmotionResult schema
```python
class EmotionResult(BaseModel):
    primary_family: Literal["confession", "pride", "neutral"]
    sub_emotions: list[str]          # 如 ["guilt", "remorse"] / ["pride", "accomplishment"]
    confession_score: float          # 0–1
    pride_score: float               # 0–1
    intensity: float                 # 0–1 情绪强度
    confidence: float                # 0–1 分类置信度
    evidence: str                    # 原文引用 / 关键短语
    rationale: str                   # 一句话理由
    detected_lang: Literal["en", "zh", "other"]
```

### 6.3 给前端的最终结果
```python
class CounselingResult(BaseModel):
    branch: Branch
    identity: str                    # "Aletheia · Confessor" 等
    reply: str                       # 人设回复正文
    emotion: EmotionResult           # 供折叠区"透明度"展示
```

---

## 7. 双语策略

- 前端每次请求**显式传 `lang`（`"en"` / `"zh"`）**（契合"显式传参、不污染全局"偏好）。
- 两个 Agent 的 instructions 均接收目标语言，**强制输出为该语言**。
- 仅当 `lang` 缺省时，才用输入自动识别作兜底。
- UI：默认**英文**；右上角**蓝色底色的切换按钮**（当前英文则显示"中文"，当前中文则显示"ENG"）。

---

## 8. 异常与兜底

| 场景 | 处理 |
|---|---|
| 结构化输出非法 / 校验失败 | 依赖 SDK + Pydantic 校验自动重试 |
| 瞬时错误（429/5xx） | 依赖 SDK 内置 `RetryPolicy` 重试 |
| 主模型（`deepseek-chat`）失败/超时 | **应用层捕获** → 切换 `qwen-plus` 重试 |
| 兜底模型仍失败 | 返回**中性安全文案** + 记录日志（不暴露内部错误） |
| 超范围输入（寒暄/问天气） | 归入 `neutral`：一句简短、不谄媚的回应，并**轻推用户说更多** |

> 注：本环境 openai-agents **无** `Agent.with_fallbacks()`，跨供应商兜底须在应用层实现。

---

## 9. 人设回应的结构契约

- **内部要求覆盖三段语义**：
  - Confessor：`接纳 → 批评 → 引导`
  - Coach：`肯定 → 冷静判断 → 再接再厉`
- **输出为连贯自然段**，**不打小标题**；UI **不做硬分段**。
- 目的达成点：斥责有据、引导有力、**促使其未来不再犯**，而非单纯安抚。

> prompt **最终文案**由**单独一轮 Grill-Me** 定稿。PRD 只固定其结构、约束与占位（见 §11）。

---

## 10. 技术架构

### 10.1 技术栈
| 层 | 选型 |
|---|---|
| Agent 框架 | openai-agents（`agents`） |
| 模型接入 | `AsyncOpenAI`（自定义 base_url）+ `OpenAIChatCompletionsModel` |
| 结构化输出 | Pydantic + `Agent(output_type=...)` |
| 前端 | Streamlit |
| 配置 | 根目录 `.env`，`DEEPSEEK_*` / `QWEN_*` 命名空间 |
| 测试 | pytest（路由纯函数，离线、确定性） |

### 10.2 模型选型
| 角色 | 主模型 | 兜底 |
|---|---|---|
| 情感识别（进程1） | `deepseek-v4-flash` | — |
| 人设写作（进程2） | `deepseek-chat` | `qwen-plus` |

### 10.3 编排流程
```
用户输入(text, lang)
    │
    ▼
[进程1] SentimentAnalyst  ──Runner.run──▶  EmotionResult
    │
    ▼
[代码路由] 阈值裁决 ──▶ Branch(confession | pride | neutral)
    │
    ├─ confession ─▶ ConfessorAgent ─┐
    ├─ pride      ─▶ CoachAgent     ─┤─▶ reply
    └─ neutral    ─▶ Neutral 处理    ─┘
    │
    ▼
CounselingResult ──▶ Streamlit 前端
```

### 10.4 仓库结构
```
Week15/AI-Aletheia-Philip/
├── .env.example            # 复用根 .env 的 DEEPSEEK_*/QWEN_* 命名
├── requirements.txt
├── README.md
├── 设计.md
├── PRD.md                  # 本文档
├── core/                   # 框架无关内核
│   ├── config.py           # 产出 LLMSettings，不改写 os.environ
│   ├── schema.py           # EmotionResult / Branch / CounselingResult
│   ├── prompts.py          # prompt 结构骨架（文案待专门 Grill）
│   ├── llm.py              # AsyncOpenAI + OpenAIChatCompletionsModel 工厂
│   └── pipeline.py         # 纯函数：route() / run_pipeline(text, lang, history=None)
├── openai_agents/
│   ├── agents.py           # SentimentAnalyst / Confessor / Coach / Neutral
│   └── orchestrator.py     # Runner.run 串联（进程1→进程2）
├── app/
│   └── streamlit_app.py    # 前端（用户输入）
├── scripts/
│   ├── run_sentiment.py    # 分阶段 CLI：仅跑进程1
│   └── run_respond.py      # 分阶段 CLI：仅跑进程2
├── tests/
│   ├── test_routing.py     # 路由纯函数单测（Fake EmotionResult）
│   └── eval_cases.json     # 预留：JSON 评测集（暂不启用）
└── langgraph/              # 预留（作业2）
```

### 10.5 核心函数签名（框架无关）
```python
def route(emotion: EmotionResult, cfg: RouteConfig) -> Branch: ...
async def run_pipeline(text: str, lang: str, history: list | None = None) -> CounselingResult: ...
```
- MVP 为**单轮、无状态**；`history` 参数预留，便于日后加多轮而不返工。

---

## 11. Prompt 架构（结构占位，文案待定）

> ⚠️ 本节只定义**结构与约束**；**最终文案**由单独一轮 Grill-Me 产出后回填。

### 11.1 SentimentAnalyst（进程1）
- 角色：冷静、精确的情感分类器。
- 契约：只输出符合 `EmotionResult` 的 JSON；不得编造证据；`evidence` 必须取自原文。
- 判定准则：区分"隐晦的骄傲"与"真诚的自豪"；识别反讽与否定。

### 11.2 Confessor（忏悔分支）
- 语气锚点：睿智、权威、克制；**去宗教化**。
- 结构：接纳 → 批评 → 引导（连贯散文）。
- 禁止：心灵鸡汤、爹味说教、廉价安慰。

### 11.3 Coach（自豪分支）
- 语气锚点：高管判断 / 投行与咨询风格；冷静、精准、有分量。
- 结构：肯定 → 冷静判断 → 再接再厉（连贯散文）。
- 禁止：无脑吹捧、空洞鼓励。

### 11.4 Neutral
- 极简、不谄媚；轻推用户分享"成就或懊悔"。

---

## 12. UI / UX 规范

- 框架：Streamlit 单文件。
- 布局：顶部身份标签（`Aletheia · Confessor` 等）+ 右上角 **EN/ZH 蓝色切换按钮**。
- 交互：单输入框 + **对话流**（前端保留多条历史，后端仍单轮）。
- 透明度：主区只显示人设回复；**折叠区**可展开查看 `EmotionResult`（family / 分数 / evidence）。
- 视觉：**低饱和度**、克制的配色；非选中项调暗以突出选中项。

---

## 13. 非功能需求

- **安全**：API Key 仅经 `.env` 读取，严禁硬编码；产出的日志/输出对 Key 与本地绝对路径**脱敏**（参照既有 `redact()` 范式）。
- **可复现**：路由与配置为确定逻辑；模型调用集中在 `core/llm.py`。
- **可观测**：每次交互可记录 branch / 分数 / 命中模型（本地日志，便于复盘）。
- **依赖隔离**：所有模型配置经 `core/config.py` 产出 `LLMSettings`，**不污染 `os.environ`**。

---

## 14. 测试与验收

### 14.1 自动化测试（MVP 范围）
- `tests/test_routing.py`：对 `route()` 做纯函数单测（构造 `EmotionResult`，验证 confession / pride / neutral / 双过阈值-忏悔优先）。
- 毫秒级、离线、确定性，不调用真实 LLM。

### 14.2 手工验收清单（可勾选）
- [ ] 输入明显的忏悔文本（中/英）→ 走 Confessor，回复含"接纳+批评+引导"。
- [ ] 输入明显的自豪文本（中/英）→ 走 Coach，回复含"肯定+冷静判断+再接再厉"。
- [ ] 同时含忏悔与自豪 → 走 Confessor（忏悔优先）。
- [ ] 中性/寒暄输入 → neutral，回复极简且轻推分享。
- [ ] EN/ZH 切换后，输出语言正确跟随。
- [ ] 折叠区能正确显示情感识别结果（family / 分数 / evidence）。
- [ ] 主模型不可用时能兜底到 `qwen-plus`；两者皆不可用时有中性安全文案。
- [ ] 顶部身份标签随分支变化。
- [ ] 无任何 Key / 本地路径泄露；`data/` 等无脏状态残留。

### 14.3 分阶段 CLI 验收
- `python scripts/run_sentiment.py "<text>"` → 仅打印 `EmotionResult`。
- `python scripts/run_respond.py "<text>"` → 仅打印 `CounselingResult.reply`。

---

## 15. 交付物

- 代码仓库：`Week15/AI-Aletheia-Philip/`（见 §10.4）。
- 文档：`README.md`（运行指南）+ `设计.md`（技术决策与复用范式）+ 本 `PRD.md`。
- 测试：路由单测；预留 `tests/eval_cases.json`。
- 演示：Streamlit 前端截图（中/英各一组）。

---

## 16. 里程碑（Gate）

| Gate | 内容 | 状态 |
|---|---|---|
| G0 | 需求对齐（本轮 Grill-Me） | ✅ |
| G1 | PRD 产出 | ✅（本文档） |
| G2 | Prompt 文案定稿（单独一轮 Grill-Me） | ✅ |
| G3 | 工程骨架：`core/` + `config` + `llm` + `schema` | ✅ |
| G4 | 进程1：情感识别 Agent + 结构化输出 | ✅ |
| G5 | 路由 + 进程2：Confessor / Coach / Neutral | ✅ |
| G6 | Streamlit 前端（双语 + 折叠透明度 + 身份标签） | ✅ |
| G7 | 测试 / README / 设计.md / 截图 | ✅ |
| G8 | LangGraph 版（作业2） | ⬜ |

---

## 17. 范围外与后续

- **作业2**：LangGraph 版（同内核、图编排；节点 = 进程1 / 路由条件边 / 进程2）。
- **PRD 完成后交付**：`设计.md` 附录——"Handoff 交接 vs Agents-as-tools 的使用场景与 pros/cons（Agent 开发视角）"。
- **项目复盘时交付**："何时更适合 FastAPI + HTML 而非 Streamlit"。
- **暂不做**：真实多进程/消息队列、多轮持久化记忆、跨模态、线上部署。

---

## 18. 决策记录（源自三轮对齐）

| # | 决策 | 结论 |
|---|---|---|
| Q1 | 项目代号 | Aletheia；角色 The Counselor |
| Q2 | 分类体系 | 三分类；混合时忏悔优先；中性兜底 |
| Q3/R2-Q1 | 识别机制 | **纯 LLM 结构化输出**（不做规则前置） |
| Q4 | 架构映射 | 确定性编排（非 Handoff） |
| Q5 | 双语 | 显式 `lang` 传参，强制输出语言 |
| Q6 | 前端 | Streamlit |
| Q7 | 模型 | 进程1=flash；进程2=deepseek-chat，兜底 qwen-plus |
| Q8 | 对话 | 单轮无状态，预留 `history` |
| Q9/R2-Q2 | 进程形态 | 混合式（函数 + 分阶段 CLI + 单进程 Web） |
| R2-Q3 | Agent 数量 | 两个独立 Agent（Confessor / Coach）+ Neutral |
| R2-Q4 | 路由归属 | 代码裁决；阈值 confidence≥0.6 / intensity≥0.4 |
| R2-Q5 | 兜底 | 切 qwen-plus → 中性安全文案；投机中立 |
| R2-Q6 | UI | 折叠透明度 + 对话流 + 身份标签 + 双语按钮 + 低饱和 |
| R3-Q1 | schema | 见 §6.2 |
| R3-Q2 | 回复契约 | 三段语义 + 连贯散文（不打小标题） |
| R3-Q3 | 身份标签 | 分身份（Confessor / Counselor） |
| R3-Q4 | 仓库结构 | 见 §10.4 |
| R3-Q5 | 测试 | 仅路由单测 + 预留评测集 |
| R3-Q6 | 流程 | 对齐 → PRD → prompt Grill → 开发 |
