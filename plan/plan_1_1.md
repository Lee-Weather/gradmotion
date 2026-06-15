# GradMotion v1 阶段一 — Core 流水线详细计划

> **文档**：plan_1_1.md  
> **上级计划**：[plan_1.md](./plan_1.md) §11 第 1 阶段  
> **依据 Skill**：[post-201-5/SKILL.md](../post-201-5/SKILL.md)  
> **周期**：3 个工作日（Day 1–3）  
> **里程碑 M1**：命令行 `gradmotion-pipeline` 可独立跑通与 Skill 等价的远程训练全流程（不依赖 Web / API / SQLite）

---

## 1. 阶段目标与边界

### 1.1 本阶段交付物

| 交付物 | 说明 |
| --- | --- |
| `core/` 包 | 配置加载、SSH/SCP、校验、流水线编排、日志解析、CLI |
| `config.yaml` | 远程服务器与默认训练参数 |
| `tests/` | 单元测试 + mock 集成测试 + 测试 fixtures |
| CLI 入口 | `python -m core.pipeline` 或 `gradmotion-pipeline` |

### 1.2 本阶段不做

- FastAPI / SQLite / Job 持久化（阶段二）
- React 前端（阶段三）
- ZIP 上传、Git clone
- rsync（Windows 环境固定 scp + 远程清理）
- `play.py` 验证步骤（Skill 第 8 步，v1 Web 也不做）

### 1.3 M1 验收一句话

在 Windows 开发机执行：

```powershell
cd e:\gradmotion
gradmotion-pipeline run --path "e:\X1\real_test\exp1\agibot_x1_train-runner"
```

流水线自动完成：预检 → 建目录 → scp → 验证 → pip → nohup 启动；约 45s 后 CLI 输出远程 PID 与日志 tail 中含 `Learning iteration`；执行 `gradmotion-pipeline stop` 可 kill 远程 train.py。

---

## 2. 开工前检查清单

在写第一行业务代码前，确认以下条件（不满足则先解决，否则阶段一无法 E2E 验收）：

| # | 检查项 | 验证命令 | 预期 |
| --- | --- | --- | --- |
| 1 | Python ≥ 3.10 | `python --version` | 3.10+ |
| 2 | OpenSSH 可用 | `ssh -V` | 有版本输出 |
| 3 | 网络可达 | `Test-NetConnection 10.12.201.5 -Port 22` | TcpTestSucceeded = True |
| 4 | SSH 密钥免密 | 见 §12.1 预检命令 | `connected` + `F1_OK` |
| 5 | 本地训练项目存在 | `Test-Path "e:\...\agibot_x1_train-runner\humanoid\scripts\train.py"` | True |
| 6 | 本地 checkpoint 存在 | 见 §7.2 `checkpoint_rel_path` | 文件存在 |
| 7 | 远程无多余 train.py | 见 §12.4 | 无进程或已知可 kill |

**本地路径**：在 `config.local.yaml`（不进 git）中覆盖 `defaults.local_path`，避免硬编码到代码里。

---

## 3. 日程安排（Day 1–3）

### Day 1：脚手架 + 配置 + SSH 层

