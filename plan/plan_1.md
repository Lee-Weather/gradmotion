# GradMotion v1 — 第一版产品实施计划书

> **版本**：v1.0 MVP  
> **对应总规划**：[plan.md](./plan.md) Phase 1  
> **依据 Skill**：[post-201-5/SKILL.md](../post-201-5/SKILL.md)  
> **目标周期**：约 10 个工作日  
> **本文档定位**：可执行的开发计划书（仍不含业务代码）

---

## 1. 版本定位

### 1.1 一句话目标

在持有 SSH 密钥的 Windows 开发机上，提供一个**内网 Web 页面**，让用户填写本地项目路径与训练参数，一键触发与 `post-201.5` Skill **等价的远程训练流程**，并在页面上查看阶段进度与训练日志。

### 1.2 v1 必须交付

| # | 能力 | 说明 |
| --- | --- | --- |
| 1 | 提交训练 | 本地路径 + 训练 CLI 参数 → 创建 Job |
| 2 | 自动流水线 | 预检 → 建目录 → scp 传输 → 验证 → pip → nohup 启动 |
| 3 | 进度可视 | 阶段步骤条 + 当前状态文字 |
| 4 | 日志查看 | 详情页轮询远程 train 日志 tail |
| 5 | 停止训练 | 用户确认后 kill 远程 PID |
| 6 | 实验列表 | 历史 Job 列表，按时间倒序 |
| 7 | 防呆 | 提交前本地 checkpoint 校验、远程重复进程警告、二次确认 |

### 1.3 v1 明确不做

- ZIP / Git 代码上传
- WebSocket 实时推送（用 HTTP 轮询）
- 用户登录与权限
- GPU 卡片与健康状态颜色（仅展示日志中的 iteration/reward 文本）
- play.py 验证流水线
- 配置页（服务器参数写死在 `config.yaml`）
- 多服务器调度
- Celery / Redis 任务队列

---

## 2. 前置假设（开发前默认成立）

| 假设 | 值 |
| --- | --- |
| 部署机器 | 已配 SSH 密钥的 Windows 开发机 |
| 访问方式 | `http://127.0.0.1:8080`（本机浏览器） |
| 代码来源 | **仅本地绝对路径**（如 `e:\X1\real_test\exp1\agibot_x1_train-runner`） |
| 远程服务器 | `robot@10.12.201.5:22` |
| 传输方式 | **scp**（Windows 无 rsync，与 Skill 回退方案一致） |
| 训练模式 | 默认 `--resume`，需本地含 checkpoint |
| 并发 | 同时仅允许 **1 个** Job 处于非终态（简化 v1 队列） |

若上述假设与实际情况不符，需在开工前调整本计划第 4 节范围。

---

## 3. 系统架构（v1 精简版）

```
浏览器
  │  GET/POST  /api/*
  ▼
FastAPI (uvicorn :8080)
  ├── routes/          REST 接口
  ├── services/job.py  Job 状态机 + asyncio 后台任务
  ├── db/              SQLite (jobs 表)
  └── 静态托管 web/dist  (Vite build)
        │
        ▼
core/  （与 Skill 对齐的可复用模块）
  ├── config.py        读 config.yaml
  ├── ssh.py           subprocess 调用 ssh/scp
  ├── pipeline.py      8 步流水线编排
  └── log_parser.py    从 tail 提取 iteration/reward
        │
        ▼ SSH BatchMode
robot@10.12.201.5
  ~/czy/exp1/exp_<ts>/agibot_x1_train-runner/
```

**v1 不做前后端分离部署**：FastAPI 同时 serve 前端静态文件，降低部署复杂度。

---

## 4. 第一版项目结构

### 4.1 完整目录树

