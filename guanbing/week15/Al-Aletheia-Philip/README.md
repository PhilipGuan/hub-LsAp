# Aletheia — AI 谘议系统

> **作业1 · openai-agents 版**
> 一套"情感感知型谘议系统"：接收一段文字，先识别情绪（**忏悔/自责** 或 **自豪/成就感**），
> 再以一位**拒绝灌迷汤、逼你直面真相**的权威身份，给出**问责式**或**冷静献策式**的回应。

- 完整需求与决策记录见 [`PRD.md`](./PRD.md)
- 技术决策、复用范式，以及两项后续交付（编排选型 / 何时用 FastAPI+HTML）见 [`设计.md`](./设计.md)

---

## 1. 项目背景与立意

### 1.1 作业背景
> 作业1：**分别使用 `openai-agents` 与 `LangGraph` 实现同一套逻辑**。
> 本次先跑通 **openai-agents 版**；整体完成后，再启动 **LangGraph 版**（作业2，目录已预留）。

### 1.2 设计隐喻
参考天主教经典的"**向神父告解、神父对信徒劝解**"结构，但**淡化宗教色彩、保留权威感与仪式感**：

- 面对 **忏悔/自责** → 先**正面接纳**情绪 → **批评过错** → 给出**睿智发人深省的引导**。
  目的**不是**消除负罪感，而是**激励其未来不再犯**（再犯 → 再忏悔 → 再批评 → 再激励）。
- 面对 **自豪/成就感** → 先**肯定成绩** → 给出**冷静克制的判断** → **激励再接再厉**。

### 1.3 反目标（明确不做）
- ❌ 不做"心灵鸡汤"、不做"意林/文摘"式的廉价抒情。
- ❌ 不做"爹味说教"；语气锚定 **高管判断 / 投行与咨询公司** 的克制、精准、有分量。
- ❌ 不堆砌宗教用语（不出现"我的孩子""阿门"等）。

### 1.4 命名
| 项 | 取值 |
|---|---|
| 项目代号 | **Aletheia**（希腊语：真相 / 去遮蔽） |
| 面向用户角色 | **The Counselor（谘议者）** |
| 分支身份标签 | 忏悔 → `Aletheia · Confessor`；自豪 → `Aletheia · Counselor`；中性 → `Aletheia` |

---

## 2. 架构与运行流程

系统由四个逻辑部件构成（术语沿用需求里的"进程"，落地形态见 §6）：

```
用户输入(text, lang)
    │
    ▼
┌─────────────────────────────────────────────┐
│ [进程1] SentimentAnalyst                     │  deepseek-v4-flash
│   Agent(output_type=EmotionResult)           │  结构化输出
└─────────────────────────────────────────────┘
    │  EmotionResult
    ▼
┌─────────────────────────────────────────────┐
│ [代码路由] route() 阈值裁决                   │  纯函数，可单测
│   confidence≥0.6 且 intensity≥0.4 才放行     │
└─────────────────────────────────────────────┘
    │  Branch(confession | pride | neutral)
    ├─ confession ─▶ Confessor ─┐
    ├─ pride      ─▶ Coach     ─┤  deepseek-chat（兜底 qwen-plus）
    └─ neutral    ─▶ Neutral   ─┘
    │  reply
    ▼
CounselingResult ──▶ Streamlit 前端
```

**关键设计：路由由代码裁决，不由 LLM 直接决定分支** —— 保证可单测、可复现、可解释。
（本实现用"两次 `Runner.run` 串联"确定性编排。）

---

## 3. 调用的能力清单

### 3.1 Agent 框架能力（`openai-agents` / `agents`）

