# GraphTDD-MVP

GraphTDD-MVP 是一个面向 Python 仓库的代码定位与自动修复实验项目。项目使用 Python AST 构建轻量代码关系图，结合缺陷描述和失败测试筛选候选函数，在隔离副本中应用补丁，并通过测试验证结果。

仓库附带三个小型缺陷样例，用于演示端到端流程，并比较不同代码定位和 Agent 协作配置。

```text
问题描述 → AST 代码图谱 → 候选定位 → 定向测试 → 补丁应用 → 全量测试 → JSON 报告
```

## 快速开始

需要 Python 3.10 或更高版本。项目运行时只依赖 Python 标准库，测试使用 pytest。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pip install pytest
pytest -q
```

运行一个无需模型密钥的端到端演示：

```powershell
python -m repair_mvp.cli run --task benchmarks/tasks/B001/task.yaml --mode demo
```

也可以使用安装后的命令：

```powershell
repair-mvp run --task benchmarks/tasks/B001/task.yaml --mode demo
```

批量运行三个任务：

```powershell
python -m repair_mvp.cli matrix --config configs/mvp.yaml --mode demo
```

`task.yaml` 使用 JSON-compatible YAML 格式，方便 MVP 在无额外 YAML 依赖的环境中读取。每个任务同时保存缺陷描述、目标测试、替换式补丁和统一 diff，便于复现实验与人工审计。

## 仓库结构

```text
src/repair_mvp/              主程序、图谱、Agent 和 pipeline
benchmarks/tasks/B00x/       独立缺陷仓库与回归测试
configs/mvp.yaml             任务列表、消融配置和运行参数
tests/                       MVP 自身的单元测试
results/                     各任务运行后生成的报告、图谱和修复副本
```

三个任务覆盖以下类型：

| 任务 | 缺陷 | 回归测试 |
| --- | --- | --- |
| B001 | 平均值分母使用 `len(values) - 1` | 多元素与单元素平均值 |
| B002 | 只按普通空格归一化，遗漏制表符和换行 | 混合空白与首尾空白 |
| B003 | 库存总值将单价和数量相加 | 单价乘数量后的汇总 |

每个任务的初始仓库都应先出现目标测试失败。修复后目标测试和全量测试均通过，报告记录每轮候选、替换、测试摘要和最终状态。

## 对比配置

`configs/mvp.yaml` 预置 2×2 消融矩阵：

| 配置 | 代码图谱 | 多 Agent 协作 |
| --- | --- | --- |
| `single_no_graph` | 关闭 | 关闭 |
| `single_graph` | 开启 | 关闭 |
| `multi_no_graph` | 关闭 | 开启 |
| `multi_graph` | 开启 | 开启 |

每个配置运行 B001–B003，共 12 个任务实例。建议记录以下指标：

- 定位 Top-1 和 Top-3 命中率
- 首轮及最多两轮的 `Patch@k`
- 修复后全量测试通过率
- 运行时间与模型调用次数

演示模式使用任务内预置补丁检查端到端流程。`llm` 模式通过兼容聊天接口生成补丁，模型配置从根目录 `.env` 读取。比较不同配置时，应固定模型、提示词和测试环境。

```powershell
Copy-Item .env.example .env
# 在 .env 中填写 API key 和模型名称后执行
python -m repair_mvp.cli run --task benchmarks/tasks/B001/task.yaml --mode llm
```

不要把 `.env` 或真实 API 密钥提交到 GitHub。

## 报告内容

每次运行默认在根目录 `results/` 下生成结构化 JSON 和运行产物，至少包含：

- 任务 ID、运行模式和耗时
- 图谱节点、边和候选函数排序
- 失败测试与定向测试命令
- 每轮修复补丁及测试结果
- 最终状态和回归测试摘要

报告记录候选排序、补丁内容、测试结果和运行耗时，便于复核各项配置的执行过程。

## 复现说明

```powershell
pytest -q
python -m repair_mvp.cli run --task benchmarks/tasks/B001/task.yaml --mode demo
python -m repair_mvp.cli run --task benchmarks/tasks/B002/task.yaml --mode demo
python -m repair_mvp.cli run --task benchmarks/tasks/B003/task.yaml --mode demo
```

实验结果和任务报告属于运行产物，默认被 `.gitignore` 排除。分享结果时，可提交对应的 JSON/CSV 摘要，并注明模型、配置和代码版本。