```
gradmotion/                                 # 仓库根目录
│
├── post-201-5/                             # [已有] Agent Skill，Web 与 core 行为对齐此文件
│   └── SKILL.md
│
├── plan/                                   # [已有] 规划文档
│   ├── plan.md                             # 总体规划
│   └── plan_1.md                           # v1 实施计划（本文档）
│
├── config.yaml                             # [P1] 默认服务器/conda/训练参数
├── config.local.yaml                       # [可选] 本机覆盖，加入 .gitignore
├── pyproject.toml                          # [P1] Python 包定义与依赖
├── README.md                               # [P4] 安装、配置、使用说明
├── .gitignore
│
├── core/                                   # [P1] 训练流水线核心（与 Skill 等价，无 Web 依赖）
│   ├── __init__.py
│   ├── __main__.py                         # python -m core.pipeline 入口
│   ├── config.py                           # 加载 config.yaml → Config dataclass
│   ├── ssh.py                              # run_ssh / run_scp 封装
│   ├── validators.py                       # 本地路径、checkpoint 校验
│   ├── log_parser.py                       # 从 log tail 解析 iteration/reward
│   ├── pipeline.py                         # TrainingPipeline：8 步状态推进
│   └── cli.py                              # argparse：--dry-run / --path / --run-name 等
│
├── tests/                                  # [P1] core 单元测试
│   ├── __init__.py
│   ├── conftest.py                         # 样例 config、mock ssh fixtures
│   ├── test_config.py
│   ├── test_validators.py
│   ├── test_log_parser.py
│   └── fixtures/
│       └── sample_train.log                # 日志解析测试用片段
│
├── api/                                    # [P2] FastAPI 后端
│   ├── __init__.py
│   ├── main.py                             # app 工厂、静态文件挂载、路由注册
│   ├── models.py                           # Pydantic：CreateJobRequest、JobResponse 等
│   ├── db.py                               # SQLite 建表、Job CRUD、job_events
│   ├── deps.py                             # 全局锁、get_config、get_db
│   ├── services/
│   │   ├── __init__.py
│   │   └── job_service.py                  # 创建 Job、调度 pipeline 后台任务
│   └── routes/
│       ├── __init__.py
│       ├── health.py                       # GET /api/health
│       ├── config.py                       # GET /api/config
│       └── jobs.py                         # jobs CRUD + stop + logs
│
├── web/                                    # [P3] React 前端
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   ├── vite.config.ts                      # dev 代理 /api → :8080
│   ├── index.html
│   └── src/
│       ├── main.tsx                        # React 挂载
│       ├── App.tsx                         # BrowserRouter + 布局
│       ├── vite-env.d.ts
│       ├── api/
│       │   └── client.ts                   # fetch 封装 + TypeScript 类型
│       ├── types/
│       │   └── job.ts                      # Job、JobStatus、Metrics 类型
│       ├── pages/
│       │   ├── JobList.tsx                 # /jobs
│       │   ├── JobNew.tsx                  # /jobs/new
│       │   └── JobDetail.tsx               # /jobs/:id
│       └── components/
│           ├── AppLayout.tsx               # 顶栏 + 导航
│           ├── StepProgress.tsx            # 8 步 Steps 组件
│           ├── LogViewer.tsx               # 等宽字体日志区
│           ├── MetricsBar.tsx              # iteration / reward / ep length
│           ├── StatusTag.tsx               # status → 颜色 Tag
│           └── ConfirmDialog.tsx           # 提交/停止二次确认
│
├── data/                                   # [P2] 运行时数据，不提交 git
│   └── gradmotion.db                       # SQLite 数据库（首次启动自动创建）
│
└── scripts/
    ├── run_dev.ps1                         # [P4] Windows：并行启动 uvicorn + vite dev
    └── init_db.py                          # [P2] 可选：手动初始化/重置数据库
```

> **阶段标记**：`[P1]` 第 1 阶段 · `[P2]` 第 2 阶段 · `[P3]` 第 3 阶段 · `[P4]` 第 4 阶段

### 4.2 文件职责一览

