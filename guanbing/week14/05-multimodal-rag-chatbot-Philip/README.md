# 多模态 RAG 问答（Kafka 版）· v1.0

基于 Kafka 复刻「上传 PDF → MinerU 解析 → 向量入库 → 图文混排问答」的多模态 RAG 系统，
面向第一次接触 Kafka / 中间件的同学，代码里保留了大量「Kafka 教学锚点」注释。

- 架构与决策（多轮确认版）见 [设计.md](设计.md)
- 原始作业要求见 `../week14.md`（作业2）

---

## 1. 需求对照（作业2 · v1.0）

| 需求 | 实现 | 状态 |
|---|---|---|
| **功能1** 前端上传多个 PDF → Kafka → 后端 MinerU 解析并存储 | [page_upload.py](web/page_upload.py) 多选上传 → [mq.py](core/mq.py) 投递 Kafka → [worker.py](worker.py) 消费 → [parser.py](core/parser.py) MinerU 解析 → [embedder.py](core/embedder.py) 向量化 → [store.py](core/store.py) 入 Milvus | ✅ |
| **功能2** 前端展示解析状态：待解析 / 解析中 / 解析完成 | [page_status.py](web/page_status.py) 用 `@st.fragment(run_every=3)` 每 3 秒自动刷新三态（另含「已上传 / 解析失败」） | ✅ |
| **功能3-①** 提问输出支持图文混排 | [page_chat.py](web/page_chat.py) 解析答案里的 `![](绝对路径)` 并渲染真实图片；[chunker.py](core/chunker.py) 把 chunk 内图片改写为绝对路径 | ✅ |
| **功能3-②** 支持「图 + 文」一起送 LLM | [page_chat.py](web/page_chat.py) 支持附图，[rag.py](core/rag.py) 以 base64 data-url 与检索资料一起送 `qwen3-vl-plus` | ✅ |

> 部署与选型决策（Q1–Q10，已多轮确认）见 [设计.md §3](设计.md)。

## 2. 架构总览

```
[Streamlit :8501]  ──produce──►  [Kafka KRaft :9092]  ──consume──►  [worker 进程]
  ①上传页(多 PDF)                    topic: rag-parse-task          mineru 解析(CPU/MPS)
  ②状态页(3s 轮询三态)               confluent-kafka               → chunk + Qwen embedding
  ③问答页                                                          → Milvus Lite 入库
      │  检索 + qwen3-vl-plus                                       → SQLite 更新状态
      ▼
存储：SQLite(files 状态) · Milvus Lite(data/milvus.db) · 本地FS(data/pdf|processed|chat)
```

数据流：
1. **上传**：PDF 落盘 `data/pdf/` → 写 SQLite（`uploaded`）→ 投递 Kafka → 置 `pending`。
2. **消费**：worker 取消息 → `parsing` → MinerU 解析出 `md + images` → 按标题切块 →
   Qwen `text-embedding-v4` 向量化 → 写 Milvus → `done`（失败 `failed`）→ 手动 commit offset。
3. **问答**：query 向量化 → Milvus 文→文 检索 → 拼资料 → `qwen3-vl-plus` 生成 Markdown → 前端图文混排。

## 3. 运行依赖（v1 必须满足）

### 3.1 需要常驻运行的进程

| # | 依赖 | 启动方式 | 是否必需 | 说明 |
|---|---|---|---|---|
| 1 | **Docker + Kafka 容器** | `docker compose up -d` | ✅ 必需 | KRaft 单节点 `apache/kafka:3.9.0`，端口 `9092`。上传→解析链路完全依赖它 |
| 2 | **解析 worker** | `python worker.py` | ✅ 必需 | Kafka 消费者，**必须常驻**。关掉后新 PDF 停在「待解析」 |
| 3 | **Streamlit 前端** | `streamlit run web_demo.py` | ✅ 必需 | 多页 UI，端口 `8501` |
| 4 | **MinerU CLI + 模型** | 安装即在（见下） | ✅ 必需 | worker 内以子进程方式调用 `mineru-kit`，**无需守护进程** |

> 向量库用 **Milvus Lite**（本地文件）、状态用 **SQLite**，二者都**不需要**额外服务。

### 3.2 环境与配置

| 项 | 要求 |
|---|---|
| Python | 3.12（配 `uv` 创建 `.venv`） |
| 依赖 | `uv pip install -r requirements.txt` |
| 系统依赖 | Docker Desktop（跑 Kafka）；MinerU 需本地模型（见下） |
| **`.env`** | 仓库根目录，**至少**填 `QWEN_API_KEY`（DashScope 国际站）；其余见 §5 |
| 网络 | 可访问 DashScope API（embedding + VL 问答） |
| 写权限 | 项目 `data/` 目录、`~/.mineru/models/` |

MinerU 4.x 安装与模型下载：

```bash
uv pip install -U mineru
mineru-models-download --tier basic --source modelscope   # Mac arm64 会自动带上 torch
```

## 4. 快速开始

```bash
# 1) 起 Kafka
docker compose up -d && docker compose ps

# 2) 建环境
uv venv .venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env      # 填入 QWEN_API_KEY

# 3) 验证 Kafka 闭环
python scripts/smoke_kafka.py          # 预期末行：OK：Kafka 生产/消费闭环打通

# 4) 起解析 worker（另开终端，保持运行）
source .venv/bin/activate && python worker.py

# 5) 起前端（再开终端）
source .venv/bin/activate && streamlit run web_demo.py
```

