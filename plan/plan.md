# GradMotion 训练提交 Web 界面 — 规划文档

> 基于 `post-201-5/SKILL.md`（post-201.5）分析，规划一个网页图形界面，用于提交代码并在远程服务器 `10.12.201.5` 上启动/恢复训练。  
> **本文档仅做方案设计，不含实现代码。**

---

## 1. 现有 Skill 分析

### 1.1 定位与触发词

| 项 | 内容 |
| --- | --- |
| Skill 名称 | `post-201.5` |
| 核心能力 | 通过 SSH 将本地项目传输到远程服务器，激活 conda 环境，安装依赖，启动/恢复训练 |
| 典型触发 | 部署到服务器、上传代码、远程训练、ssh/rsync/scp 传输 |

### 1.2 端到端流程（8 步）

```
┌─────────────┐    ┌──────────────┐    ┌─────────────┐    ┌──────────────┐
│ 1. SSH 预检  │ → │ 2. 创建实验目录 │ → │ 3. 传输项目   │ → │ 4. 传输验证   │
│ conda/F1    │    │ exp_<时间戳>   │    │ rsync/scp   │    │ train.py    │
└─────────────┘    └──────────────┘    │ + 排除规则   │    │ + checkpoint│
                                       └─────────────┘    └──────────────┘
       ↓
┌─────────────┐    ┌──────────────┐    ┌─────────────┐    ┌──────────────┐
│ 5. pip install│ → │ 6. nohup 启动 │ → │ 7. 监控进度   │ → │ 8. play 验证  │
│ -e .        │    │ train.py     │    │ ps/log/GPU  │    │ （可选）      │
└─────────────┘    └──────────────┘    └──────────────┘    └──────────────┘
```

### 1.3 固定基础设施参数

| 参数 | 值 |
| --- | --- |
| 远程主机 | `robot@10.12.201.5:22` |
| 远程实验根目录 | `~/czy/exp1/exp_<YYYYMMDD_HHMMSS>/` |
| 本地/上传项目名 | `agibot_x1_train-runner` |
| Conda | `/home/robot/Anaconda/etc/profile.d/conda.sh` → 环境 `F1`（Python 3.8.20） |
| 默认训练命令 | `python humanoid/scripts/train.py --task=x1_dh_stand --run_name=test_20_video --resume --headless --load_run 2026-01-14_09-58-10test_20_video --checkpoint 6000` |

### 1.4 关键约束与踩坑点（必须在 Web 系统中体现）