| 路径 | 阶段 | 职责 |
| --- | --- | --- |
| `config.yaml` | P1 | 远程 host、conda、scp 清理目录、默认训练 CLI 参数、服务端口 |
| `core/config.py` | P1 | 读取 yaml，合并 `config.local.yaml`，导出 `Config` 对象 |
| `core/ssh.py` | P1 | 统一 `-o BatchMode=yes`；`run_ssh()` / `run_scp_local_to_remote()` |
| `core/validators.py` | P1 | 校验 `humanoid/scripts/train.py`、checkpoint 路径（含 `exported_data/`） |
| `core/pipeline.py` | P1 | `TrainingPipeline.run()` 驱动 preflight → running 全流程 |
| `core/log_parser.py` | P1 | `parse_metrics(log_tail)` → `{learning_iteration, mean_reward, ...}` |
| `core/cli.py` | P1 | 无 Web 时手动触发流水线，支持 `--dry-run` 只打印命令 |
| `api/main.py` | P2 | FastAPI 入口；生产模式 `mount` → `web/dist` |
| `api/db.py` | P2 | `jobs` + `job_events` 表；状态持久化 |
| `api/services/job_service.py` | P2 | Job 创建、asyncio 后台跑 pipeline、全局串行锁 |
| `api/routes/jobs.py` | P2 | 实现 §8 全部 Job 相关 REST 接口 |
| `web/src/pages/JobNew.tsx` | P3 | 表单、二次确认、409 force_start 处理 |
| `web/src/pages/JobDetail.tsx` | P3 | Steps + 15s 轮询 logs + 停止按钮 |
| `data/gradmotion.db` | P2 | Job 历史与 events，服务重启后仍可查 |

### 4.3 模块依赖关系

```
web/src ──HTTP──► api/routes ──► api/services/job_service
                                        │
                                        ▼
                                  api/db (SQLite)
                                        │
                                        ▼
                                  core/pipeline ──► core/ssh
                                        │              │
                                        ├─► core/validators
                                        └─► core/log_parser
                                        │
                                        ▼
                                  core/config ◄── config.yaml
                                        │
                                        ▼ SSH/scp
                                  robot@10.12.201.5
```

- **`core/` 不依赖 `api/`**：可单独 `python -m core.pipeline` 跑通（M1 里程碑）。
- **`api/` 依赖 `core/`**：Web 只是 Job 编排与展示的壳。
- **`web/` 仅依赖 HTTP API**：开发时 vite proxy，生产时同源静态资源。

### 4.4 分阶段创建清单

**第 1 阶段（Day 1–3）— 创建以下文件：**

```
config.yaml
pyproject.toml
.gitignore
core/__init__.py
core/__main__.py
core/config.py
core/ssh.py
core/validators.py
core/log_parser.py
core/pipeline.py
core/cli.py
tests/conftest.py
tests/test_config.py
tests/test_validators.py
tests/test_log_parser.py
tests/fixtures/sample_train.log
```

**第 2 阶段（Day 4–5）— 追加：**

```
api/__init__.py
api/main.py
api/models.py
api/db.py
api/deps.py
api/services/__init__.py
api/services/job_service.py
api/routes/__init__.py
api/routes/health.py
api/routes/config.py
api/routes/jobs.py
scripts/init_db.py
data/                          # 目录即可，db 运行时生成
```

**第 3 阶段（Day 6–8）— 追加：**

```
web/                           # vite create 后按 4.1 树补齐 pages/components
```

**第 4 阶段（Day 9–10）— 追加：**

```
README.md
scripts/run_dev.ps1
```

### 4.5 `.gitignore`（P1 一并创建）

```gitignore
# Python
__pycache__/
*.py[cod]
*.egg-info/
.venv/
venv/
dist/
build/

# 本地配置与运行时数据
config.local.yaml
data/
*.db

# 前端
web/node_modules/
web/dist/

# IDE
.idea/
.vscode/
*.swp

# 测试
.pytest_cache/
.coverage
htmlcov/
```

### 4.6 `pyproject.toml` 骨架（P1 任务 1.1）

```toml
[project]
name = "gradmotion"
version = "0.1.0"
description = "Web UI for remote training on 10.12.201.5"
requires-python = ">=3.10"
dependencies = [
    "pyyaml>=6.0",
]

[project.optional-dependencies]
api = [
    "fastapi>=0.110",
    "uvicorn[standard]>=0.27",
    "pydantic>=2.0",
]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "httpx>=0.27",
]

[project.scripts]
gradmotion-pipeline = "core.cli:main"

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["."]
include = ["core*", "api*"]
```

P1 安装：`pip install -e ".[dev]"`  
P2 起安装：`pip install -e ".[api,dev]"`