| 能力 | API | 本项目用途 |
|---|---|---|
| Agent 定义 | `Agent(name=..., instructions=..., model=..., output_type=...)` | 定义进程1 与三种人设 |
| 结构化输出 | `Agent(output_type=<PydanticModel>)` | 强制进程1 产出符合 `EmotionResult` 的 JSON |
| 异步执行 | `await Runner.run(agent, input)` | 运行单个 Agent，返回 `RunResult` |
| 结果解析 | `result.final_output_as(EmotionResult, raise_if_incorrect_type=True)` | 取回强类型结构化结果 |
| 非 OpenAI 供应商接入 | `OpenAIChatCompletionsModel(model, openai_client)` | 用 Chat Completions 协议对接 DeepSeek / Qwen |
| 关闭 Tracing | `set_tracing_disabled(True)` | 非官方供应商，避免 trace 外传与告警 |

> ⚠️ **SDK 事实**：本环境 openai-agents **没有** `Agent.with_fallbacks()`，
> 因此跨供应商兜底**在应用层**用 try/except 实现（见 §7）。

### 3.2 模型接入能力（`openai`）

| 能力 | API | 用途 |
|---|---|---|
| OpenAI 兼容客户端 | `AsyncOpenAI(api_key=..., base_url=...)` | 显式传参接入任意兼容端点，**不改写 `os.environ`** |

| 角色 | 主模型 | 兜底 |
|---|---|---|
| 进程1 情感识别 | `deepseek-v4-flash`（快且便宜） | — |
| 进程2 人设写作 | `deepseek-chat`（质量优先） | `qwen-plus` |

### 3.3 其他能力

| 能力 | 来源 | 用途 |
|---|---|---|
| 数据契约 / 校验 | `pydantic` | `EmotionResult` / `CounselingResult` / `Branch` |
| `.env` 加载 | `python-dotenv` | 逐级向上查找并加载 Key |
| 前端 | `streamlit` | 双语切换、对话流、折叠透明度、身份标签 |
| 测试 | `pytest` | 路由纯函数单测（离线、确定性） |

---

## 4. 数据契约

```python
class Branch(str, Enum):
    CONFESSION = "confession"   # 忏悔 / 愧疚 / 自责
    PRIDE      = "pride"        # 自豪 / 成就感
    NEUTRAL    = "neutral"      # 中性 / 无关

class EmotionResult(BaseModel):          # 进程1 的结构化输出
    primary_family: Literal["confession", "pride", "neutral"]
    sub_emotions: list[str]
    confession_score: float              # [0,1]
    pride_score: float                   # [0,1]
    intensity: float                     # [0,1] 情绪强度
    confidence: float                    # [0,1] 分类置信度
    evidence: str                        # 原文引用，不得编造
    rationale: str
    detected_lang: Literal["en", "zh", "other"]

class CounselingResult(BaseModel):       # 后端返回给前端
    branch: Branch
    identity: str                        # "Aletheia · Confessor" 等
    reply: str
    emotion: EmotionResult               # 供折叠区"透明度"展示
```

**路由规则（`core/pipeline.route()`，纯函数）**：
1. 先过闸门：`confidence ≥ 0.6` 且 `intensity ≥ 0.4`，否则 → `neutral`；
2. 两类分数都达 `family_threshold(0.5)` → `confession`（**忏悔优先**）；
3. 否则取分高者；并列且都不达阈值 → `neutral`。

> 阈值由 `.env` 覆盖；`>`/`>=` 的收敛说明见 [`设计.md`](./设计.md) §2.2。

---

## 5. Agent 框架说明（openai-agents 怎么用、为何这么用）

### 5.1 两个独立 Agent，而非一个大 Agent
- **进程1 `SentimentAnalyst`**：只做分类，绑定 `output_type=EmotionResult`，使用便宜快模型。
- **进程2 人设 Agent**：按分支取 `Confessor` / `Counselor` / `Aletheia`，共用同一套写作模型。

分开的好处：职责单一、模型可分别选型（快模型做分类、强模型做写作）、prompt 可独立迭代。

### 5.2 结构化输出而非解析自由文本
进程1 用 `Agent(output_type=EmotionResult)` 让 SDK 生成 **strict JSON schema** 并在校验失败时自动重试，
避免手写正则解析；拿到的就是可直接 `route()` 的强类型对象。