打开 http://localhost:8501 ：
- **上传文档**：选 PDF（可多选）→ 提交 → 状态变「待解析」
- **解析状态**：3 秒自动刷新，看 `待解析 → 解析中 → 解析完成`
- **多模态问答**：输入问题（可附图片）→ 图文混排答案

## 5. 配置项（根 `.env`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `KAFKA_BOOTSTRAP` | `localhost:9092` | Kafka 地址 |
| `KAFKA_TOPIC_PARSE` | `rag-parse-task` | 解析任务 topic |
| `KAFKA_GROUP_ID` | `rag-parse-worker` | 消费者组 |
| `QWEN_API_KEY` | （空） | **必填** |
| `QWEN_VL_MODEL` | `qwen3-vl-plus` | 多模态问答模型 |
| `QWEN_EMBEDDING_MODEL` | `text-embedding-v4` | 文本向量模型 |
| `MINERU_CMD` | `mineru-kit` | 解析命令（MinerU 4.x，无需守护进程） |
| `MINERU_TIER` | `basic` | 解析层级：flash / basic / standard / advanced |
| `WORKER_MAX_RETRIES` | `3` | 单条任务失败重试次数 |
| `WORKER_RETRY_BACKOFF` | `5` | 重试间隔秒数 |

## 6. 验收清单

- [ ] `docker compose ps` 显示 Kafka 容器 healthy/running
- [ ] `python scripts/smoke_kafka.py` 打印 `OK：Kafka 生产/消费闭环打通`
- [ ] 上传 1 个 PDF → 状态页自动从「待解析」流转到「解析完成」
- [ ] `python scripts/kafka_lag.py` → `lag=0`
- [ ] 问答页纯文本提问 → 返回答案
- [ ] 问答页「图 + 文」提问 → 返回答案且能引用资料图片
- [ ] `python scripts/check_milvus_lock.py` → `OK：Milvus Lite 并发回归通过`

## 7. 目录结构

```
05-multimodal-rag-chatbot-Philip/
├── docker-compose.yml        # Kafka（KRaft 单节点）
├── requirements.txt / .env.example
├── core/
│   ├── config.py             # 集中配置（读根 .env）
│   ├── db.py                 # SQLite 元信息 + 状态机
│   ├── mq.py                 # Kafka 生产者/消费者封装
│   ├── parser.py             # MinerU 解析
│   ├── chunker.py            # markdown 切块 + 图片路径改写
│   ├── embedder.py           # Qwen embedding（+ CLIP 可选）
│   ├── store.py              # Milvus Lite（短事务 + 显式释放锁）
│   └── rag.py                # 检索 + qwen3-vl-plus 问答
├── worker.py                 # 消费者主循环（离线解析）
├── web_demo.py               # Streamlit 入口（st.navigation）
├── web/{page_upload,page_status,page_chat}.py
└── scripts/{smoke_kafka,kafka_lag,check_milvus_lock}.py
```

## 8. 常见问题

- **`Cannot connect to the Docker daemon`**：Docker Desktop 未启动，先打开 Docker。
- **上传后一直「待解析」/ 状态页不更新**：先判断是「真没解析」还是「页面没刷新」——
  1. 看状态页底部「页面刷新时间」是否在跳动：**跳动即页面实时**，再对比文件「更新时间」是否变化。
  2. `python scripts/kafka_lag.py`：`lag > 0` 说明有任务无人消费 → 在另一个终端启动 `python worker.py`（需常驻）。
  3. 两者都正常仍不动，确认 worker 与 Kafka 在同一 `KAFKA_BOOTSTRAP`。
- **报 `Open local milvus failed` / `another process holds the lock`**：
  Milvus Lite 是**单进程独占**（对 `data/milvus.db` 加排他文件锁）。
  注意：`MilvusClient.close()` 只关连接、**不释放锁**，必须显式 `release_server()` 才会释放；
  本仓库已在 `core/store.py` 用「用完即关 + 显式释放 + 重试」规避（见 `设计.md` §9）。
  **改过 `core/store.py` 后必须重启 worker 和 Streamlit**，否则旧进程仍独占锁。
  自查：`python scripts/check_milvus_lock.py`。
  若需读写长连接并发，改用 Milvus 服务端（`MILVUS_URI=http://localhost:19530`）。
- **MinerU 解析很慢**：`basic` 层级在 CPU/MPS 上较慢，属正常；可调 `MINERU_TIER`（`flash` 最快，仅文本）。

## 9. 已知限制（Demo 范围）

- **Milvus Lite 单进程独占**：worker 与网页不能同时长连接，已用短事务规避；线上高并发请换 Milvus 服务端。
- **CLIP 跨模态检索未启用**：`clip_*` 向量当前写零向量占位，「文→图」检索代码已备但未接入问答；本期问答走「文→文」。
- **单机多进程**：worker 与 Streamlit 各自读同一 SQLite 文件，适合演示；多写并发应换服务型数据库。
- 运行数据落在本地文件系统（`data/`），不可横向扩展（详见 `设计.md` §10）。
