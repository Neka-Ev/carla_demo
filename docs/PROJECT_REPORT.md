# 项目报告

## 1. 项目定位

当前实验结构已经收敛为 CARLA 两车信息退化实验：

- 自车 `ego`。
- 单一目标车 `target`，根据实验类型分别作为 cut-in 车辆或前方制动车辆。
研究重点是：在相同两车场景下，通过可见距离限制、感知时延、cut-in 意图滞后等条件，观察传感器感知结果和自动控制行为的变化。

## 2. 目录结构

```text
carla_demo/
├─ main.py                    # 既有手动驾驶入口，不参与实验链路
├─ experiment_main.py         # 两车实验批量入口
├─ requirements.txt
├─ environment.yml
├─ control/                   # 控制逻辑
│  ├─ keyboard.py             # 键盘控制
│  ├─ autonomous.py           # 自动控制总入口
│  ├─ lateral.py              # 横向控制（Stanley）
│  └─ longitudinal.py         # 纵向跟驰/制动控制（PID）
├─ core/                      # 世界与界面封装
│  ├─ world.py                # 交互式世界管理
│  ├─ experiment_world.py     # 两车实验世界管理（同步/无渲染）
│  └─ hud.py                  # HUD 与提示面板
├─ sensors/                   # 传感器封装
│  ├─ manager.py              # 相机/激光雷达管理
│  └─ vehicle_sensors.py      # 碰撞、GNSS、IMU、雷达等
├─ perception/                # 感知与退化逻辑
│  ├─ truth.py                # 自车/目标车真值状态提取
│  └─ degradation.py          # 可见距离/时延/意图滞后退化
├─ experiments/               # 实验配置、场景、日志与绘图
│  ├─ configs.py              # 两车实验矩阵与参数
│  ├─ scenarios.py            # Cut-in / 追尾制动场景
│  ├─ runner.py               # 单次/批量实验执行
│  ├─ state.py                # 状态数据结构
│  ├─ logging.py              # CSV / JSON 汇总输出
│  └─ plotting.py             # 结果绘图
├─ utils/                     # 公共工具
│  ├─ carla_setup.py          # CARLA PythonAPI 路径注入
│  └─ helpers.py              # 天气、蓝图、显示名工具
├─ outputs/
│  └─ experiments/            # 实验输出结果
└─ docs/
   └─ ENV_MINIMAL.md          # 最简环境说明
```

## 3. 运行链路

### 3.1 批量实验链路

`experiment_main.py` -> `experiments.configs.select_configs()` -> `experiments.runner.run_batch()` -> `core.experiment_world.ExperimentWorld` -> `experiments.scenarios` -> `perception.degradation` -> `control.autonomous`

实验世界只负责生成两辆车：

- `spawn_ego()`：生成自车。
- `spawn_target()`：生成唯一目标车。


### 3.2 实验场景

- 实验场景已实现两类：
  - `cut_in`：目标车从邻道切入自车前方，用于观察目标切换/意图滞后对传感器感知的影响。
  - `brake`：目标车位于自车前方并在触发时刻强制制动，用于观察距离可见性与感知时延对追尾制动的影响。

默认实验矩阵保留四组：

- `highway_cut_in_no_delay`：cut-in，无感知时延，意图阈值低。
- `highway_cut_in_delay`：cut-in，加入 0.35 秒感知时延和更高意图确认阈值。
- `highway_brake_no_delay`：前车制动，可见距离充足，无感知时延。
- `highway_brake_delay`：前车制动，可见距离缩短到 48 米，并加入 0.35 秒感知时延。

### 3.3 传感器影响表达

感知退化输出统一写入 `DegradedPerception`，核心字段包括：

- `perceived_distance`：传感器可用的目标距离。
- `perceived_v` / `perceived_a`：传感器可用的目标速度和加速度。
- `degradation_reason`：`visible`、`delayed`、`out_of_range`、`intent_lag` 或 `no_target`。
- `delay_steps`：由 `delay_seconds * fps` 计算得到的延迟帧数。
- `visibility_limit_m`：当前实验的可见距离上限。
- `is_target_changing`：cut-in 目标被确认切换的时刻。

这些字段会进入 CSV、summary 和实时可视化窗口，用于对比不同传感器条件下的制动时间、TTC、最小车距、自车加速度和舒适性指标。

### 3.4 实验实时演示链路

`experiment_main.py --only ...` -> `experiments.runner.run_single_experiment()` -> `core.experiment_visualization.ExperimentVisualizer`

现状：

- 单场景运行时默认弹出 pygame 窗口，适合现场观察 `highway_cut_in_*` 或 `highway_brake_*`。
- 窗口包含前向 RGB 相机、深度相机和语义分割相机。
- 底部状态面板实时显示实验名、场景、帧号、仿真时间、自车速度/加速度、真值目标、退化感知结果和控制量。
- 关闭窗口或按 `ESC` 会提前结束当前演示，并正常保存已采集的 CSV / summary / metadata。
- 可视化开启时会自动关闭 CARLA `no_rendering_mode`，否则相机传感器没有可呈现的画面。

推荐命令：

```bash
python experiment_main.py
python experiment_main.py --only highway_cut_in_no_delay
python experiment_main.py --only highway_cut_in_delay
python experiment_main.py --only highway_brake_no_delay
python experiment_main.py --only highway_brake_delay
```

## 4. 当前代码情况

### 4.1 已形成的能力

- 实验模式已经形成独立架构，不依赖 HUD/手动控制主流程。
- 实验链路只生成自车和唯一目标车，避免背景交通干扰传感器退化分析。
- `experiments/`、`perception/`、`control/` 的分层比较清晰，职责边界明确。
- 输出链路包括单次 CSV、单次 summary JSON、metadata JSON、汇总 `summary.csv` 和 matplotlib 图表。
- 单场景可视化包含 RGB、深度、语义分割和相对位置视图，可直观看到不同传感器条件下的感知差异。

### 4.2 当前工程特点

- 项目不是纯库，更偏“脚本入口 + 模块化逻辑”的研究型工程。
- `utils/carla_setup.py` 通过 `../carla/dist/...egg` 注入 CARLA PythonAPI，说明当前依赖本地 CARLA 安装路径，不是标准 `pip install carla` 方案。
- `experiment_main.py` 保持较薄，核心逻辑主要下沉到模块内。