### 5.3 确定性编排
需求明确要求"**进程1 / 进程2**"的确定性串联，且要把情感结果暴露给前端。
实际做法：`Runner.run(进程1)` → 代码 `route()` → `Runner.run(进程2)`，
天然对应 LangGraph 的"节点 + 条件边"，可 1:1 迁移。

### 5.4 框架无关内核
`core/` **不 import `agents`**，只依赖 Pydantic 与 dotenv；
`openai_agents/` 仅负责"把内核接到 openai-agents"。这样 LangGraph 版可复用全部内核。

---

## 6. 目录结构

```
Week15/AI-Aletheia-Philip/
├── core/                   # 框架无关内核（两版共用）
│   ├── config.py           # .env 查找、LLMSettings、路由阈值（不改写 os.environ）
│   ├── schema.py           # EmotionResult / Branch / CounselingResult
│   ├── prompts.py          # 四段 prompt 文案（进程1 + 三种人设）+ 金样例
│   ├── llm.py              # AsyncOpenAI + OpenAIChatCompletionsModel 工厂
│   └── pipeline.py         # 纯函数：route() / identity_for()
├── openai_agents/          # 本作业的编排层
│   ├── agents.py           # SentimentAnalyst / Confessor / Coach / Neutral
│   └── orchestrator.py     # Runner.run 串联（进程1→路由→进程2）+ 应用层兜底
├── app/
│   └── streamlit_app.py    # 前端：双语开关 + 对话流 + 折叠透明度 + 身份标签
├── scripts/
│   ├── run_sentiment.py    # 分阶段 CLI：仅跑进程1
│   └── run_respond.py      # 分阶段 CLI：仅跑进程2
├── tests/
│   └── test_routing.py     # 路由纯函数单测（离线、确定性）
├── screenshots/            # 演示截图（中/英）
├── .env.example            # 环境变量模板
├── requirements.txt
├── PRD.md / 设计.md / README.md
└── langgraph/              # 作业2 将新建（共用 core/ 内核）
```

**"进程"落地形态（混合式）**：`core/` 内两阶段为**独立可单测的模块**；另提供**分阶段 CLI** 演示；
**Web 端在单进程内串联**（不做真实多进程/消息队列，避免过度工程）。

---

## 7. 异常与兜底

| 场景 | 处理 |
|---|---|
| 结构化输出非法 / 校验失败 | SDK + Pydantic 自动重试 |
| 瞬时错误（429 / 5xx） | SDK 内置 `RetryPolicy` |
| 主模型（`deepseek-chat`）失败 / 超时 | **应用层捕获** → 切 `qwen-plus` 重试 |
| 兜底模型仍失败 | 返回**中性安全文案** + 记录日志（不暴露内部错误） |
| 超范围输入（寒暄/问天气） | 归入 `neutral`：一句简短、不谄媚的回应，并轻推用户说更多 |
| 自伤 / 伤害他人倾向 | prompt 内的**安全跳出**条款：跳出人设，劝其立刻求助 |

---

## 8. 双语策略

- 前端每次请求**显式传 `lang`（`"en"` / `"zh"`）**，两个 Agent 强制输出该语言；
- Prompt **指令正文统一英文**（统一、紧凑），**金样例按目标语言成对提供**；
- UI 默认英文；仅当 `lang` 缺省时，才用输入自动识别兜底；
- UI：右上角**蓝色切换按钮**（当前英文显示"中文"，当前中文显示"ENG"）。

---

## 9. 环境准备与安装

### 9.1 环境变量
本项目**默认复用仓库根目录的 `.env`**（逐级向上查找 `DEEPSEEK_*` / `QWEN_*`），
也可在本目录放一份独立 `.env`（可从 `.env.example` 复制）：