| 时段 | 任务 ID | 内容 | 当日完成标志 |
| --- | --- | --- | --- |
| 上午 | 1.1 | 创建 [§4.4 P1 文件清单](./plan_1.md#44-分阶段创建清单)；`pyproject.toml`、`.gitignore` | `pip install -e ".[dev]"` 成功 |
| 上午 | 1.2 | 实现 `core/config.py` + `config.yaml` | `pytest tests/test_config.py` 全绿 |
| 下午 | 1.3a | 实现 `core/ssh.py` 基础：`run_ssh` | §12.1 手动预检通过 |
| 下午 | 1.3b | 实现 `run_scp_local_to_remote` | §12.2 scp 小目录测试通过 |

### Day 2：校验 + 日志解析 + Pipeline 骨架

| 时段 | 任务 ID | 内容 | 当日完成标志 |
| --- | --- | --- | --- |
| 上午 | 1.4 | `core/validators.py` 全套 | `pytest tests/test_validators.py` 全绿 |
| 上午 | 1.6 | `core/log_parser.py` + `fixtures/sample_train.log` | `pytest tests/test_log_parser.py` 全绿 |
| 下午 | 1.5a | `pipeline.py`：状态枚举、`PipelineContext`、命令构建函数 | `--dry-run` 打印 8 步命令 |
| 下午 | 1.5b | `pipeline.py`：实现 preflight / mkdir / verify（不含 scp） | mock ssh 测试通过 |

### Day 3：Pipeline 完整 + CLI + E2E

| 时段 | 任务 ID | 内容 | 当日完成标志 |
| --- | --- | --- | --- |
| 上午 | 1.5c | transferring / installing / starting / running / stop | mock 集成测试全绿 |
| 下午 | 1.5d | `core/cli.py` + `__main__.py` | `gradmotion-pipeline --help` 可用 |
| 下午 | E2E | 真实服务器端到端（§13） | M1 验收清单 §14 全勾 |

---

## 4. 模块详细设计

### 4.1 `core/config.py`

#### 4.1.1 数据结构

```python
@dataclass(frozen=True)
class RemoteConfig:
    host: str          # "10.12.201.5"
    user: str          # "robot"
    port: int          # 22
    exp_base: str      # "/home/robot/czy/exp1"  绝对路径
    project_name: str  # "agibot_x1_train-runner"

@dataclass(frozen=True)
class CondaConfig:
    init_script: str   # "/home/robot/Anaconda/etc/profile.d/conda.sh"
    env: str           # "F1"

@dataclass(frozen=True)
class TrainDefaults:
    local_path: str
    task: str
    run_name: str
    headless: bool
    resume: bool
    load_run: str | None
    checkpoint: int | None

@dataclass(frozen=True)
class Config:
    remote: RemoteConfig
    conda: CondaConfig
    transfer: TransferConfig
    defaults: TrainDefaults
    ssh: SshConfig
```

#### 4.1.2 加载规则

1. 读取仓库根目录 `config.yaml`（与 `core/` 同级，通过 `Path(__file__).resolve().parents[1]` 定位根目录）。
2. 若存在 `config.local.yaml`，**深度合并**覆盖（仅覆盖出现的键）。
3. 环境变量可选覆盖（便于 CI）：`GRADMOTION_REMOTE_HOST`、`GRADMOTION_LOCAL_PATH`。
4. 加载失败抛 `ConfigError`，消息指明缺失字段。

#### 4.1.3 派生属性（helper）

```python
def ssh_target(config) -> str:
    return f"{config.remote.user}@{config.remote.host}"

def remote_conda_prefix(config) -> str:
    return f"source {config.conda.init_script} && conda activate {config.conda.env}"

def log_filename(run_name: str) -> str:
    return f"train_{run_name}.log"
```

---

### 4.2 `core/ssh.py`

#### 4.2.1 接口

```python
class SshError(Exception):
    returncode: int
    stderr: str
    command: list[str]

def build_ssh_argv(config: Config, remote_command: str) -> list[str]:
    """组装 ssh 命令行参数列表（便于 dry-run 打印与单元测试）"""

def run_ssh(
    config: Config,
    remote_command: str,
    *,
    timeout: float | None = 30,
    accept_timeout: bool = False,
) -> subprocess.CompletedProcess:
    """
    执行远程命令。
    accept_timeout=True 时：subprocess.TimeoutExpired 不向上抛，返回特殊结果（starting 步骤用）。
    """

def run_scp_local_to_remote(
    config: Config,
    local_path: str,
    remote_dest: str,
    *,
    timeout: float | None = None,
) -> None:
    """scp -r 本地目录到远程绝对路径"""
```

#### 4.2.2 SSH 参数规范（与 Skill 一致）

`build_ssh_argv` 必须包含：

```
ssh
  -p {port}
  -o BatchMode=yes
  -o StrictHostKeyChecking=no    # 若 config.ssh.strict_host_key_checking 为 false
  {user}@{host}
  {remote_command}
```

`run_scp` 对应：

```
scp
  -r
  -P {port}
  -o BatchMode=yes
  -o StrictHostKeyChecking=no
  {local_path}
  {user}@{host}:{remote_dest}
```

#### 4.2.3 实现要点

- 使用 `subprocess.run(..., capture_output=True, text=True)`，Windows 下 `local_path` 保留反斜杠，外层加引号由 `subprocess` list 形式避免 shell 转义问题。
- `returncode != 0` 且非 `accept_timeout` → 抛 `SshError`。
- **禁止**在日志中打印私钥路径内容；debug 日志只打印 host/user/port。

---

### 4.3 `core/validators.py`

#### 4.3.1 接口

```python
class ValidationError(Exception):
    field: str
    message: str

def validate_project_path(path: str) -> Path:
    """存在、是目录、含 humanoid/scripts/train.py；返回 resolved Path"""

def checkpoint_rel_path(task: str, load_run: str, checkpoint: int) -> Path:
    """相对项目根：logs/{task}/exported_data/{load_run}/model_{checkpoint}.pt"""

def validate_checkpoint(project_root: Path, task: str, load_run: str, checkpoint: int) -> Path:
    """文件必须存在，否则 ValidationError"""

def validate_train_params(
    *,
    resume: bool,
    load_run: str | None,
    checkpoint: int | None,
) -> None:
    """resume=True 时 load_run、checkpoint 必填"""
```

#### 4.3.2 路径规则（Skill 实测）

```
logs/x1_dh_stand/exported_data/2026-01-14_09-58-10test_20_video/model_6000.pt
         ↑ task          ↑ exported_data 不可省略              ↑ load_run
```

单元测试必须覆盖：**错误路径**（缺 `exported_data/`）应校验失败。

---

### 4.4 `core/log_parser.py`

#### 4.4.1 接口

```python
@dataclass
class TrainMetrics:
    learning_iteration: str | None = None   # 如 "142/5000"
    mean_reward: str | None = None        # 如 "12.34"
    mean_episode_length: str | None = None  # 如 "1288.0"

def parse_metrics(log_tail: str) -> TrainMetrics:
    """从 log 最后 N 行中取**最后一次出现**的各指标（训练日志会重复打印）"""
```

#### 4.4.2 正则建议

| 字段 | 模式（示例） |
| --- | --- |
| iteration | `Learning iteration\s+(\d+/\d+)` |
| reward | `Mean reward:\s+([-\d.]+)` |
| episode length | `Mean episode length:\s+([-\d.]+)` |

对 Skill 样例 log 格式做 fixture 测试；空字符串、无匹配时各字段为 `None`（不抛异常）。

---

### 4.5 `core/pipeline.py`（核心）

#### 4.5.1 状态枚举

```python
class PipelineStatus(str, Enum):
    PENDING = "pending"
    PREFLIGHT = "preflight"
    MKDIR = "mkdir"
    TRANSFERRING = "transferring"
    VERIFYING = "verifying"
    INSTALLING = "installing"
    STARTING = "starting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"
```

阶段一 CLI 在终端打印状态迁移；阶段二再接入 `on_status` 写 DB。

#### 4.5.2 `PipelineContext`（单次运行上下文）

```python
@dataclass
class PipelineContext:
    source_path: Path              # 本地项目根
    task: str
    run_name: str
    headless: bool
    resume: bool
    load_run: str | None
    checkpoint: int | None
    timestamp_dir: str | None = None     # exp_20260611_153045，mkdir 后赋值
    remote_exp_path: str | None = None   # /home/robot/czy/exp1/exp_...
    remote_project_path: str | None = None
    remote_pid: int | None = None
    log_file: str | None = None          # train_{run_name}.log
    status: PipelineStatus = PipelineStatus.PENDING
    last_message: str = ""
    error: str | None = None
```

#### 4.5.3 `TrainingPipeline` 类

```python
class TrainingPipeline:
    def __init__(self, config: Config, ctx: PipelineContext, *, on_status: Callable | None = None)

    def run(self, *, dry_run: bool = False) -> PipelineContext:
        """同步执行全流程；dry_run 只打印命令不执行"""

    def stop(self) -> None:
        """kill remote_pid"""

    def fetch_logs(self, lines: int = 45) -> str

    def check_remote_training_process(self) -> int | None:
        """远程是否已有 train.py，返回 PID 或 None"""

    def poll_once(self) -> TrainMetrics:
        """ps + tail + parse_metrics，供 running 阶段 CLI 循环调用"""
```

> 阶段一用**同步** `subprocess` 即可；阶段二 Job 服务再包一层 `asyncio.to_thread`。

#### 4.5.4 各步骤命令模板（与 Skill 逐行对齐）

**Step 1 — preflight**

```bash
echo connected
```

```bash
source /home/robot/Anaconda/etc/profile.d/conda.sh && conda activate F1 && python --version && echo F1_OK
```

成功判据：stdout 含 `connected`、`Python 3.8`（或 3.8.x）、`F1_OK`。

---

**Step 2 — mkdir**

本地生成时间戳（Python，不用 PowerShell）：

```python
timestamp_dir = "exp_" + datetime.now().strftime("%Y%m%d_%H%M%S")
```

远程：

```bash
mkdir -p /home/robot/czy/exp1/{timestamp_dir} && echo MKDIR_OK
```

---

**Step 3 — transferring**

```python
remote_dest = f"{config.remote.exp_base}/{ctx.timestamp_dir}/"
# scp 本地 source_path 到 remote_dest，远程最终路径：
# {remote_dest}/{project_name}/  即 remote_project_path
local_path = str(ctx.source_path)  # 目录本身，scp -r 会在目标下创建同名文件夹
run_scp_local_to_remote(config, local_path, remote_dest)
```

远程清理（**必做**）：

```bash
rm -rf {remote_project_path}/skills {remote_project_path}/czy/data && echo CLEANED
```

---

**Step 4 — verifying**

```bash
test -f {remote_project_path}/humanoid/scripts/train.py && echo OK || echo MISSING
test -f {remote_project_path}/logs/{task}/exported_data/{load_run}/model_{checkpoint}.pt && echo CKPT_OK || echo CKPT_MISSING
```

若 `resume=False`，跳过 checkpoint 检查，仅验证 `train.py`。

必须 `OK`；resume 时必须 `CKPT_OK`，否则 → `FAILED`。

---

**Step 5 — installing**

```bash
source .../conda.sh && conda activate F1 && cd {remote_project_path} && pip install -e . 2>&1 | tail -n 5
```

成功判据：输出含 `Successfully installed` 或 `Requirement already satisfied`（已安装过）。

---

**Step 6 — starting**

构建 train 命令：

```python
def build_train_command(ctx: PipelineContext) -> str:
    parts = [
        "python humanoid/scripts/train.py",
        f"--task={ctx.task}",
        f"--run_name={ctx.run_name}",
    ]
    if ctx.headless:
        parts.append("--headless")
    if ctx.resume:
        parts.extend([
            "--resume",
            f"--load_run={ctx.load_run}",
            f"--checkpoint={ctx.checkpoint}",
        ])
    return " ".join(parts)
```

启动：

```bash
source .../conda.sh && conda activate F1 && cd {remote_project_path} && nohup {train_cmd} > {log_file} 2>&1 & echo STARTED_PID=$!
```

**关键逻辑**：

```python
try:
    result = run_ssh(..., timeout=120, accept_timeout=True)
except subprocess.TimeoutExpired:
    pass  # 预期行为，不视为失败
time.sleep(45)
pid = self._resolve_train_pid()  # ps aux | grep train.py ...
if pid is None:
    raise PipelineError("训练进程未启动，请检查日志")
ctx.remote_pid = pid
ctx.status = PipelineStatus.RUNNING
```

**禁止**：因 TimeoutExpired 再次调用 starting。

---

**Step 7 — running（CLI 模式）**

CLI 子命令 `watch` 或 `run --watch`：

```python
while True:
    metrics = pipeline.poll_once()
    if not process_alive:
        if "Traceback" in log_tail:
            status = FAILED
        else:
            status = COMPLETED
        break
    time.sleep(15)
```

`poll_once` 远程命令（Skill 7.1）：

```bash
ps aux | grep train.py | grep -v grep | grep -v 'bash -c' | head -1
echo '===== LOG ====='
tail -n 45 {remote_project_path}/{log_file}
```

---

**Step stop**

```bash
kill {remote_pid}
```

之后 `check_remote_training_process()` 应为 None → `STOPPED`。

#### 4.5.5 错误处理统一策略

| 步骤 | 失败条件 | ctx.error 示例 |
| --- | --- | --- |
| preflight | 无 connected / 无 F1_OK | `SSH preflight failed: ...` |
| mkdir | 无 MKDIR_OK | `Failed to create remote directory` |
| transferring | scp 非 0 | `SCP failed: ...` |
| verifying | MISSING / CKPT_MISSING | `Checkpoint missing on remote` |
| installing | 无 Successfully | `pip install failed` |
| starting | 45s 后无 PID | `Training process not found` |

---

### 4.6 `core/cli.py`

#### 4.6.1 子命令

```
gradmotion-pipeline
├── preflight              # 仅 Step 1
├── dry-run                # 打印 8 步命令，不执行
├── run                      # 全流程；可选 --no-watch 启动后立即退出
├── watch --timestamp DIR    # 对已运行的实验轮询日志
├── logs --timestamp DIR     # 一次性 tail
├── status --timestamp DIR   # ps + metrics
└── stop --timestamp DIR     # kill PID（或 --pid）
```

#### 4.6.2 共用参数

| 参数 | 说明 |
| --- | --- |
| `--path` | 本地项目路径，默认 config.defaults.local_path |
| `--task` | 默认 config |
| `--run-name` | 默认 config |
| `--resume` / `--no-resume` | |
| `--load-run` | |
| `--checkpoint` | int |
| `--force` | 远程已有 train.py 仍继续 |

#### 4.6.3 示例

```powershell
# 只检查连通性
gradmotion-pipeline preflight

# 看将要执行的远程命令
gradmotion-pipeline dry-run --path "e:\X1\real_test\exp1\agibot_x1_train-runner"

# 完整运行并监视 15s 轮询
gradmotion-pipeline run --path "e:\...\agibot_x1_train-runner"

# 启动后不阻塞（与 Skill 行为一致，自行稍后 status）
gradmotion-pipeline run --no-watch

# 查看某次实验
gradmotion-pipeline status --timestamp exp_20260611_153045
gradmotion-pipeline logs --timestamp exp_20260611_153045 --lines 45

# 停止
gradmotion-pipeline stop --timestamp exp_20260611_153045
```

---

## 5. 测试策略总览

```
                    ┌─────────────────────────────────────┐
                    │  L4  真实服务器 E2E（§13，Manual）   │
                    └──────────────────▲──────────────────┘
                                       │
                    ┌──────────────────┴──────────────────┐
                    │  L3  Pipeline 集成测试（mock ssh）    │
                    └──────────────────▲──────────────────┘
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         │                             │                             │
┌────────▼────────┐          ┌─────────▼─────────┐          ┌────────▼────────┐
│ L2a validators  │          │ L2b log_parser    │          │ L2c ssh argv    │
│     单元测试     │          │     单元测试       │          │   构建测试       │
└────────┬────────┘          └─────────┬─────────┘          └────────┬────────┘
         │                             │                             │
         └─────────────────────────────┼─────────────────────────────┘
                                       │
                    ┌──────────────────▼──────────────────┐
                    │  L1  config 加载单元测试              │
                    └─────────────────────────────────────┘
```

| 层级 | 类型 | 工具 | 是否 CI | 是否依赖 10.12.201.5 |
| --- | --- | --- | --- | --- |
| L1 | 单元 | pytest | ✅ | ❌ |
| L2 | 单元 | pytest + tmp_path | ✅ | ❌ |
| L3 | 集成 | pytest + mock subprocess | ✅ | ❌ |
| L4 | E2E | 手动 / 标记 `@pytest.mark.e2e` | 可选 nightly | ✅ |

**阶段一完成标准**：L1–L3 全绿 + L4 手动跑通一次。

---

## 6. 单元测试详细规格

### 6.1 `tests/conftest.py`

提供以下 fixtures：

```python
@pytest.fixture
def sample_config_yaml(tmp_path) -> Path:
    """写入最小 config.yaml，返回路径"""

@pytest.fixture
def config(sample_config_yaml, monkeypatch) -> Config:
    """加载测试 config"""

@pytest.fixture
def fake_project(tmp_path) -> Path:
    """
    创建：
    fake_project/humanoid/scripts/train.py
    fake_project/logs/x1_dh_stand/exported_data/run1/model_6000.pt  (空文件)
    """

@pytest.fixture
def mock_run_ssh(monkeypatch):
    """替换 core.ssh.run_ssh，记录 calls 列表"""
```

### 6.2 `tests/test_config.py`

| 用例 ID | 描述 | 断言 |
| --- | --- | --- |
| CFG-01 | 加载默认字段 | `config.remote.host == "10.12.201.5"` |
| CFG-02 | local.yaml 覆盖 | 覆盖 `defaults.local_path` 后生效 |
| CFG-03 | 缺少 remote.host | 抛 `ConfigError` |
| CFG-04 | 环境变量覆盖 | `GRADMOTION_REMOTE_HOST` 生效 |
| CFG-05 | `ssh_target()` | `"robot@10.12.201.5"` |

### 6.3 `tests/test_validators.py`

| 用例 ID | 描述 | 断言 |
| --- | --- | --- |
| VAL-01 | 正常项目路径 | 返回 resolved Path |
| VAL-02 | 路径不存在 | `ValidationError` |
| VAL-03 | 缺 train.py | `ValidationError` |
| VAL-04 | checkpoint 存在 | 返回 pt Path |
| VAL-05 | checkpoint 缺 exported_data 层 | `ValidationError` |
| VAL-06 | resume=True 但缺 load_run | `ValidationError` |
| VAL-07 | `checkpoint_rel_path` 格式 | 字符串完全匹配 Skill 路径 |

### 6.4 `tests/test_log_parser.py`

| 用例 ID | 描述 | 断言 |
| --- | --- | --- |
| LOG-01 | 完整 sample_train.log | 三个字段均非 None |
| LOG-02 | 空字符串 | 全 None |
| LOG-03 | 多次 iteration 行 | 取**最后一次** |
| LOG-04 | 只有 iteration 无 reward | reward 为 None |

#### 6.4.1 `tests/fixtures/sample_train.log` 内容模板

```
...
Learning iteration 140/5000
Mean reward: 11.20
Mean episode length: 1200.0
...
Learning iteration 141/5000
Mean reward: 11.85
Mean episode length: 1250.0
...
Learning iteration 142/5000
Mean reward: 12.34
Mean episode length: 1288.0
```

期望解析结果：`142/5000`、`12.34`、`1288.0`。

### 6.5 `tests/test_ssh.py`（建议新增）

| 用例 ID | 描述 | 断言 |
| --- | --- | --- |
| SSH-01 | `build_ssh_argv` 含 BatchMode | `-o BatchMode=yes` in argv |
| SSH-02 | scp argv 端口为大写 `-P` | 正确 |
| SSH-03 | returncode != 0 抛 SshError | 异常含 stderr |
| SSH-04 | accept_timeout 不抛 | TimeoutExpired 被吞掉 |

### 6.6 `tests/test_pipeline.py`（L3 集成，mock ssh/scp）

| 用例 ID | 描述 | mock 行为 | 断言 |
| --- | --- | --- | --- |
| PIP-01 | dry-run 不调用 ssh | — | 0 次 run_ssh |
| PIP-02 | dry-run 输出 8 步命令 | — | stdout 含 mkdir/scp/nohup |
| PIP-03 | preflight 失败 | ssh 返回 code 255 | status=FAILED |
| PIP-04 | preflight 成功 | 返回 connected + F1_OK | status→MKDIR |
| PIP-05 | verify CKPT_MISSING | 输出 CKPT_MISSING | FAILED |
| PIP-06 | verify 全 OK | OK + CKPT_OK | → INSTALLING |
| PIP-07 | starting 超时 | TimeoutExpired | 仍进入 RUNNING（mock ps 有 PID） |
| PIP-08 | starting 超时且无 PID | TimeoutExpired + 空 ps | FAILED |
| PIP-09 | 远程已有进程无 force | ps 有 train.py | 抛 `PipelineError` 前拒绝 |
| PIP-10 | stop | kill 后 ps 空 | STOPPED |

---

## 7. 手动测试方法

### 7.1 测试分层执行顺序

```powershell
cd e:\gradmotion

# 1. 安装
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. 自动化（L1–L3）
pytest tests/ -v --ignore=tests/test_e2e.py
# 或显式排除 e2e 标记：
pytest tests/ -v -m "not e2e"

# 3. 手动预检（L4 前置）
gradmotion-pipeline preflight

# 4. dry-run 目视检查命令
gradmotion-pipeline dry-run --path "e:\X1\real_test\exp1\agibot_x1_train-runner"

# 5. 真实 E2E（占用 GPU，需确认）
gradmotion-pipeline run --path "e:\...\agibot_x1_train-runner"

# 6. 停止
gradmotion-pipeline stop --timestamp exp_YYYYMMDD_HHMMSS
```

### 7.2 各步骤 isolated 手动验证

在 pipeline 未完整实现前，可逐步对照 Skill 手动验证（与自动化 mock 预期对齐）：

#### 7.2.1 预检（对应 PIP-04 / §12.1）

```powershell
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "echo connected"
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "source /home/robot/Anaconda/etc/profile.d/conda.sh && conda activate F1 && python --version && echo F1_OK"
```

#### 7.2.2 mkdir（§12.2）

```powershell
$ts = "exp_test_" + (Get-Date -Format "yyyyMMdd_HHmmss")
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "mkdir -p /home/robot/czy/exp1/$ts && echo MKDIR_OK"
# 测完可删：ssh ... "rm -rf /home/robot/czy/exp1/$ts"
```

#### 7.2.3 scp 小样本（§12.3）

先用仅含 `humanoid/scripts/train.py` 的临时目录验证 scp 封装，避免第一次调试就传 75MB：

```powershell
# 创建 minimal_test 目录后
gradmotion-pipeline  # 或 python -c "from core.ssh import ..." 调用 run_scp
```

#### 7.2.4 verifying / installing / starting

完整 E2E 时在远程检查：

```powershell
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "test -f /home/robot/czy/exp1/$ts/agibot_x1_train-runner/humanoid/scripts/train.py && echo OK"
```

---

## 8. E2E 测试规格（L4）

### 8.1 前置条件

- 远程 **无** 其他 `train.py` 进程（或已 kill）
- 本地项目路径与 checkpoint 完整
- 网络稳定，scp 预计 5–15 分钟

### 8.2 E2E 脚本流程（Manual Test Case E2E-01）

| 步骤 | 操作 | 预期结果 | 通过 |
| --- | --- | --- | --- |
| 1 | `gradmotion-pipeline preflight` | exit 0，输出含 F1_OK | ☐ |
| 2 | `gradmotion-pipeline run --path ...` | 终端依次打印 PREFLIGHT→…→RUNNING | ☐ |
| 3 | 等待 45–60s | 输出含 `remote_pid=数字` | ☐ |
| 4 | 日志 tail | 含 `Learning iteration` | ☐ |
| 5 | SSH 手动 ps | 有 train.py 进程 | ☐ |
| 6 | 远程 skills 已删 | `test ! -d .../skills` 为真 | ☐ |
| 7 | `gradmotion-pipeline stop --timestamp ...` | exit 0 | ☐ |
| 8 | 再次 ps | 无 train.py | ☐ |

### 8.3 E2E 负面用例

| ID | 操作 | 预期 |
| --- | --- | --- |
| E2E-N01 | `--path` 指向不存在目录 | exit ≠ 0，ValidationError 消息清晰 |
| E2E-N02 | resume 但本地无 checkpoint | 启动前失败，不发起 scp |
| E2E-N03 | 远程已有 train.py 且无 `--force` | 拒绝运行，exit ≠ 0 |
| E2E-N04 | 故意传错 load_run | verifying 阶段 CKPT_MISSING → FAILED |

### 8.4 可选：自动化 E2E 标记

```python
# tests/test_e2e.py
import pytest

@pytest.mark.e2e
@pytest.mark.timeout(3600)
def test_full_pipeline_real_server(config, real_project_path):
    ...
```

仅在开发机手动执行：`pytest tests/test_e2e.py -m e2e -v`  
**不要**进默认 CI（耗时长、占 GPU、依赖内网）。

---

## 9. 与 Skill 对齐验收矩阵

阶段一完成时，逐步对照 Skill 标准流程：

| Skill 步骤 | core 实现 | 单元/集成测试 | E2E |
| --- | --- | --- | --- |
| 1 预检 SSH + F1 | `_step_preflight` | PIP-03/04 | E2E-01 step 1 |
| 2 创建时间戳目录 | `_step_mkdir` | PIP-04 | E2E-01 step 2 |
| 3 scp + 远程清理 | `_step_transferring` | mock scp | E2E-01 step 6 |
| 4 传输验证 | `_step_verifying` | PIP-05/06 | E2E-01 |
| 5 pip install | `_step_installing` | mock tail 输出 | E2E-01 |
| 6 nohup 启动 | `_step_starting` | PIP-07/08 | E2E-01 step 3–5 |
| 7 查看进度 | `poll_once` / `watch` | LOG-* + mock ps | E2E-01 step 4 |
| 停止 kill | `stop` | PIP-10 | E2E-01 step 7–8 |
| 8 play 验证 | ❌ 不做 | — | — |

---

## 10. 调试与日志

### 10.1 CLI 输出规范

每步状态迁移打印一行：

```
[preflight] OK — F1_OK
[mkdir] OK — exp_20260611_153045
[transferring] started scp → /home/robot/czy/exp1/exp_20260611_153045/
[transferring] OK — CLEANED
[verifying] OK — CKPT_OK
...
```

失败时：

```
[verifying] FAILED — CKPT_MISSING: logs/x1_dh_stand/exported_data/.../model_6000.pt
```

### 10.2 环境变量

| 变量 | 作用 |
| --- | --- |
| `GRADMOTION_LOG=DEBUG` | 打印完整 ssh/scp argv（不含密钥内容） |
| `GRADMOTION_DRY_RUN=1` | 等价 `--dry-run` |

### 10.3 常见问题速查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `Permission denied` | 密钥未配 | 检查 `~/.ssh`，加 BatchMode |
| `conda: command not found` | 未 source conda.sh | 检查 `remote_conda_prefix` |
| starting 后 FAILED | 45s 内训练崩溃 | `gradmotion-pipeline logs` 看 traceback |
| starting 本地卡很久 | SSH 超时属正常 | 代码应 accept_timeout |
| CKPT_MISSING | 路径缺 exported_data | 修 validators 路径 |
| 两个 train.py | 重复启动 | kill 多余 PID，修 starting 逻辑 |

---

## 11. 阶段一完成检查清单（Definition of Done）

### 11.1 代码与结构

- [ ] [plan_1.md §4.4 P1 清单](./plan_1.md#44-分阶段创建清单) 全部文件已创建
- [ ] `pip install -e ".[dev]"` 无报错
- [ ] `gradmotion-pipeline --help` 可用

### 11.2 自动化测试

- [ ] `pytest tests/ -v -m "not e2e"` 全部通过
- [ ] 测试覆盖：config、validators、log_parser、ssh argv、pipeline mock 集成
- [ ] `sample_train.log` fixture 存在且 LOG-01 通过

### 11.3 功能

- [ ] `dry-run` 输出与 Skill 命令语义一致（BatchMode、绝对路径、exported_data）
- [ ] `preflight` 单独可运行
- [ ] `run` 完整 E2E 一次成功（E2E-01 全勾）
- [ ] `stop` 可终止远程训练
- [ ] scp 后远程无 `skills/`、`czy/data/`
- [ ] starting 超时不会触发第二次 nohup

### 11.4 文档

- [ ] `config.yaml` 字段与 plan_1 §5 一致
- [ ] 在 plan_1_1 或 README 草稿中记录：本次 E2E 使用的 `timestamp_dir` 与结果（便于阶段二联调）

---

## 12. 附录：手动命令速查（与 Skill 一致）

### 12.1 预检

```bash
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "echo connected"
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "source /home/robot/Anaconda/etc/profile.d/conda.sh && conda activate F1 && python --version && echo F1_OK"
```

### 12.2 scp 全量（pipeline transferring 应对齐）

```powershell
scp -r -P 22 -o BatchMode=yes -o StrictHostKeyChecking=no "e:\X1\real_test\exp1\agibot_x1_train-runner" robot@10.12.201.5:/home/robot/czy/exp1/exp_YYYYMMDD_HHMMSS/
```

### 12.3 远程清理

```bash
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "rm -rf /home/robot/czy/exp1/exp_TS/agibot_x1_train-runner/skills /home/robot/czy/exp1/exp_TS/agibot_x1_train-runner/czy/data && echo CLEANED"
```

### 12.4 检查远程 train.py

```bash
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "ps aux | grep train.py | grep -v grep | grep -v 'bash -c'"
```

### 12.5 GPU（阶段一可选手动）

```bash
ssh -p 22 -o BatchMode=yes robot@10.12.201.5 "nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv"
```

---

## 13. 阶段二衔接说明

阶段一 `TrainingPipeline` 设计时已预留：

```python
on_status: Callable[[PipelineStatus, str], None] | None = None
```

阶段二 `api/services/job_service.py` 传入：

```python
def on_status(status: PipelineStatus, message: str):
    db.update_job_status(job_id, status, message)
    db.insert_job_event(job_id, status, message)
```

**请勿在阶段一引入 SQLite 依赖**；`PipelineContext` 字段名与 plan_1 §6 `jobs` 表对齐，减少阶段二映射成本。

---

## 14. 总结

阶段一的本质是把 [post-201-5/SKILL.md](../post-201-5/SKILL.md) 的 8 步流程**固化成可测试的 Python 模块**：

1. **Day 1** 打地基：配置 + SSH/SCP 封装  
2. **Day 2** 做纯逻辑：校验 + 日志解析 + Pipeline 骨架  
3. **Day 3** 串起来：完整 Pipeline + CLI + mock 测试 + 真实 E2E  

测试上坚持 **L1–L3 自动化必绿、L4 手动 E2E 必跑一次**；所有路径规则、超时语义、scp 后清理必须与 Skill 实测行为一致，避免阶段二 Web 层继承错误假设。