---

## 5. 配置文件设计

`config.yaml` 示例（v1 硬编码为主，文件便于改默认值）：

```yaml
remote:
  host: "10.12.201.5"
  user: "robot"
  port: 22
  exp_base: "/home/robot/czy/exp1"   # 远程实验根目录（绝对路径）
  project_name: "agibot_x1_train-runner"

conda:
  init_script: "/home/robot/Anaconda/etc/profile.d/conda.sh"
  env: "F1"

ssh:
  batch_mode: true
  strict_host_key_checking: false   # 与 Skill 首次连接行为一致

transfer:
  method: "scp"                    # v1 固定 scp
  post_clean_dirs:                 # scp 传完后远程删除
    - "skills"
    - "czy/data"

defaults:
  local_path: "e:\\X1\\real_test\\exp1\\agibot_x1_train-runner"
  task: "x1_dh_stand"
  run_name: "test_20_video"
  headless: true
  resume: true
  load_run: "2026-01-14_09-58-10test_20_video"
  checkpoint: 6000

server:
  host: "127.0.0.1"
  port: 8080
  poll_interval_sec: 15            # 前端轮询间隔
```

---

## 6. 数据库设计

### 6.1 `jobs` 表

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | TEXT PK | UUID |
| `timestamp_dir` | TEXT | 如 `exp_20260611_153045` |
| `status` | TEXT | 见 §7 状态枚举 |
| `source_path` | TEXT | 本地项目绝对路径 |
| `task` | TEXT | |
| `run_name` | TEXT | |
| `headless` | INTEGER | 0/1 |
| `resume` | INTEGER | 0/1 |
| `load_run` | TEXT | 可空 |
| `checkpoint` | INTEGER | 可空 |
| `remote_pid` | INTEGER | 启动后记录 |
| `remote_project_path` | TEXT | 完整远程项目路径 |
| `log_file` | TEXT | 远程日志文件名，如 `train_test_20_video.log` |
| `error_message` | TEXT | FAILED 时原因 |
| `created_at` | TEXT | ISO8601 |
| `updated_at` | TEXT | ISO8601 |

### 6.2 `job_events` 表（可选，v1 建议做）

记录阶段变更，便于详情页展示时间线：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | INTEGER PK | |
| `job_id` | TEXT FK | |
| `status` | TEXT | |
| `message` | TEXT | 如 "CKPT_OK"、"Successfully installed humanoid" |
| `created_at` | TEXT | |

---

## 7. Job 状态机（v1 实现细则）

### 7.1 状态枚举

```
pending → preflight → mkdir → transferring → verifying
  → installing → starting → running → completed
                                    ↘ failed
                                    ↘ stopped
```

### 7.2 各步骤实现（对照 Skill）

| 状态 | 实现要点 | 失败处理 | 超时 |
| --- | --- | --- | --- |
| `preflight` | `ssh echo connected` + `source conda.sh && conda activate F1 && python --version` | → `failed`，msg 含 stderr | 30s |
| `mkdir` | 本地生成 `exp_YYYYMMDD_HHmmss`，远程 `mkdir -p` | → `failed` | 10s |
| `transferring` | `scp -r` 到 `{exp_base}/{ts}/`；完成后 `rm -rf skills czy/data` | → `failed` | **不设硬超时**（scp 可能数分钟）；UI 显示「传输中」 |
| `verifying` | `test -f train.py` + `test -f logs/.../exported_data/.../model_N.pt` | 缺 ckpt → `failed` | 30s |
| `installing` | 远程 `pip install -e .`，捕获 tail 5 行写 event | 无 Successfully → `failed` | 300s |
| `starting` | `nohup python humanoid/scripts/train.py ... > train_{run_name}.log 2>&1 & echo PID=$!` | **SSH 超时视为成功**；随后 ssh 查 ps 确认进程 | 启动命令 120s 超时仍继续；45s 后查 ps |
| `running` | 后台 asyncio 每 15s：`ps` + `tail -n 45` 日志；进程消失 → `completed`；日志含 Traceback 且进程无 → `failed` | — | — |
| `stopped` | `kill {remote_pid}` | kill 失败提示用户 | 10s |