```bash
cp .env.example .env
# 填入 DEEPSEEK_API_KEY / QWEN_API_KEY
```

| 变量 | 说明 | 默认 |
|---|---|---|
| `DEEPSEEK_API_KEY` / `QWEN_API_KEY` | 必填 | — |
| `ALETHEIA_SENTIMENT_MODEL` | 进程1 模型 | `deepseek-v4-flash` |
| `ALETHEIA_WRITER_MODEL` | 进程2 模型 | `deepseek-chat` |
| `ALETHEIA_FALLBACK_PROVIDER` | 兜底供应商 | 未配置则不启用 |
| `ALETHEIA_CONFIDENCE_THRESHOLD` / `ALETHEIA_INTENSITY_THRESHOLD` | 路由闸门 | `0.6` / `0.4` |

> 🔒 API Key 仅经 `.env` 读取，代码中**不硬编码**，也**不改写 `os.environ`**。

### 9.2 安装

```bash
# 在仓库根目录（已含 .venv）：
python -m venv .venv && source .venv/bin/activate
pip install -r Week15/AI-Aletheia-Philip/requirements.txt
```

---

## 10. 运行

### 10.1 Web 前端（推荐）

```bash
cd Week15/AI-Aletheia-Philip
streamlit run app/streamlit_app.py
```

- 顶部身份标签随分支变化（`Aletheia · Confessor` / `Aletheia · Counselor` / `Aletheia`）；
- 右上角蓝色按钮切换 **EN / 中文**，输出语言跟随切换；
- 每条回复下方可展开**折叠区**，查看情感识别结果（family / 分数 / evidence / 理由）。

### 10.2 分阶段 CLI

```bash
# 仅跑进程1：打印 EmotionResult
python scripts/run_sentiment.py "我上周为赶进度偷偷删了个测试用例，评审时也没说。"

# 仅跑进程2：分支由 --branch 显式给定，打印人设回复
python scripts/run_respond.py "我上周为赶进度偷偷删了个测试用例。" --branch confession --lang zh
python scripts/run_respond.py "I shipped three features this week." --branch pride --lang en
```

### 10.3 端到端脚本

```bash
python -c "
import asyncio
from openai_agents.orchestrator import run_pipeline
r = asyncio.run(run_pipeline('我这季度把付费转化率从 8% 拉到 11%。', 'zh'))
print(r.identity); print(r.reply)
"
```

---

## 11. 测试

```bash
cd Week15/AI-Aletheia-Philip
python -m pytest tests/ -v
```

8 个路由纯函数单测（离线、毫秒级、不调用真实 LLM）：强忏悔 / 强自豪 / 双过阈值-忏悔优先 /
低置信度 / 低强度 / 并列低阈值 / 自定义阈值 / 身份标签。

**手工验收清单**（细节见 [`PRD.md`](./PRD.md) §14.2）：
- [ ] 明显忏悔文本（中/英）→ Confessor，含"接纳+批评+引导"
- [ ] 明显自豪文本（中/英）→ Coach，含"肯定+冷静判断+再接再厉"
- [ ] 同时含两类 → Confessor（忏悔优先）
- [ ] 寒暄输入 → neutral，极简且轻推分享
- [ ] EN/ZH 切换后输出语言正确跟随；折叠区展示情感结果；身份标签随分支变化
- [ ] 主模型不可用时兜底到 `qwen-plus`；皆不可用时有中性安全文案
- [ ] 无任何 Key / 本地路径泄露

---

## 12. 作业2（LangGraph 版）预留

同一套 `core/` 内核将直接复用，仅替换编排层：

| 本实现（openai-agents） | LangGraph |
|---|---|
| `analyze()`（进程1） | 节点 `sentiment` |
| `route()` | 条件边 `add_conditional_edges` |
| Confessor / Coach / Neutral | 三个节点 |
| `run_pipeline()` | `graph.compile().ainvoke()` |

详见 [`设计.md`](./设计.md) §3 的映射表。