1. **SSH 非交互**：所有命令需 `-o BatchMode=yes`，依赖本机 SSH 密钥。
2. **Conda 非交互初始化**：远程命令必须先 `source .../conda.sh` 再 `conda activate F1`。
3. **Checkpoint 路径层级**：实际路径含 `exported_data/` 层，验证逻辑不能漏这一层。
4. **传输排除规则**：必须排除 `skills/`、`czy/data/`、`*.mp4`、`.git/`、`__pycache__/` 等；scp 模式下传输后需远程清理。
5. **nohup 启动后 SSH 超时是正常现象**：不能因超时而重复启动训练（会多进程抢 GPU）。
6. **高影响操作需确认**：传输 + 训练会写远程磁盘并占用 GPU，UI 需二次确认。
7. **resume 依赖 logs/*.pt**：若用户选择恢复训练，必须确保 checkpoint 随代码一起上传。

### 1.5 Skill 与 Web 界面的映射关系

| Skill 步骤 | Web 系统职责 | 用户可见状态 |
| --- | --- | --- |
| 预检 SSH/conda | 后台自动执行 | 「连接服务器…」「验证环境…」 |
| 创建时间戳目录 | 后台自动，生成 Job ID | 显示 `exp_20260611_153045` |
| 传输项目 | 接收用户上传/选定代码后执行 | 进度条 + 已传大小 |
| 传输验证 | 后台自动 | ✅/❌ checkpoint 检查结果 |
| 安装依赖 | 后台自动 | pip 输出摘要 |
| 启动训练 | 用户确认后执行 | PID + 「训练已启动」 |
| 监控进度 | 定时轮询 | 实时日志、迭代数、GPU 占用 |
| 停止/验证 | 用户手动触发 | 停止确认 + 验证结果目录 |

---

## 2. 产品目标

### 2.1 要解决什么问题

当前通过 Cursor Agent + Skill 手动触发训练，存在以下痛点：

- 操作步骤多（8 步），需熟悉 SSH/conda 命令
- 无统一的实验记录与状态查看入口
- 容易因超时重复启动、漏传 checkpoint 等人为失误
- 非技术人员无法独立提交训练

### 2.2 核心用户故事

1. **作为研究员**，我希望在网页上传/选择训练代码，填写训练参数，一键提交到 `10.12.201.5` 开始训练。
2. **作为研究员**，我希望在网页查看当前训练进度（迭代数、reward、GPU），而不必 SSH 到服务器。
3. **作为管理员**，我希望看到历史实验列表，避免同一 GPU 上重复启动多个 train.py。
4. **作为研究员**，我希望在提交前系统检查 checkpoint 是否存在，避免白跑一趟。

### 2.3 非目标（第一版不做）

- 多服务器 / 多 GPU 调度集群
- 在线 IDE 或代码编辑
- 训练超参可视化调优
- 用户账号体系与权限分级（第一版可单机内网使用）
- 自动 play.py 验证流水线（可作为 Phase 2）

---

## 3. 系统架构

### 3.1 总体架构

```
┌──────────────────────────────────────────────────────────────┐
│                        浏览器 (Frontend)                      │
│  提交表单 │ 实验列表 │ 实时日志 │ GPU 状态 │ 停止/确认对话框    │
└────────────────────────────┬─────────────────────────────────┘
                             │ HTTP / WebSocket
┌────────────────────────────▼─────────────────────────────────┐
│                     Web Backend (API Server)                    │
│  REST API │ Job 队列 │ 状态机 │ 日志缓存 │ SSH 命令封装          │
└────────────────────────────┬─────────────────────────────────┘
                             │ subprocess / paramiko / asyncssh
┌────────────────────────────▼─────────────────────────────────┐
│              本地执行层（与 Skill 同机，持有 SSH 私钥）           │
│  rsync/scp │ ssh 远程命令 │ 上传暂存目录                          │
└────────────────────────────┬─────────────────────────────────┘
                             │ SSH (BatchMode)
┌────────────────────────────▼─────────────────────────────────┐
│              远程训练服务器 10.12.201.5                         │
│  ~/czy/exp1/exp_<ts>/agibot_x1_train-runner/                   │
│  conda F1 │ train.py │ logs/ │ GPU                             │
└──────────────────────────────────────────────────────────────┘
```

### 3.2 部署位置建议

**推荐：Web 后端运行在持有 SSH 密钥的 Windows 开发机上**（与当前 Skill 执行环境一致）。

原因：
- Skill 已验证该环境可 scp + BatchMode 免密
- 无需在远程服务器暴露额外 Web 端口
- 第一版可内网访问（如 `http://<开发机IP>:8080`）

### 3.3 代码提交方式（三选一，建议 Phase 1 先做 A）

| 方案 | 描述 | 优点 | 缺点 |
| --- | --- | --- | --- |
| **A. ZIP 上传** | 用户打包 `agibot_x1_train-runner` 上传 | 通用、与 Skill 解耦 | 大文件上传慢；需前端/后端校验结构 |
| **B. 本地路径** | 后端读取配置中的固定本地目录 | 与现有 Skill 一致、无上传 | 仅本机可用，无法远程浏览器提交 |
| **C. Git 仓库** | 填 repo URL + branch，后端 clone | 版本可追溯 | 需处理私有仓库凭据；logs/pt 仍需单独上传 |

**Phase 1 建议**：默认 **B（本地路径）** 快速验证流程；同时支持 **A（ZIP 上传）** 作为通用入口。

---

## 4. 功能模块设计

### 4.1 页面结构

```
/                          → 仪表盘（当前运行中的训练 + 快捷提交）
/jobs/new                  → 新建训练任务（提交表单）
/jobs                      → 历史实验列表
/jobs/:id                  → 单实验详情（阶段进度、日志、GPU、操作按钮）
/settings                  → 服务器/路径/默认参数配置（管理员）
```

### 4.2 新建训练表单字段

#### 代码来源

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `source_type` | radio | `local_path` / `zip_upload` / `git`（Phase 2） |
| `local_path` | text | 如 `e:\X1\real_test\exp1\agibot_x1_train-runner` |
| `zip_file` | file | `.zip`，解压后根目录须含 `humanoid/scripts/train.py` |

#### 训练参数（对应 train.py CLI）

| 字段 | 类型 | 默认值 | 必填 |
| --- | --- | --- | --- |
| `task` | select/text | `x1_dh_stand` | ✅ |
| `run_name` | text | `test_20_video` | ✅ |
| `headless` | checkbox | `true` | — |
| `resume` | checkbox | `true` | — |
| `load_run` | text | `2026-01-14_09-58-10test_20_video` | resume 时必填 |
| `checkpoint` | number | `6000` | resume 时必填 |

#### 高级选项（折叠面板）

| 字段 | 说明 |
| --- | --- |
| `remote_host` | 默认 `10.12.201.5`（一般不可改） |
| `conda_env` | 默认 `F1` |
| `exclude_patterns` | 传输排除列表（预填 Skill 默认值） |
| `skip_preflight` | 跳过预检（调试用，默认 false） |

#### 提交前校验（前端 + 后端）

- [ ] 本地/ZIP 内存在 `humanoid/scripts/train.py`
- [ ] 若 `resume=true`：存在 `logs/<task>/exported_data/<load_run>/model_<checkpoint>.pt`
- [ ] 远程当前无同 run_name 的训练进程（或提示用户确认）
- [ ] 二次确认对话框：「将向 10.12.201.5 传输约 XX MB 并启动 GPU 训练」

### 4.3 实验详情页

**阶段进度条**（对应 Skill 8 步）：

```
[✓ 预检] → [✓ 创建目录] → [● 传输中 67%] → [ ] 验证 → [ ] 安装 → [ ] 训练 → [ ] 完成
```

**实时信息卡片**：

| 卡片 | 内容 |
| --- | --- |
| 基本信息 | Job ID、时间戳目录、PID、创建时间 |
| 训练指标 | Learning iteration、Mean reward、Mean episode length（从日志 grep） |
| GPU | memory.used / total、utilization（nvidia-smi） |
| 日志 | 最近 N 行，支持自动刷新（轮询 10–15s） |
| 操作 | 停止训练、下载日志、重新检查状态 |

**健康状态指示**（来自 Skill 进度判读表）：

- 🟢 进程存活 + iteration 增长 + GPU 有占用
- 🟡 reward 长期低位 / episode length 过短
- 🔴 进程不存在 / GPU 0% / 长时间 iteration 不动

---

## 5. 后端 Job 状态机

### 5.1 状态定义

```
PENDING → PREFLIGHT → MKDIR → TRANSFERRING → VERIFYING
  → INSTALLING → STARTING → RUNNING → COMPLETED
                              ↘ FAILED
                              ↘ STOPPED (用户 kill)
```

### 5.2 各状态行为

| 状态 | 执行动作 | 超时策略 |
| --- | --- | --- |
| `PREFLIGHT` | ssh echo + conda F1 验证 | 30s，失败则 FAILED |
| `MKDIR` | mkdir exp_<ts> | 10s |
| `TRANSFERRING` | rsync（优先）或 scp + 远程 rm 排除目录 | 按文件大小，可长达数分钟 |
| `VERIFYING` | test train.py + checkpoint | 30s，CKPT_MISSING → FAILED（可配置 warn） |
| `INSTALLING` | pip install -e . | 5min |
| `STARTING` | nohup train.py | SSH 超时视为成功，记录 PID |
| `RUNNING` | 后台轮询 ps + tail log + nvidia-smi | 直到进程消失 → COMPLETED 或 FAILED |
| `STOPPED` | kill PID | — |

### 5.3 防重复启动

- 提交新 Job 前，后端查询远程是否已有 `train.py` 进程
- 若有，UI 警告并需用户显式勾选「仍要启动」
- Job 表记录 `remote_pid`，STOPPED/COMPLETED 后释放

### 5.4 数据持久化

第一版可用 **SQLite** 存 Job 元数据：

```sql
jobs (
  id, timestamp_dir, status, source_type, source_path,
  task, run_name, resume, load_run, checkpoint,
  remote_pid, created_at, updated_at, error_message
)

job_logs (
  job_id, fetched_at, log_tail, metrics_json, gpu_json
)
```

日志原文仍存远程 `train_<run_name>.log`；本地只缓存 tail 与解析后的指标。

---

## 6. API 设计草案

| Method | Path | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 服务健康 + SSH 连通性 |
| `POST` | `/api/jobs` | 创建训练 Job（multipart 含 zip 或 JSON 含 local_path） |
| `GET` | `/api/jobs` | 列表，支持 status 过滤 |
| `GET` | `/api/jobs/:id` | 详情 + 当前阶段 |
| `GET` | `/api/jobs/:id/logs` | 最新日志 tail + 指标 |
| `GET` | `/api/jobs/:id/gpu` | GPU 快照 |
| `POST` | `/api/jobs/:id/stop` | 停止训练（需确认） |
| `POST` | `/api/jobs/:id/refresh` | 手动刷新状态 |
| `GET` | `/api/config` | 默认参数（host、conda、排除规则） |

可选：`WebSocket /api/jobs/:id/stream` 推送日志（Phase 2，第一版轮询即可）。

---

## 7. 技术栈建议

### 7.1 推荐组合（务实、与 Skill 环境兼容）

| 层 | 技术 | 理由 |
| --- | --- | --- |
| Frontend | **React + Vite** 或 **Vue 3** | 组件化表单、状态管理成熟 |
| UI 库 | Ant Design / shadcn | 表格、步骤条、上传组件现成 |
| Backend | **Python FastAPI** | 与训练生态一致；易于封装 subprocess/SSH |
| SSH | **asyncssh** 或 **paramiko** + 本地 `rsync`/`scp` 子进程 | 复用 Skill 已验证命令 |
| 任务队列 | **asyncio 后台任务**（Phase 1）→ **Celery/RQ**（Phase 2） | 第一版 Job 量小，无需引入 Redis |
| 数据库 | **SQLite** | 零配置，单机够用 |
| 部署 | **uvicorn** + 内网访问 | Windows 开发机直接跑 |

### 7.2 备选：全栈 Next.js

若团队更熟悉 TypeScript，可用 Next.js API Routes + `node-ssh`；但 Windows 上调用 rsync/scp 不如 Python subprocess 与 Skill 对齐方便。

---

## 8. 安全设计

| 风险 | 对策 |
| --- | --- |
| SSH 私钥泄露 | 私钥仅存后端机器，不进仓库；Web 不提供密钥上传 |
| 未授权提交训练 | 第一版内网 + 可选简单 Token；不暴露公网 |
| 上传恶意 ZIP（路径穿越） | 解压时校验路径、禁止 `../` |
| 传输 skills/ 含凭据 | 强制应用 Skill 排除规则 + scp 后远程 rm |
| 误操作占 GPU | 提交前远程进程检查 + 二次确认 |
| 日志含敏感信息 | 日志 API 只返回 tail，不暴露完整 ~/.ssh 等 |

---

## 9. 与 Skill 的代码复用策略

建议在 `gradmotion` 仓库新增模块，**将 Skill 中的命令模板抽取为可调用函数**，避免 Web 与 Agent 两套逻辑分叉：

```
gradmotion/
├── post-201-5/
│   └── SKILL.md              # 现有 Agent 指引（保持不变）
├── plan/
│   └── plan.md               # 本文档
└── (future)
    ├── core/
    │   ├── ssh_client.py     # BatchMode SSH 封装
    │   ├── transfer.py       # rsync/scp + exclude + 远程清理
    │   ├── train_runner.py   # 预检/安装/启动/监控/停止
    │   └── config.py         # 主机、conda、默认 CLI 参数
    ├── api/                  # FastAPI routes
    └── web/                  # 前端
```

Web Backend 与 Cursor Agent 共用 `core/`，Skill 文档可改为「调用 gradmotion CLI 或 API」。

---

## 10. 分阶段实施计划

### Phase 1 — MVP（约 1–2 周）

**目标**：能从网页提交本地路径代码，走完 Skill 全流程，查看日志。

- [ ] `core/` 抽取 SSH 传输与训练启动逻辑（对照 Skill 8 步单测）
- [ ] FastAPI：`POST /jobs`、`GET /jobs/:id`、`GET /jobs/:id/logs`
- [ ] SQLite Job 状态机
- [ ] 简单前端：提交表单 + 详情页 + 15s 轮询日志
- [ ] 本地路径提交 + 二次确认
- [ ] 防重复启动检查

**验收标准**：与手动执行 Skill 等价的一次成功训练；UI 可见 iteration/reward；可停止训练。

### Phase 2 — 增强（约 1 周）

- [ ] ZIP 上传与结构/checkpoint 预校验
- [ ] 实验列表页 + 筛选/搜索
- [ ] GPU 卡片 + 健康状态颜色
- [ ] 仪表盘「当前运行中」概览
- [ ] 配置页（默认 host、本地路径、排除规则）

### Phase 3 — 可选扩展

- [ ] WebSocket 实时日志
- [ ] Git 仓库作为代码源
- [ ] play.py 验证一键触发 + 结果文件列表
- [ ] 多用户 / 审计日志
- [ ] 与 Cursor Agent 集成（HTTP 触发代替手动 Skill）

---

## 11. 待确认问题

在动手写代码前，建议与团队确认：

1. **Web 服务部署在哪台机器？** 是否就是当前已配 SSH 密钥的 Windows 开发机？
2. **代码提交主路径**：ZIP 上传 vs 固定本地目录，哪个是日常主流程？
3. **是否需要多人同时使用？** 决定是否需要认证与 Job 隔离。
4. **训练参数范围**：是否仅 `x1_dh_stand` + resume，还是需要支持从零训练（无 checkpoint）？
5. **logs/*.pt 体积**：全量上传是否可接受，还是需要「仅传代码、checkpoint 已在服务器」模式？
6. **内网访问方式**：仅 localhost 还是局域网其他同事也要访问？

---

## 12. 总结

`post-201.5` Skill 已经定义了一条**可重复、已实测**的远程训练流水线。Web 界面的本质是把这条流水线：

1. **结构化** — 表单参数 ↔ CLI 参数 ↔ Job 状态机  
2. **可视化** — 阶段进度、日志、GPU、健康指标  
3. **防呆化** — checkpoint 预检、防重复启动、高影响确认  
4. **可审计** — 实验列表与时间戳目录一一对应  

技术路径上，优先 **Python FastAPI 后端 + React/Vue 前端 + SQLite**，后端与 Skill 共用 `core` 模块，部署在持有 SSH 密钥的本机，第一版支持本地路径提交即可快速闭环。

确认上述「待确认问题」后，可进入 Phase 1 的目录结构与接口详细设计（仍可在 `plan/` 下补充 `api-spec.md`、`ui-wireframe.md`）。