### 7.3 并发约束

- 全局锁：同一时刻最多 1 个 Job 处于 `pending`～`running`（不含 `running` 的监控可与其他并存，但 v1 简化为**串行执行流水线**）。
- 新 Job 若检测到远程已有 `train.py` 进程：API 返回 `409 Conflict`，body 含现有 PID；前端需勾选 `force_start=true` 才能继续。

### 7.4 Checkpoint 路径（必须与 Skill 一致）

**本地预检**（提交前）：
```
{source_path}/logs/{task}/exported_data/{load_run}/model_{checkpoint}.pt
```

**远程验证**（传输后）：
```
{remote_project_path}/logs/{task}/exported_data/{load_run}/model_{checkpoint}.pt
```

---

## 8. API 规格（v1 完整）

Base URL: `http://127.0.0.1:8080/api`

### 8.1 `GET /health`

**响应 200**
```json
{
  "status": "ok",
  "ssh_reachable": true,
  "conda_ok": true,
  "active_job_id": "uuid-or-null"
}
```

启动时或按需检测 SSH + F1（可缓存 60s）。

---

### 8.2 `GET /config`

返回 `config.yaml` 中的 `defaults` + `remote.host`（供表单预填）。

---

### 8.3 `POST /jobs`

**请求体**
```json
{
  "source_path": "e:\\X1\\real_test\\exp1\\agibot_x1_train-runner",
  "task": "x1_dh_stand",
  "run_name": "test_20_video",
  "headless": true,
  "resume": true,
  "load_run": "2026-01-14_09-58-10test_20_video",
  "checkpoint": 6000,
  "force_start": false
}
```

**校验（同步，创建 Job 前）**
1. `source_path` 存在且含 `humanoid/scripts/train.py`
2. `resume=true` 时 checkpoint 文件存在
3. 若无 `force_start` 且远程有 train.py → `409`

