# Aletheia · 作业2 — LangGraph 版

> AI 谘议系统（情感感知）—— 用 **LangGraph** 编排「情感识别 → 路由 → 人设回应」三阶段管线。
> 与 [作业1（openai-agents 版）](https://github.com/PhilipGuan/aletheia) 是**同一套业务逻辑、两种编排框架**的对比实现，`core/` 内核完全复用。

---

## 目录

- [项目简介](#项目简介)
- [为什么选择 LangGraph](#为什么选择-langgraph)
- [LangGraph 实现的特点与优势](#langgraph-实现的特点与优势)
- [系统架构与图结构](#系统架构与图结构)
- [目录结构](#目录结构)
- [核心实现详解](#核心实现详解)
- [依赖能力与配置](#依赖能力与配置)
- [快速开始](#快速开始)
- [运行测试](#运行测试)
- [与 V1（openai-agents 版）的对比](#与-v1openai-agents-版的对比)
- [设计决策](#设计决策)
- [后续可扩展方向](#后续可扩展方向)

---

## 项目简介

Aletheia 是一个以**真相为先**的 AI 谘议系统。用户输入一段文字，系统会：

1. **识别情感**（confession 忏悔 / pride 自豪 / neutral 中性）
2. **代码路由**（不交给 LLM，保证可复现、可单测）
3. **以对应人设回应**（Confessor 严师 / Counselor 顾问 / Aletheia 中性）

本仓库是作业2，用 **LangGraph** 重写编排层，验证同一条业务管线在不同编排框架下的实现差异。

---

## 为什么选择 LangGraph

| 考量 | 说明 |
|---|---|
| **显式的图结构** | LangGraph 把流程建模为「节点 + 边」，路由是**条件边**而非 `if-else`，流程可视化、可推理 |
| **状态传递有契约** | `TypedDict` 定义的 `PipelineState` 是节点间的唯一数据契约，每个节点只读写自己负责的字段 |
| **可观测性** | `get_graph()` 能输出拓扑图（节点、边、条件边），可直接画出来审查 |
| **可测试性** | 图结构本身可断言（节点是否存在、边是否正确），不依赖真实 LLM 就能验证流程正确性 |
| **扩展性** | 日后加多轮记忆（`Checkpointer`）、流式输出（`astream`）、人机协作（`interrupt`）只需加节点/边，不改业务内核 |
| **框架生态** | 基于 LangChain，`with_structured_output()`、`ChatOpenAI` 等组件开箱即用 |

> 本项目是教学对比，LangGraph 在这里的优势更多体现为**结构清晰、可观测、可扩展**，而非性能——单轮三节点的管线，LangGraph 和直接函数调用的运行时差异可忽略。

---

## LangGraph 实现的特点与优势

### 1. 节点即职责，状态即契约

```python
class PipelineState(TypedDict, total=False):
    text: str
    lang: Lang
    emotion: EmotionResult | None
    branch: Branch | None
    reply: str | None
    identity: str | None
```

- 每个节点（`sentiment` / `route` / `persona`）只负责往 state 里写自己那几个字段
- 不需要传一堆参数，不需要全局变量，节点间解耦

### 2. 条件边驱动路由

```python
builder.add_conditional_edges(
    "route",
    route_branch,                          # 路由函数
    {"confession": "persona", "pride": "persona", "neutral": "persona"},
)
```

- 路由逻辑是图的**一等公民**，不是藏在函数里的 `if-else`
- 三个分支都汇入同一个 `persona` 节点（差异仅在 prompt），但保留条件边是为了图语义清晰、日后可拆

### 3. 结构化输出零样板

```python
structured = ctx.sentiment_model.with_structured_output(EmotionResult)
emotion: EmotionResult = structured.invoke(messages)
```

- LangChain 的 `with_structured_output()` 自动处理 JSON schema 注入 + 解析 + 类型校验
- 比 V1 的 `Agent(output_type=EmotionResult)` 更底层、更可控

### 4. 图结构可断言

```python
g = orch.GRAPH.get_graph()
nodes = set(g.nodes.keys())
assert {"sentiment", "route", "persona"}.issubset(nodes)
```

- 不需要跑真实 LLM，就能验证「流程有没有按设计连对」
- 这在函数调用式编排里是做不到的

### 5. 模型实例注入而非全局

```python
ctx = _build_ctx()  # 构造 sentiment_model / writer_model / fallback_model
final_state = await GRAPH.ainvoke({"text": text, "lang": lang},
                                  config={"configurable": {"ctx": ctx}})
```

- 模型实例通过 `config["configurable"]` 传入节点，**可替换、可 mock**
- 测试时注入 FakeModel，离线、确定性

---

## 系统架构与图结构

```
                       ┌─────────────────────┐
                       │   用户输入 (text)    │
                       └──────────┬──────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────┐
│                    LangGraph 状态图                       │
│                                                          │
│   START                                                  │
│     │                                                    │
│     ▼                                                    │
│   ┌───────────┐   ChatOpenAI.with_structured_output      │
│   │ sentiment │ ───────────────────────────▶ state.emotion│
│   └─────┬─────┘                                          │
│         │                                                │
│         ▼                                                │
│   ┌───────────┐   core.pipeline.route() 纯函数            │
│   │   route   │ ───────────────────────────▶ state.branch │
│   └─────┬─────┘                                          │
│         │                                                │
│    ┌────┼────┐  条件边 route_branch()                    │
│    ▼    ▼    ▼                                           │
│ conf. pride neutral                                      │
│    └────┼────┘                                           │
│         ▼                                                │
│   ┌───────────┐   按 branch 选 prompt + 调用模型          │
│   │  persona  │ ───────────────────────────▶ state.reply  │
│   │  (单节点)  │   内部 try/except 切兜底模型              │
│   └─────┬─────┘                                          │
│         │                                                │
│         ▼                                                │
│        END                                               │
└──────────────────────────────────────────────────────────┘
                                  │
                                  ▼
                       ┌─────────────────────┐
                       │  CounselingResult   │
                       │  (branch/identity/  │
                       │   reply/emotion)    │
                       └─────────────────────┘
```

---

## 目录结构

```
AI-Aletheia-Philip-LangGraph/
├── app/
│   └── streamlit_app.py      # Streamlit 前端（与 V1 相同，仅 import 换为 lg_pipeline）
├── core/                      # 框架无关内核（与 V1 逐字相同，完全复用）
│   ├── __init__.py
│   ├── schema.py              # EmotionResult / Branch / CounselingResult / Lang
│   ├── prompts.py             # SentimentAnalyst / Confessor / Coach / Neutral 四段 prompt + 中英金样例
│   ├── pipeline.py            # route() 纯函数（代码路由）+ identity_for()
│   ├── config.py              # 模型配置 / 路由阈值 / from_env() 读取
│   └── llm.py                 # build_model() 封装
├── lg_pipeline/               # ← LangGraph 编排层（替换 V1 的 openai_agents/）
│   ├── __init__.py
│   └── orchestrator.py        # State 定义 + 3 节点 + 条件边 + compile + run_pipeline()
├── tests/
│   ├── test_routing.py        # 路由纯函数单测（与 V1 相同，8 项）
│   └── test_graph.py          # 图结构 + 端到端 + 兜底测试（本版新增，5 项）
├── .env.example               # 环境变量模板
├── .gitignore
├── conftest.py                # 让 tests/ 能 import core / lg_pipeline
├── requirements.txt
└── README.md
```

> **包名说明**：用 `lg_pipeline` 而非 `langgraph`，避免与第三方库 `langgraph` 同名导致 `from langgraph.graph import` 导入自己的包。

---

## 核心实现详解

### 1. 状态定义

```python
class PipelineState(TypedDict, total=False):
    text: str
    lang: Lang
    emotion: EmotionResult | None
    branch: Branch | None
    reply: str | None
    identity: str | None
```

- `total=False`：节点可以只返回自己负责的字段，LangGraph 会自动合并
- 类型全部来自 `core.schema`，内核与编排层共享类型契约

### 2. sentiment 节点（情感识别）

```python
def sentiment_node(state, config):
    ctx = config["configurable"]["ctx"]
    structured = ctx.sentiment_model.with_structured_output(EmotionResult)
    messages = [
        SystemMessage(content=sentiment_instructions()),
        HumanMessage(content=state["text"]),
    ]
    emotion = structured.invoke(messages)
    return {"emotion": emotion}
```

- 用 `with_structured_output(EmotionResult)` 让模型直接输出结构化对象
- prompt 来自 `core.prompts.sentiment_instructions()`，内核复用

### 3. route 节点（代码路由）

```python
def route_node(state):
    cfg = RouteConfig.from_env()
    branch = route(state["emotion"], cfg)  # core.pipeline.route()，纯函数
    return {"branch": branch, "identity": identity_for(branch)}
```

- **不调 LLM**，纯代码裁决，保证可复现、可单测
- 路由规则：confidence + intensity 过闸门 → 两类都高走忏悔 → 否则取分高者

### 4. persona 节点（人设回应 + 兜底）

```python
def persona_node(state, config):
    ctx = config["configurable"]["ctx"]
    branch, lang = state["branch"], state["lang"]

    # 按 branch 选 prompt
    instructions = confessor_instructions(lang) if branch is Branch.CONFESSION \
              else coach_instructions(lang) if branch is Branch.PRIDE \
              else neutral_instructions(lang)

    messages = [SystemMessage(content=instructions), HumanMessage(content=state["text"])]

    # 主模型
    try:
        return {"reply": str(ctx.writer_model.invoke(messages).content)}
    except Exception:
        pass

    # 兜底模型（qwen-plus）
    if ctx.fallback_model:
        try:
            return {"reply": str(ctx.fallback_model.invoke(messages).content)}
        except Exception:
            pass

    # 最终安全文案
    return {"reply": _SAFE_REPLY[lang]}
```

- 跨供应商兜底在**节点内部**用 `try/except` 实现，不引入额外节点
- 兜底失败返回中性安全文案，不抛异常、不崩页

### 5. 编译图与对外入口

```python
def build_graph():
    builder = StateGraph(PipelineState)
    builder.add_node("sentiment", sentiment_node)
    builder.add_node("route", route_node)
    builder.add_node("persona", persona_node)
    builder.add_edge(START, "sentiment")
    builder.add_edge("sentiment", "route")
    builder.add_conditional_edges("route", route_branch,
        {"confession": "persona", "pride": "persona", "neutral": "persona"})
    builder.add_edge("persona", END)
    return builder.compile()

GRAPH = build_graph()

async def run_pipeline(text, lang="en", history=None):
    ctx = _build_ctx()
    final_state = await GRAPH.ainvoke({"text": text, "lang": lang},
                                      config={"configurable": {"ctx": ctx}})
    return CounselingResult(branch=final_state["branch"], ...)
```

- `GRAPH` 全局编译一次，复用
- `run_pipeline()` 签名与 V1 的 `openai_agents.orchestrator.run_pipeline` **完全一致**，前端可无缝替换

---

## 依赖能力与配置

### Python 依赖

| 包 | 版本 | 用途 |
|---|---|---|
| `langgraph` | `>=1.2,<2.0` | 图编排框架（StateGraph / 条件边 / compile） |
| `langchain-core` | `>=0.3,<0.4` | 消息类型（SystemMessage / HumanMessage）、RunnableConfig |
| `langchain-openai` | `>=0.2,<0.3` | `ChatOpenAI` + `with_structured_output()` |
| `openai` | `>=1.0,<2.0` | OpenAI 兼容 SDK（DeepSeek / Qwen 走兼容端点） |
| `pydantic` | `>=2.0,<3.0` | 数据契约（EmotionResult / CounselingResult） |
| `python-dotenv` | `>=1.0` | 加载 `.env` |
| `streamlit` | `>=1.30` | 前端 |
| `pytest` | `>=8.0` | 测试 |

### 环境变量（`.env`）

```bash
# ---------- 主模型（DeepSeek，进程1 情感识别 + 进程2 人设写作）----------
DEEPSEEK_API_KEY=sk-xxxxxxxx
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1

# ---------- 兜底模型（Qwen，主模型失败时切换）----------
QWEN_API_KEY=sk-xxxxxxxx
QWEN_BASE_URL=https://dashscope-intl.aliyuncs.com/compatible-mode/v1

# ---------- 模型分工（可选，括号内为默认值）----------
ALETHEIA_SENTIMENT_PROVIDER=deepseek
ALETHEIA_SENTIMENT_MODEL=deepseek-v4-flash
ALETHEIA_WRITER_PROVIDER=deepseek
ALETHEIA_WRITER_MODEL=deepseek-chat
ALETHEIA_FALLBACK_PROVIDER=qwen
ALETHEIA_FALLBACK_MODEL=qwen-plus

# ---------- 路由阈值（可选）----------
ALETHEIA_CONFIDENCE_THRESHOLD=0.6
ALETHEIA_INTENSITY_THRESHOLD=0.4
ALETHEIA_FAMILY_THRESHOLD=0.5
```

> 所有变量都有默认值，**只填 `DEEPSEEK_API_KEY` 就能跑**（兜底模型会自动跳过）。

### 外部能力

| 能力 | 提供方 | 是否必需 | 说明 |
|---|---|---|---|
| LLM 推理 | DeepSeek（主）+ Qwen（兜底） | 必需 | 情感识别与人设写作；兜底非必需但强烈建议 |
| 无状态运行时 | Streamlit / 任意 Python 环境 | 必需 | 单轮无状态，无需数据库 |
| 配额/限流 | 无（V1 等价版不带） | — | V2 版才有，本版不涉及 |

---

## 快速开始

```bash
# 1. 克隆并进入目录
git clone <repo-url>
cd AI-Aletheia-Philip-LangGraph

# 2. 安装依赖
pip install -r requirements.txt

# 3. 配置环境变量
cp .env.example .env
# 编辑 .env，至少填入 DEEPSEEK_API_KEY

# 4. 运行前端
streamlit run app/streamlit_app.py
```

浏览器打开 `http://localhost:8501` 即可使用。

---

## 运行测试

```bash
pytest tests/ -v
```

**13 项测试全部通过**（离线、确定性，不调用真实 LLM）：

### `test_routing.py`（8 项，与 V1 相同）
- 强忏悔 → confession
- 强自豪 → pride
- 两类都高 → 忏悔优先
- 低置信度 → neutral
- 低强度 → neutral
- 并列且都不达阈值 → neutral
- 自定义阈值生效
- 身份标签正确

### `test_graph.py`（5 项，本版新增）
- 图拓扑结构正确（START → sentiment → route → persona → END，含条件边）
- pride 分支正确路由到 Counselor 人设
- 主模型失败 → 自动切兜底模型
- 无兜底 → 返回中性安全文案（不抛异常）
- `run_pipeline()` 返回完整 `CounselingResult`

---

## 与 V1（openai-agents 版）的对比

| 维度 | V1 openai-agents | V2 LangGraph（本仓库） |
|---|---|---|
| **编排框架** | `agents.Runner.run` 串联两次 | `StateGraph` 编译为图 |
| **流程表达** | 函数顺序调用 | 节点 + 边（条件边） |
| **路由实现** | `orchestrator.py` 里直接调 `route()` | 图的**条件边**驱动，一等公民 |
| **结构化输出** | `Agent(output_type=EmotionResult)` | `ChatOpenAI.with_structured_output(EmotionResult)` |
| **跨模型兜底** | `try/except` 切 qwen-plus | 同（在 `persona` 节点内部） |
| **可观测性** | 需打日志 | `get_graph()` 直接输出拓扑 |
| **可测试性** | 只能测路由纯函数 | 路由 + 图结构 + 端到端（mock LLM） |
| **状态传递** | 函数参数/返回值 | `TypedDict` state，类型契约 |
| **前端 Streamlit** | 相同 | 相同（仅 import 路径不同） |
| **`core/` 内核** | schema / prompts / pipeline / config / llm | **完全复用，逐字相同** |

---

## 设计决策

经 Grill-Me 逐轮确认（7 个问题全选 A）：

1. **V1 等价**：不搬配额/邀请码/Redis，保持最小对比，突出编排框架差异
2. **单轮无状态**：不加 `Checkpointer`、不加对话历史，与 V1 对齐
3. **非流式**：整段返回，不加 `astream`，与 V1 对齐
4. **单 persona 节点**：内部按 `state.branch` 选 prompt，不拆三个节点（差异仅在 prompt，拆开会高度重复）
5. **兜底在节点内 try/except**：不引入 fallback 节点，异常路径不污染常态图结构
6. **复用 V1 前端**：仅替换 import 路径（`openai_agents` → `lg_pipeline`），UI 不变
7. **图测试**：验证拓扑结构 + 分支路由 + 兜底 + 安全文案 + 输出结构

---

## 后续可扩展方向

本版刻意保持最小对比，以下能力可在不改动 `core/` 内核的前提下扩展：

| 方向 | 实现方式 |
|---|---|
| **多轮对话** | 加 `MemorySaver` / `SqliteSaver` 作 Checkpointer，state 加 `history` 字段 |
| **流式输出** | 用 `GRAPH.astream()` 逐 token 输出，前端 `st.write_stream` 接收 |
| **拆三个人设节点** | 把条件边目标改为 `confessor` / `coach` / `neutral` 三个独立节点 |
| **打断/人工介入** | 用 `interrupt()` 在路由后暂停，让人审核情感识别结果再继续 |
| **配额/限流** | 复用 V2 的 `core/quota.py` + Upstash Redis，在 `sentiment` 节点前加门禁节点 |
| **可视化** | `GRAPH.get_graph().draw_mermaid_png()` 导出流程图 |

---

## 许可证

本项目为课程作业，仅供学习与对比研究。