**响应 201**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "timestamp_dir": null,
  "created_at": "2026-06-11T10:00:00+08:00"
}
```

创建后立即 `asyncio.create_task(run_pipeline(job_id))`。

---

### 8.4 `GET /jobs`

**Query**: `status`（可选，逗号分隔）、`limit`（默认 50）

**响应 200**
```json
{
  "jobs": [
    {
      "id": "...",
      "timestamp_dir": "exp_20260611_100000",
      "status": "running",
      "run_name": "test_20_video",
      "task": "x1_dh_stand",
      "remote_pid": 12345,
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

---

### 8.5 `GET /jobs/{id}`

**响应 200**
```json
{
  "id": "...",
  "status": "running",
  "timestamp_dir": "exp_20260611_100000",
  "source_path": "...",
  "task": "x1_dh_stand",
  "run_name": "test_20_video",
  "remote_pid": 12345,
  "remote_project_path": "/home/robot/czy/exp1/exp_20260611_100000/agibot_x1_train-runner",
  "log_file": "train_test_20_video.log",
  "error_message": null,
  "events": [
    { "status": "preflight", "message": "F1_OK", "created_at": "..." },
    { "status": "verifying", "message": "CKPT_OK", "created_at": "..." }
  ],
  "metrics": {
    "learning_iteration": "142/5000",
    "mean_reward": "12.34",
    "mean_episode_length": "1288.0"
  },
  "created_at": "...",
  "updated_at": "..."
}
```

`metrics` 由最近一次 log tail 解析；无则字段为 null。

---

### 8.6 `GET /jobs/{id}/logs`

**Query**: `lines`（默认 45）

**响应 200**
```json
{
  "log_tail": "...\n",
  "fetched_at": "2026-06-11T10:05:00+08:00"
}
```

仅 `status >= starting` 时可调；否则 400。

---

### 8.7 `POST /jobs/{id}/stop`

**响应 200**（仅 `running` 或 `starting` 且已有 pid）

```json
{
  "id": "...",
  "status": "stopped",
  "remote_pid": 12345
}
```

---

### 8.8 错误码约定

| HTTP | 场景 |
| --- | --- |
| 400 | 参数校验失败、路径不存在、checkpoint 缺失 |
| 404 | Job 不存在 |
| 409 | 远程已有训练进程且未 force_start |
| 503 | SSH 不可达 |

---

## 9. 前端页面规格（v1）

### 9.1 路由

| 路径 | 页面 | 功能 |
| --- | --- | --- |
| `/` | 重定向 | → `/jobs` |
| `/jobs` | 实验列表 | 表格：时间、run_name、status、操作「查看」 |
| `/jobs/new` | 新建训练 | 表单 + 提交 |
| `/jobs/:id` | 实验详情 | 步骤条、指标、日志、停止按钮 |

### 9.2 新建训练页 `/jobs/new`

**表单区块**

1. **代码路径**（必填）
   - 单行输入，placeholder 来自 `GET /config` 的 `defaults.local_path`
   - 失焦时前端检查路径格式（非空）；完整校验交给 POST

2. **训练参数**
   - task、run_name（必填）
   - resume 开关；开启时显示 load_run、checkpoint
   - headless 开关（默认开）

3. **提交**
   - 点击「提交训练」→ 弹窗二次确认：
     > 将向 10.12.201.5 传输项目并启动 GPU 训练，是否继续？
   - 确认 → `POST /jobs` → 跳转 `/jobs/:id`

4. **409 处理**
   - 提示「远程已有训练进程」，显示勾选「仍要启动」→ 带 `force_start: true` 重试

**UI 库**：Ant Design（Form、Input、Switch、Modal、Steps 后续详情页用）

### 9.3 详情页 `/jobs/:id`

**布局**

```
┌─────────────────────────────────────────────────┐
│  Job: test_20_video    status: RUNNING    [停止] │
├─────────────────────────────────────────────────┤
│  Steps: 预检 ✓ → 传输 ✓ → 验证 ✓ → 安装 ✓ → 训练 ● │
├─────────────────────────────────────────────────┤
│  指标: iteration 142/5000 | reward 12.34 | ep 1288 │
│  PID: 12345 | 目录: exp_20260611_100000          │
├─────────────────────────────────────────────────┤
│  日志 (自动刷新 15s)                              │
│  ┌─────────────────────────────────────────────┐ │
│  │ Learning iteration 142/5000                 │ │
│  │ Mean reward: 12.34                          │ │
│  │ ...                                         │ │
│  └─────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────┘
```

**轮询逻辑**
- `status` 非终态（非 completed/failed/stopped）：每 15s 请求 `GET /jobs/{id}` + `GET /jobs/{id}/logs`
- 终态：停止轮询，日志仍可手动刷新

**停止按钮**
- 仅 `running`/`starting` 显示
- Modal 确认 → `POST /jobs/{id}/stop`

### 9.4 列表页 `/jobs`

- Ant Design Table
- 列：创建时间、run_name、task、status（Tag 颜色）、timestamp_dir、操作
- status 颜色：`running`=蓝，`completed`=绿，`failed`=红，`stopped`=灰，其他=橙
- 顶部按钮「新建训练」→ `/jobs/new`

---

## 10. `core/` 模块接口（开发契约）

便于前后端并行，先定 Python 内部 API：

### 10.1 `core/ssh.py`

```python
def run_ssh(host, user, port, command, timeout=30) -> subprocess.CompletedProcess
def run_scp_local_to_remote(local_path, remote_dest, timeout=None) -> None
```

- 统一注入 `-o BatchMode=yes`
- scp 使用 `-r -P {port}`，远程路径用绝对路径

### 10.2 `core/validators.py`

```python
def validate_project_path(path: str) -> None  # raises ValidationError
def validate_checkpoint(path, task, load_run, checkpoint) -> None
def checkpoint_rel_path(task, load_run, checkpoint) -> str
```

### 10.3 `core/pipeline.py`

```python
class TrainingPipeline:
    def __init__(self, job: Job, config: Config, on_status: Callable)
    async def run(self) -> None
    async def stop(self) -> None
    async def fetch_logs(self, lines: int = 45) -> str
    async def check_remote_training_process() -> Optional[int]
```

`on_status(job_id, status, message)` 写 DB + job_events。

### 10.4 `core/log_parser.py`

```python
def parse_metrics(log_tail: str) -> dict[str, str | None]
```

正则匹配 Skill 中的关键字：
- `Learning iteration`
- `Mean reward`
- `Mean episode length`

---

## 11. 开发任务分解

### 第 1 阶段：Core 流水线（Day 1–3）

| 任务 | 产出 | 验收 |
| --- | --- | --- |
| 1.1 项目脚手架 | 按 [§4.4 P1 清单](#44-分阶段创建清单) 创建目录与骨架文件 | `pip install -e ".[dev]"` 成功 |
| 1.2 `core/config.py` | 加载 yaml | 单元测试读取默认值 |
| 1.3 `core/ssh.py` | ssh/scp 封装 | 手动调用 preflight 命令成功 |
| 1.4 `core/validators.py` | 路径/ckpt 校验 | 对真实项目路径测试 |
| 1.5 `core/pipeline.py` | 完整 8 步（无 DB） | CLI 脚本 `python -m core.pipeline --dry-run` 或集成测试跑通一次真实训练 |
| 1.6 `core/log_parser.py` | 指标解析 | 对样例 log 片段测试 |

**里程碑 M1**：命令行可独立跑通一次与 Skill 等价的训练（不依赖 Web）。

---

### 第 2 阶段：后端 API（Day 4–5）

> 详细实施计划见 [plan_1_2.md](./plan_1_2.md)。

| 任务 | 产出 | 验收 |
| --- | --- | --- |
| 2.1 SQLite + models | `db.py`、`jobs`/`job_events` 表 | 迁移/建表脚本 |
| 2.2 Job 服务 | 创建 Job、asyncio 后台跑 pipeline | POST 后 status 逐步变化 |
| 2.3 REST routes | §8 全部接口 | curl / httpx 测试通过 |
| 2.4 并发锁 + 409 | 远程进程检测 | 模拟双提交返回 409 |
| 2.5 静态文件挂载 | 生产模式 serve `web/dist` | — |

**里程碑 M2**：用 curl 完成「创建 Job → 查状态 → 查日志 → 停止」全流程。

---

### 第 3 阶段：前端（Day 6–8）

| 任务 | 产出 | 验收 |
| --- | --- | --- |
| 3.1 Vite + React + Ant Design 脚手架 | `web/` | `npm run dev` 代理到 API |
| 3.2 `api/client.ts` | typed fetch | — |
| 3.3 JobList 页 | 列表 + 状态 Tag | 显示历史 Job |
| 3.4 JobNew 页 | 表单 + 确认 + 409 处理 | 提交后跳转详情 |
| 3.5 JobDetail 页 | Steps + 指标 + LogViewer + 轮询 | 15s 自动更新 |
| 3.6 停止训练 | Modal + stop API | 远程进程被 kill |

**里程碑 M3**：浏览器内完成端到端训练提交与监控。

---

### 第 4 阶段：联调与收尾（Day 9–10）

| 任务 | 产出 | 验收 |
| --- | --- | --- |
| 4.1 端到端实测 | 测试记录 | 与手动 Skill 结果一致（同 server、同 ckpt） |
| 4.2 异常场景 | 文档化 | 断网、ckpt 缺失、重复启动、nohup 超时均符合预期 |
| 4.3 `scripts/run_dev.ps1` | 一键启动 | 新同事按 README 可跑 |
| 4.4 README | 安装、配置、使用 | — |

**里程碑 M4（v1 发布）**：满足 §12 验收标准。

---

## 12. 验收标准（Definition of Done）

### 12.1 功能验收

- [ ] 在 `/jobs/new` 填写本地路径与默认训练参数，提交后 Job 自动走完 preflight → running
- [ ] 详情页步骤条与 Skill 8 步一致，状态正确推进
- [ ] 传输后 remote 存在 `train.py` 且 checkpoint 验证通过（events 含 CKPT_OK）
- [ ] `running` 期间日志每 15s 刷新，可见 `Learning iteration` 与 `Mean reward`
- [ ] 点击停止后远程 `train.py` 进程消失，Job 状态为 `stopped`
- [ ] 远程已有 train.py 时，未勾选 force 则拒绝提交（409）
- [ ] resume 时本地无 checkpoint 则提交失败（400），不发起传输
- [ ] nohup 启动 SSH 超时不会导致第二次启动

### 12.2 非功能验收

- [ ] 私钥不出现在代码、配置、日志 API 响应中
- [ ] scp 完成后远程 `skills/`、`czy/data/` 已删除
- [ ] 服务重启后：已完成 Job 可查询；进行中的 Job 标记为 `failed` 并注明「服务重启中断」（v1 可接受，不做断点续跑）

### 12.3 与 Skill 等价性检查表

| Skill 步骤 | v1 自动覆盖 |
| --- | --- |
| SSH BatchMode | ✅ `core/ssh.py` |
| conda source + F1 | ✅ preflight |
| 时间戳目录 | ✅ mkdir |
| scp + 远程清理 | ✅ transferring |
| CKPT 含 exported_data | ✅ verifying |
| pip install -e . | ✅ installing |
| nohup + 超时不当失败 | ✅ starting |
| ps + tail 监控 | ✅ running 轮询 |
| 停止 kill | ✅ stop API |
| play.py 验证 | ❌ v1 不做 |

---

## 13. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| scp 全量传输慢（含 logs/pt） | 用户等待久 | v1 UI 传输阶段显示 indeterminate 进度 + 提示「约 5–10 分钟」 |
| nohup 启动 SSH 超时 | 误判失败重复启动 | starting 逻辑：超时后 45s 查 ps，不以 SSH exit code 为准 |
| Windows 路径与 scp 兼容性 | 传输失败 | 统一规范为 Windows 反斜杠路径；scp 源路径加引号 |
| 服务崩溃时 Job 悬空 | 状态不准 | 启动时将 `running` 且无 pid 的 Job 标 failed；文档说明限制 |
| 仅 localhost | 同事无法访问 | v2 改 bind `0.0.0.0`；v1 README 说明 |

---

## 14. 依赖清单

### 14.1 Python（`pyproject.toml`）

```
fastapi >= 0.110
uvicorn[standard] >= 0.27
pydantic >= 2.0
pyyaml >= 6.0
aiosqlite >= 0.19        # 或 sqlite3 标准库 + 同步
httpx >= 0.27            # 测试用
pytest >= 8.0
pytest-asyncio >= 0.23
```

### 14.2 前端（`web/package.json`）

```
react, react-dom, react-router-dom
antd, @ant-design/icons
vite, typescript
```

### 14.3 系统依赖

- Windows OpenSSH（`ssh`/`scp`，Windows 10+ 自带）
- 本机 `~/.ssh` 已对 `robot@10.12.201.5` 配好密钥
- Node.js 18+、Python 3.10+（开发机）

---

## 15. 启动与开发命令（计划）

```powershell
# 后端
cd e:\gradmotion
pip install -e ".[dev]"
uvicorn api.main:app --reload --host 127.0.0.1 --port 8080

# 前端（另一终端）
cd e:\gradmotion\web
npm install
npm run dev    # 开发时代理 /api → :8080

# 生产式本地运行
cd web && npm run build
uvicorn api.main:app --host 127.0.0.1 --port 8080
# 浏览器打开 http://127.0.0.1:8080
```

---

## 16. v1 完成后的演进入口（v2 预告）

v1 稳定后，按 [plan.md](./plan.md) Phase 2 顺序扩展：

1. ZIP 上传（`source_type=zip`）
2. `GET /jobs/{id}/gpu` + 详情页 GPU 卡片
3. `/settings` 配置页
4. 绑定 `0.0.0.0` 供局域网访问
5. WebSocket 日志流

---

## 17. 总结

v1 的核心是 **「Skill 流水线代码化 + 最小 Web 壳」**，范围刻意收窄：

- **一种代码来源**（本地路径）
- **一种传输方式**（scp）
- **一套固定服务器参数**（config.yaml）
- **三个页面**（列表、新建、详情）
- **一条 Job 串行队列**

按本文 §11 的四阶段 10 日计划执行，最终以 §12 验收标准为准发布。开发时 `core/pipeline.py` 与 `post-201-5/SKILL.md` 逐步对照，确保行为不偏离已实测流程。
