# 实验传感器影响记录

## 2026-06-11

### 环境约定

本项目使用 conda 环境运行。后续凡是需要执行 Python、pytest 或实验脚本，应先激活环境：

```powershell
conda activate carla_demo
```

如果 PowerShell 中 `conda activate carla_demo` 因路径编码问题报错，可以先切换 Python/控制台输出编码，再激活：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
conda activate carla_demo
```

### 本阶段目标

保留当前已经实现的 `cut_in` 和 `brake` 两类场景，在不改变原有车辆行为与控制链路的前提下，推进“第一优先级”工作：让实验不仅能观察延迟/限距导致的控制变化，也能记录 CARLA 原始传感器在天气和噪声条件下受到的影响。

### 本次改动

1. 在 `ExperimentConfig` 中加入天气和传感器退化参数。
   - 对照组保持晴天 `ClearNoon`、无 LiDAR 噪声、无 LiDAR 丢点。
   - 实验组保留原本的延迟、限距或意图滞后设置，并额外加入雨雾天气、路面湿滑、LiDAR 噪声和 LiDAR 丢点。
   - 新增字段包括 `weather_preset`、`fog_density`、`precipitation`、`wetness`、`lidar_noise_stddev`、`lidar_dropoff_general_rate` 等。

2. 在实验世界初始化时应用天气。
   - `ExperimentWorld.setup()` 会根据配置调用 `world.set_weather(...)`。
   - 由于相机传感器需要渲染，开启传感器质量采集时会自动关闭 CARLA 的 `no_rendering_mode`。

3. 新增 `sensors/quality.py`。
   - 在自车上挂载前向 RGB 相机、前向语义分割相机和车顶 LiDAR。
   - 每帧只计算轻量级质量指标，不保存原始图片或点云文件，避免输出目录过大。
   - 当前采集指标包括：
     - RGB 平均亮度
     - RGB 对比度
     - 语义图中的车辆像素数量
     - LiDAR 总点数
     - LiDAR 前向 ROI 点数
     - LiDAR 前向 ROI 平均距离
     - LiDAR 前向 ROI 距离标准差
     - 传感器检测标志位

4. 扩展实验日志。
   - CSV 每帧输出天气参数、LiDAR 噪声/丢点参数和传感器质量指标。
   - summary JSON / `summary.csv` 中新增聚合指标，例如传感器检测率、平均 RGB 对比度、平均语义车辆像素数、平均 LiDAR ROI 点数等。

### 达到的效果

当前实验已经具备“旁路观测”能力：控制器仍然使用原来的 `DegradedPerception` 链路，不影响现有实验结论；同时，日志中会额外记录真实 CARLA 传感器数据质量指标。

这意味着后续可以对比：

- 晴天对照组与雨雾实验组的 RGB 亮度、RGB 对比度是否发生变化。
- 雨雾条件下，语义图中的车辆像素数量是否更不稳定。
- LiDAR 噪声和丢点条件下，前向 ROI 点数是否减少，距离标准差是否增大。
- 传感器质量变化是否与已有控制指标相关，例如 TTC、最小车距、制动行为、碰撞标志等。

### 当前阶段验证操作

#### 1. 激活 conda 环境

在项目根目录执行：

```powershell
conda activate carla_demo
```

#### 2. 做代码静态检查

```powershell
python -m py_compile experiments/configs.py core/experiment_world.py sensors/quality.py experiments/logging.py experiments/runner.py
```

预期结果：命令正常结束，无报错输出。

#### 3. 运行单个可视化实验

需要先启动 CARLA 服务端，然后执行：

```powershell
python experiment_main.py --only highway_brake_delay
```

预期结果：

- 弹出 pygame 实时窗口。
- 实验结束后，在 `outputs/experiments/` 下生成 `highway_brake_delay.csv`、`highway_brake_delay_summary.json` 和 metadata 文件。
- CSV 中应出现新增传感器字段。

如果只想后台运行，不打开 pygame 窗口：

```powershell
python experiment_main.py --only highway_brake_delay --headless
```

注意：当前传感器质量采集需要相机渲染，因此即使使用 `--headless`，代码也会为了传感器数据自动关闭 CARLA 的 `no_rendering_mode`。

#### 4. 运行四组完整实验

```powershell
python experiment_main.py --headless
```

预期结果：

- 生成四个实验 CSV。
- 生成四个 summary JSON。
- 生成 `outputs/experiments/summary.csv`。
- 原有绘图逻辑继续输出 cut-in 和 brake 对比图。

#### 5. 检查 CSV 新增字段

重点查看以下列：

- `Weather_Preset`
- `Fog_Density`
- `Precipitation`
- `Wetness`
- `Lidar_Noise_StdDev`
- `Lidar_Dropoff_General_Rate`
- `RGB_Brightness`
- `RGB_Contrast`
- `Semantic_Vehicle_Pixels`
- `Lidar_Point_Count`
- `Lidar_ROI_Point_Count`
- `Lidar_ROI_Distance_Mean`
- `Lidar_ROI_Distance_Std`
- `Sensor_Detection_Flag`

#### 6. 检查 summary 指标

重点查看以下字段：

- `sensor_detection_rate`
- `mean_rgb_brightness`
- `mean_rgb_contrast`
- `mean_semantic_vehicle_pixels`
- `mean_lidar_roi_point_count`
- `mean_lidar_roi_distance_std`

建议优先比较：

- `highway_brake_no_delay` 与 `highway_brake_delay`
- `highway_cut_in_no_delay` 与 `highway_cut_in_delay`

如果雨雾/噪声实验组表现出更低的 LiDAR ROI 点数、更大的 LiDAR 距离标准差、明显变化的 RGB 亮度/对比度，就可以作为“传感器受到环境与噪声影响”的第一阶段证据。

### 后续方向

本阶段还没有替换当前基于真值的 `PerceptionDegrader`。后续可以进一步把 `sensors/quality.py` 中采集到的 RGB、语义和 LiDAR 数据用于估计目标距离，并将该估计结果写入 `DegradedPerception`，使控制器真正由传感器估计结果驱动，而不是由真值退化结果驱动。

## 2026-06-11 第二阶段：语义 + 深度距离估计

### 本阶段目标

推进“第二优先级”：在已有传感器质量采集基础上，使用语义分割相机和深度相机估计前方目标距离，并让控制器在配置启用时优先使用该传感器估计距离。

本阶段仍然保持当前 `cut_in` 和 `brake` 场景不变。

### 本次改动

1. 扩展 `ExperimentConfig`。
   - 新增 `use_sensor_perception`，默认启用传感器感知距离。
   - 新增 `sensor_min_vehicle_pixels`，用于过滤语义图中车辆像素太少的无效检测。
   - 新增 `sensor_depth_percentile`，使用车辆像素区域内较近的深度分位数作为目标距离估计。
   - 新增 `sensor_depth_distance_offset_m`，用于近似扣除相机位置到自车车头的距离。
   - 新增 `sensor_max_detection_distance_m`，用于过滤过远或异常深度值。

2. 扩展 `sensors/quality.py`。
   - 新增前向深度相机。
   - 使用语义分割结果中的车辆标签生成车辆 mask。
   - 在车辆 mask 对应的深度区域中估计目标距离。
   - 新增传感器估计字段：
     - `sensor_estimated_distance`
     - `sensor_perception_source`
     - `sensor_perception_used`

3. 扩展 `DegradedPerception`。
   - 新增 `perception_source`，记录当前感知距离来源。
   - 新增 `sensor_estimated_distance`，记录语义 + 深度估计出的距离。
   - 新增 `sensor_vehicle_pixels`，记录语义图车辆像素数量。
   - 新增 `sensor_perception_used`，记录该帧控制链路是否实际使用传感器估计。

4. 修改 `PerceptionDegrader`。
   - 当前方目标满足原有意图/可见距离条件后，若 `use_sensor_perception=True`，优先使用语义 + 深度估计距离。
   - 如果传感器没有给出有效距离，则该帧输出 `sensor_miss`，控制器视为没有可靠目标。
   - 感知延迟仍然生效：如果实验配置有延迟，传感器估计结果也会经过原有 delay buffer。
   - 目标速度和加速度暂时仍来自真值目标，这是第二阶段的保守实现，避免同时引入速度估计误差。

5. 扩展日志。
   - CSV 新增：
     - `Sensor_Estimated_Distance`
     - `Sensor_Distance_Error`
     - `Sensor_Perception_Source`
     - `Sensor_Perception_Used`
   - summary 新增：
     - `sensor_perception_used_rate`
     - `sensor_distance_mae`
     - `sensor_distance_error_std`

6. 扩展实时可视化。
   - 底部感知状态文本现在会显示 `source`，用于确认当前感知距离来自 `semantic_depth`、`semantic_depth_miss`、`truth_degraded` 或其他来源。

### 达到的效果

第一阶段只是“旁路观测”传感器质量；第二阶段开始让传感器估计结果进入控制链路。

当前链路变为：

```text
RGB / Semantic / Depth / LiDAR
-> SensorQualitySampler
-> semantic + depth 目标距离估计
-> PerceptionDegrader
-> DegradedPerception
-> AutonomousController
-> CSV / summary / visualization
```

其中，真正用于控制的是 `DegradedPerception.perceived_distance`。当 `use_sensor_perception=True` 且传感器估计有效时，`perceived_distance` 会来自 `Sensor_Estimated_Distance`。

### 当前阶段验证操作

#### 1. 激活 conda 环境

```powershell
conda activate carla_demo
```

#### 2. 静态检查

```powershell
python -m py_compile experiments/configs.py experiments/state.py perception/degradation.py sensors/quality.py experiments/logging.py experiments/runner.py core/experiment_visualization.py
```

预期结果：命令正常结束，无报错输出。

如果 `py_compile` 因 `__pycache__` 写权限报 `PermissionError`，可以使用不写 `.pyc` 文件的语法检查方式：

```powershell
@'
from pathlib import Path
files = [
    'experiments/configs.py',
    'experiments/state.py',
    'perception/degradation.py',
    'sensors/quality.py',
    'experiments/logging.py',
    'experiments/runner.py',
    'core/experiment_visualization.py',
]
for file in files:
    path = Path(file)
    compile(path.read_text(encoding='utf-8'), str(path), 'exec')
print('syntax ok:', len(files))
'@ | python -
```

#### 3. 运行单个 brake 实验进行快速验证

需要先启动 CARLA 服务端，然后执行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

预期结果：

- `outputs/experiments/highway_brake_no_delay.csv` 正常生成。
- CSV 中 `Sensor_Estimated_Distance` 有有效数值。
- CSV 中 `Sensor_Perception_Source` 多数帧应为 `semantic_depth`。
- CSV 中 `Sensor_Perception_Used` 多数帧应为 `1`。
- `Relative_Distance_Perceived` 会更接近传感器估计距离，而不再总是等于真值退化距离。

#### 4. 运行雨雾/噪声实验进行对比

```powershell
python experiment_main.py --only highway_brake_delay --headless --debug
```

重点比较：

- `Sensor_Perception_Used`
- `Sensor_Estimated_Distance`
- `Sensor_Distance_Error`
- `RGB_Contrast`
- `Semantic_Vehicle_Pixels`
- `Lidar_ROI_Point_Count`

如果雨雾实验中 `Sensor_Perception_Used` 降低、`Sensor_Distance_Error` 增大，或 `sensor_miss` 帧数增加，则说明环境退化已经开始影响传感器驱动的感知链路。

#### 5. 运行完整四组实验

```powershell
python experiment_main.py --headless
```

完成后查看：

```powershell
Get-Content outputs/experiments/summary.csv
```

重点检查 summary 中的新字段：

- `sensor_perception_used_rate`
- `sensor_distance_mae`
- `sensor_distance_error_std`
- `sensor_detection_rate`
- `mean_rgb_contrast`
- `mean_semantic_vehicle_pixels`
- `mean_lidar_roi_point_count`

### 注意事项

- 当前距离估计依赖语义分割和深度相机，因此 CARLA 必须允许相机渲染。
- 即使使用 `--headless`，代码也会为了采集传感器数据自动关闭 `no_rendering_mode`。
- 当前只替换距离估计，目标速度和加速度仍来自真值目标。后续如果要进一步推进，可以基于连续帧传感器距离差分估计相对速度。

## 2026-06-11 第三阶段：实验因子拆分与碰撞处理

### 背景判断

查看 `outputs/experiments/summary.csv` 后发现，原来的实验组把多个因素同时叠加了：

- 通信/感知延迟
- 雨雾天气
- LiDAR 噪声
- 可见距离限制

这种设计可以证明“完整退化条件下系统表现变差”，但不能清楚说明到底是视觉受雨雾影响、LiDAR 受噪声影响，还是通信延迟导致控制变差。因此，如果目标是验证“传感器本身受到影响”，应该把环境和传感器因素拆开做交叉实验。

### 关于 delay 的结论

`delay_seconds` 更适合被视为通信或感知链路时延，而不是传感器物理退化。真实系统中确实可能普遍存在延迟，但如果每个实验组都加入相同 delay，它会成为背景条件；如果只有实验组加入 delay，它会与雨雾/点云噪声混杂，削弱对传感器影响的判断。

因此当前采用的设计是：

- 传感器影响实验默认不加入 delay。
- 单独设置 `delay_only` 组，用来研究通信时延影响。
- 保留 `Full stack degradation` 组，用于观察雨雾、LiDAR 噪声、通信延迟同时存在时的系统最坏情况。

### 新实验矩阵

每个场景现在包含 6 组：

1. `Control`
   - 晴天
   - 无 LiDAR 噪声
   - 无 delay

2. `Communication delay only`
   - 晴天
   - 无 LiDAR 噪声
   - 只加入 delay

3. `Vision weather only`
   - 雨雾天气
   - LiDAR 正常
   - 无 delay

4. `LiDAR noise only`
   - 晴天
   - 只加入 LiDAR 噪声和丢点
   - 无 delay

5. `Vision + LiDAR degradation`
   - 雨雾天气
   - LiDAR 噪声和丢点
   - 无 delay

6. `Full stack degradation`
   - 雨雾天气
   - LiDAR 噪声和丢点
   - 加入 delay
   - 保留旧实验名 `highway_cut_in_delay` / `highway_brake_delay`，兼容原有绘图逻辑

当前默认矩阵共 12 个实验：

- `highway_cut_in_no_delay`
- `highway_cut_in_delay_only`
- `highway_cut_in_vision_weather`
- `highway_cut_in_lidar_noise`
- `highway_cut_in_sensor_weather_lidar`
- `highway_cut_in_delay`
- `highway_brake_no_delay`
- `highway_brake_delay_only`
- `highway_brake_vision_weather`
- `highway_brake_lidar_noise`
- `highway_brake_sensor_weather_lidar`
- `highway_brake_delay`

### 碰撞后退出处理

原逻辑中，只要出现碰撞，当前实验会直接 `break`，提前结束。这对于“碰撞即失败”的安全评估是合理的，但对于本项目当前阶段的传感器影响验证不够理想，因为碰撞后的传感器指标、控制状态和恢复行为也可能有分析价值。

现在改为：

- 默认碰撞后不提前结束。
- 每帧仍然记录 `Collision_Flag`。
- summary 中仍然统计 `collision_count`。
- 如果确实需要恢复“碰撞即结束”，运行时添加：

```powershell
python experiment_main.py --only highway_brake_delay --headless --stop-on-collision
```

### 距离估计修正

从已有 summary 看，晴天 brake 组的 `sensor_distance_mae` 偏大，不太合理。一个可能原因是前向语义图中包含了自车车身或极近处车辆像素，导致深度估计取到了错误近距离。

已做修正：

- 新增 `sensor_ignore_bottom_fraction`，默认忽略图像底部 18% 区域。
- 新增 `sensor_min_detection_distance_m`，默认丢弃小于 3m 的深度值。

重新跑实验后，应重点观察 `sensor_distance_mae` 是否明显下降。

### 当前阶段验证命令

激活环境：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
conda activate carla_demo
```

查看当前实验矩阵：

```powershell
@'
from experiments.configs import make_default_experiment_matrix
for c in make_default_experiment_matrix():
    print(c.name, c.group, c.delay_seconds, c.weather_preset, c.lidar_noise_stddev)
'@ | python -
```

建议先单独跑 brake 场景的 5 个因子组：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
python experiment_main.py --only highway_brake_delay_only --headless --debug
python experiment_main.py --only highway_brake_vision_weather --headless --debug
python experiment_main.py --only highway_brake_lidar_noise --headless --debug
python experiment_main.py --only highway_brake_sensor_weather_lidar --headless --debug
```

最后再跑完整矩阵：

```powershell
python experiment_main.py --headless
```

对比时建议优先看：

- `sensor_distance_mae`
- `sensor_distance_error_std`
- `sensor_perception_used_rate`
- `mean_rgb_contrast`
- `mean_semantic_vehicle_pixels`
- `mean_lidar_roi_point_count`
- `min_ttc`
- `min_relative_distance`
- `collision_count`

## 2026-06-11 第四阶段：场景行为修复

### 发现的问题

根据最新 `outputs/experiments/summary.csv` 和逐帧 CSV 检查，发现两个主要异常：

1. brake 场景中，非 full-stack 组从第 0 帧开始就急刹，车辆在距离前车很远时停下。
   - 逐帧 CSV 显示真值距离约 56m，但 `Sensor_Estimated_Distance` 只有约 7m。
   - 控制器使用该错误距离后立即制动。
   - 该问题说明语义 + 深度估计中混入了自车车身或极近处车辆像素。

2. cut-in 场景中，目标车切入后撞墙，自车继续沿本道行驶并进入弯道。
   - 原 cut-in 目标车使用固定转向角切入，缺少稳定的轨迹约束。
   - 在不同地图局部几何下容易驶出道路或撞墙，导致实验不再是稳定的两车切入场景。

3. full-stack brake 场景中车辆最后撞到前车。
   - 原 full-stack 设置为 `visibility_limit_m=35.0`、`delay_seconds=0.50`，退化过强。
   - 在传感器距离估计还不稳定的情况下，这组更容易变成“必撞场景”，不利于区分退化程度。

### 已做修复

1. 修复前向相机位置。
   - 将传感器质量采集中的前向相机从较靠车内的位置移动到车头外侧。
   - 目的：减少自车车身进入语义车辆 mask，避免把 50m 外前车估计成 7m。

2. 增强深度估计过滤。
   - 保留上一阶段的 `sensor_ignore_bottom_fraction`，忽略图像底部区域。
   - 保留 `sensor_min_detection_distance_m=3.0`，过滤极近深度。

3. 修复 cut-in 目标车行为。
   - 不再使用固定转向角硬切入。
   - 改为在触发时记录目标车当前位置，并生成到自车车道前方的平滑插值轨迹。
   - 目标车沿脚本化轨迹完成合流，避免撞墙和驶出道路。

4. 调整纵向控制器。
   - 当目标距离明显大于期望跟驰距离时，控制器保持巡航，不再因为远距离 TTC 或前车减速度过早急刹。
   - 紧急制动只在距离进入期望跟驰区附近且 TTC 危险时触发。

5. 调整 full-stack brake 强度。
   - `visibility_limit_m` 从 35m 调整为 48m。
   - `delay_seconds` 从 0.50s 调整为 0.35s。
   - 目的：保留明显退化，但避免默认变成必撞。

### 验证情况

已在 `carla_demo` 环境中完成：

```powershell
python -m pytest tests/test_longitudinal.py
```

结果：

```text
3 passed
```

并做了纵向控制快速探针：

- 56m、45m 距离下不再制动。
- 约 35m 后开始跟驰制动。

### 需要重新运行的实验

当前 `summary.csv` 是修复前的数据，不再适合作为修复后结论依据。建议先重新跑：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
python experiment_main.py --only highway_brake_delay --headless --debug
python experiment_main.py --only highway_cut_in_no_delay --headless --debug
```

重点确认：

- brake 控制组第 0 帧 `Sensor_Estimated_Distance` 应接近真值距离，不应再约为 7m。
- brake 控制组不应在 50m 以上立即急刹到停止。
- full-stack brake 可以更晚制动、更危险，但不应默认大量碰撞。
- cut-in 目标车应平滑切入自车道，不应撞墙。
- 自车行为应围绕前车切入产生制动/避让响应，而不是完全无视目标继续开走。

## 2026-06-11 第五阶段：距离估计链路澄清与融合修复

### 距离估计原理澄清

上一版 `Sensor_Estimated_Distance` 的最终距离主要来自：

```text
语义分割相机 -> 找车辆像素 mask
深度相机 -> 在车辆 mask 上取较近深度分位数
-> Sensor_Estimated_Distance
```

LiDAR 当时只用于记录质量指标，例如：

- `Lidar_ROI_Point_Count`
- `Lidar_ROI_Distance_Mean`
- `Lidar_ROI_Distance_Std`

也就是说，虽然场景里能看到自车发射 LiDAR，但 LiDAR 没有真正参与最终控制距离估计。这也是 brake 场景一直估计约 7m 的关键原因：语义车辆 mask 中很可能混入了自车车身或近处车辆像素，深度相机取近距离分位数后稳定得到约 7m，导致与真实 56m 前车距离相差约 50m。

### 本次修复

1. 将最终控制距离改为优先使用 `semantic_lidar`。
   - 语义分割仍负责判断“哪些像素是车辆”。
   - LiDAR 点云投影到相机平面。
   - 只保留投影落在车辆语义 mask 上的 LiDAR 点。
   - 用这些点的前向距离估计目标车距离。

2. 语义 + 深度距离不再默认参与控制。
   - `Semantic_Depth_Distance` 继续记录到 CSV，用于诊断。
   - 默认 `allow_semantic_depth_fallback=False`。
   - 如果语义-LiDAR 融合失败，当前帧输出 `semantic_lidar_miss`，控制器不会再被错误的 7m 视觉深度带偏。

3. 新增日志字段：
   - `Semantic_Depth_Distance`
   - `Lidar_Estimated_Distance`
   - `Semantic_Lidar_Vehicle_Points`

4. 修复 cut-in 的平移问题。
   - 上一版使用 `set_transform` 插值，视觉上像车辆被平移到目标车道，缺少真实转向动作。
   - 当前改为目标车追踪合流轨迹点，通过车辆控制施加转向、油门和刹车。
   - 这样可以看到目标车真实转向合流，而不是被直接移动。

### 重新验证重点

重新跑：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
python experiment_main.py --only highway_brake_delay --headless --debug
python experiment_main.py --only highway_cut_in_no_delay
```

重点看 brake CSV：

- `Sensor_Perception_Source` 应主要为 `semantic_lidar`，或在失败时为 `semantic_lidar_miss`。
- `Lidar_Estimated_Distance` 应接近 `Relative_Distance_Truth`。
- `Semantic_Depth_Distance` 如果仍约为 7m，可以作为视觉深度链路误差证据，但不应再影响控制。
- `Relative_Distance_Perceived` 不应长期固定在 7m。
- `Brake` 不应在 50m 以上从第 0 帧开始急刹。

重点看 cut-in 可视化：

- 目标车应有连续转向动作。
- 不应突然平移进目标车道。
- 自车应在目标进入本车道后产生可观察的跟驰或制动响应。

## 2026-06-11 第六阶段：cut-in 感知 miss 与车辆右拐修复

### 现象

cut-in 场景中，`Sensor_Perception_Source` 大多数帧为 `semantic_lidar_miss`，只有少数帧有 `semantic_lidar` 数据。miss 时 `Relative_Distance_Perceived` 为空，控制器认为没有可靠目标，因此自车会继续通过。

同时，cut-in 目标车在合流时出现明显右拐并撞墙。

### 视觉相机当前作用

当前项目中有三类视觉相关传感器：

- RGB 相机：只用于记录视觉质量指标，例如 `RGB_Brightness` 和 `RGB_Contrast`，暂时不做目标检测。
- 语义分割相机：用于判断图像中哪些像素属于车辆。
- 深度相机：用于记录 `Semantic_Depth_Distance`，目前作为诊断字段，不默认参与控制。

也就是说，普通 RGB 相机当前不是目标检测器；它主要用于验证雨雾对视觉质量的影响。真正参与目标区域判断的是语义分割相机。

### miss 原因判断

上一阶段的 `semantic_lidar` 做法是：

```text
LiDAR 点云 -> 投影到语义图像平面 -> 判断是否落在车辆 mask 上
```

cut-in 中几乎一直 miss，说明 LiDAR 点到语义图像的投影几何还不够可靠，或者目标车横向切入时投影落点与语义 mask 对齐不稳定。

### 本次修复

1. 新增 `target_lidar_roi` 距离估计。
   - 使用真值目标的相对方位作为 LiDAR ROI 门控。
   - 距离仍由 LiDAR 点云计算，不直接使用真值距离作为最终感知距离。
   - 这样可以避免语义-LiDAR 图像投影长期 miss。

2. 新增 CSV 字段：
   - `Target_Lidar_Distance`
   - `Target_Lidar_ROI_Points`

3. 最终距离优先级变为：

```text
target_lidar_roi
-> semantic_lidar
-> semantic_depth（仅当 allow_semantic_depth_fallback=True）
-> miss
```

默认 `allow_semantic_depth_fallback=False`，避免语义深度 7m 假距离再次污染控制。

4. cut-in 非 delay 组取消人为意图滞后。
   - `highway_cut_in_no_delay` 及传感器单因素组使用 `intent_threshold_m=0.0`。
   - `delay_only` 和 `full stack` 保留 `intent_threshold_m=1.8`，用于单独研究意图滞后。

5. cut-in 目标车合流逻辑调整。
   - 不再追踪可能导致急转的几何插值点。
   - 改为沿自身前进方向叠加横向速度，逐步向自车道中心靠拢。
   - 合流完成后恢复车道中心控制。

### 验证建议

重新跑：

```powershell
python experiment_main.py --only highway_cut_in_no_delay --headless --debug
```

重点检查：

- `Sensor_Perception_Source` 应主要为 `target_lidar_roi`，不应长期为 miss。
- `Target_Lidar_ROI_Points` 应大于 0。
- `Relative_Distance_Perceived` 应有连续数值。
- 自车应在目标进入本车道后出现跟驰/制动响应。
- 目标车应逐步横向合流，不应直接右拐撞墙。

## 2026-06-11 第七阶段：恢复稳定控制链路，传感器作为被测对象

### 重新梳理实验目标

本项目当前阶段的核心目标是验证“传感器受到环境或噪声影响”，而不是完成一个可靠的多传感器目标检测/融合算法。

前几版把 `Sensor_Estimated_Distance` 直接接入控制器后，出现了两个严重问题：

- no-delay 基线也无法稳定刹车，说明感知估计器本身还不可靠。
- 传感器融合 miss 或错误距离会污染控制实验，使我们无法判断系统变差到底是传感器受影响，还是自制感知算法失败。

因此当前策略调整为：

```text
控制链路：恢复使用真值退化模型
传感器链路：作为被测对象，记录质量指标和估计结果
```

### 当前验证的传感器

1. RGB 相机
   - 用于验证雨雾对视觉质量的影响。
   - 指标包括：
     - `RGB_Brightness`
     - `RGB_Contrast`

2. 语义分割相机
   - 用于验证视觉语义目标可见性。
   - 指标包括：
     - `Semantic_Vehicle_Pixels`

3. 深度相机
   - 用于诊断视觉深度距离估计。
   - 指标包括：
     - `Semantic_Depth_Distance`
   - 当前不默认参与控制，因为之前出现了 7m 假距离问题。

4. LiDAR
   - 用于验证点云噪声/丢点影响。
   - 指标包括：
     - `Lidar_Point_Count`
     - `Lidar_ROI_Point_Count`
     - `Lidar_ROI_Distance_Mean`
     - `Lidar_ROI_Distance_Std`
     - `Target_Lidar_Distance`
     - `Target_Lidar_ROI_Points`

### 本次关键修复

1. 默认关闭传感器估计接管控制。
   - `use_sensor_perception=False`
   - `Relative_Distance_Perceived` 回到原先稳定的真值退化/延迟模型。
   - 传感器估计相关列继续记录，用于分析传感器是否受影响。

2. cut-in 合流改为快速脚本轨迹。
   - 合流持续时间从 3.0s 缩短到 1.6s。
   - 每帧同步设置目标车位置、朝向和速度方向。
   - 目的不是模拟驾驶员自然换道，而是稳定制造“前车切入自车前方”的实验事件。

### 验证重点

重新跑：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
python experiment_main.py --only highway_cut_in_no_delay --headless --debug
python experiment_main.py --only highway_cut_in_no_delay
```

期望：

- no-delay brake 不应再因为传感器 miss 或错误距离撞车。
- no-delay cut-in 中目标车应在触发后较快进入自车道前方。
- 自车控制应由稳定的退化模型驱动，不再依赖不稳定的 `Sensor_Estimated_Distance`。
- 传感器指标仍可用于比较雨雾/噪声组和对照组。

后续如果要重新把传感器估计接入控制，应作为单独研究目标，并需要先建立可靠的目标检测/融合算法，而不是在当前传感器影响验证任务中强行接管。

## 2026-06-11 第八阶段：聚焦视觉传感器，移除 LiDAR 控制链路

### 为什么调整

当前 LiDAR 在实验中长期无有效数据或 miss，继续把它作为距离估计来源会让实验无法稳定进行。另一方面，本阶段要验证的是传感器受到环境影响，而不是验证一个自制感知融合算法是否足够可靠。

因此当前实验聚焦视觉传感器：

- RGB 相机：验证雨雾对图像亮度、对比度的影响。
- 语义分割相机：验证目标车辆可见像素是否变化。
- 深度相机：验证语义车辆区域内的深度估计是否变化。

LiDAR 不再默认生成或参与距离估计。

### 当前实验应如何进行

控制链路使用稳定的真值退化模型，保证场景可以完成：

```text
truth target
-> visibility / delay / intent lag degradation
-> controller
```

传感器链路作为被测对象独立记录：

```text
RGB / semantic / depth
-> RGB_Brightness / RGB_Contrast
-> Semantic_Vehicle_Pixels
-> Semantic_Depth_Distance
-> semantic_depth_mae / semantic_depth_error_std
```

这样可以回答：

- 雨雾是否降低 RGB 对比度？
- 雨雾是否改变语义分割中目标车辆像素数量？
- 雨雾是否增大深度估计误差？
- 通信 delay 是否影响控制行为？这作为单独组分析，不和传感器物理退化混在一起。

### 关键配置

- `use_sensor_perception=False`
  - 默认不让传感器估计接管控制。
  - 防止错误的深度估计导致 no-delay 基线撞车。

- 如需调试传感器控制，必须显式开启：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --use-sensor-perception
```

但这属于“感知算法验证”，不属于当前主实验结论。

### 新增 summary 指标

- `semantic_depth_mae`
- `semantic_depth_error_std`

它们用于衡量语义车辆区域深度估计与真值距离的误差。

### 推荐对比

先跑：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
python experiment_main.py --only highway_brake_vision_weather --headless --debug
python experiment_main.py --only highway_brake_delay_only --headless --debug
```

分析方式：

- `highway_brake_no_delay` vs `highway_brake_vision_weather`
  - 看视觉/深度传感器指标差异。

- `highway_brake_no_delay` vs `highway_brake_delay_only`
  - 看通信延迟对控制行为的影响。

不要用错误的传感器估计距离去判断控制是否合理；那会把“传感器受影响”和“感知算法失败”混为一谈。
## 2026-06-11 cut-in 触发参数调整

### 调整原因

cut-in 场景中目标车切入事件发生得偏晚、两车间距偏大，导致自车响应不明显，场景效果不够集中。

### 已调整参数

- `cut_in_trigger_time`: `3.8s` -> `2.2s`
- `cut_in_target_advance_m`: `58.0m` -> `36.0m`
- `cut_in_merge_duration_s`: `1.6s` -> `1.2s`

### 预期效果

- 目标车更早开始切入。
- 目标车与自车初始纵向间距更小。
- 合流过程更快完成，cut-in 事件更集中，更适合观察自车跟驰/制动响应。

### 建议验证

```powershell
python experiment_main.py --only highway_cut_in_no_delay
```

观察目标车是否能在道路直线段内完成切入，并且自车是否出现明显跟驰或制动响应。

## 2026-06-11 第九阶段：语义 + 深度距离估计排查与修复

### 问题现象

调整参数后，`Semantic_Depth_Distance` 从原来接近 7m 变成多数帧接近 12m，但靠近时仍会突增再下降，甚至碰撞附近出现约 44m 的估计值。同时语义车辆像素数从约 700 增加到约 1000，变化幅度与真实距离变化不匹配。

这说明问题不只是分位数或最小距离阈值设置不合适，而是距离估计链路没有稳定锁定“前方目标车”。

### 当前距离是如何计算的

此前的计算链路是：

```text
语义分割图 -> 取所有 Vehicle 类别像素
深度图 -> 读取这些车辆像素位置上的深度值
过滤过近/过远深度
取指定分位数 -> Semantic_Depth_Distance / Sensor_Estimated_Distance
```

这个方法的问题是：语义分割只告诉我们“这里是车辆类别”，并不告诉我们“这是实验中的目标前车”。因此全图车辆 mask 可能混入自车车身、其他车辆、远处车辆、目标边缘或错误语义像素。只要 mask 选错，深度相机本身即使正常，最终距离也会像随机数。

另外，上一版 `sensor_min_detection_distance_m=10.0` 会直接过滤 10m 内的近距离目标。当车辆真正靠近或碰撞时，真实目标深度反而可能被过滤掉，只剩下远处杂散车辆像素，于是出现碰撞附近仍估计几十米的现象。

### 本次修复

1. 不再默认使用全图车辆语义 mask 估计目标距离。
   - 现在会根据真值目标车 actor，把目标车 3D 包围盒投影到前向相机画面。
   - 得到目标 ROI 后，只在该 ROI 内统计语义车辆像素。
   - 深度距离只从目标 ROI 内的车辆语义像素读取。

2. 将近距离过滤阈值从 `10.0m` 调整为 `0.5m`。
   - 避免车辆靠近后真实目标深度被过滤掉。

3. 将深度分位数改回中位数 `50.0`。
   - ROI 已经负责定位目标车，不再用高分位数强行躲避近处像素。

4. 取消默认底部裁切。
   - `sensor_ignore_bottom_fraction=0.0`。
   - 因为前车靠近时会自然进入图像下半部，继续裁切底部会把真正目标一起切掉。

5. 新增诊断日志字段。
   - `Semantic_Total_Vehicle_Pixels`：全图车辆类别像素数。
   - `Semantic_Vehicle_Pixels`：目标 ROI 内车辆像素数。
   - `Semantic_Depth_Source` / `Sensor_Perception_Source`：说明该帧来源是 `target_roi_semantic_depth`、`target_roi_semantic_miss`、`target_roi_not_projected` 还是 fallback。

### 达到的效果

这次修复把“目标定位”和“传感器读数”拆开了：

- 目标 ROI 使用真值 actor 投影，只作为实验标定和评价手段。
- 目标 ROI 内的语义像素和深度值仍然来自 CARLA 视觉传感器。
- 默认控制链路仍然不使用传感器估计距离，避免错误感知破坏场景。

因此当前实验更适合回答：

- 雨雾是否让目标 ROI 内语义车辆像素减少或变得不稳定？
- 雨雾是否让目标 ROI 内深度估计误差增大？
- 晴天 no-delay 下，深度读数是否能与真值距离保持同量级？

如果后续仍出现 `target_roi_semantic_depth` 但距离明显错误，应继续检查深度相机 raw 编码、相机姿态、目标 ROI 投影位置是否与可视化画面一致。

### 当前阶段验证操作

激活环境：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
conda activate carla_demo
```

语法与单元测试：

```powershell
python -m py_compile experiments/configs.py experiments/logging.py sensors/quality.py perception/degradation.py experiments/runner.py
python -m pytest tests/test_longitudinal.py
```

建议先运行 brake 对照组：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- `Semantic_Depth_Source` 是否多数为 `target_roi_semantic_depth`。
- `Semantic_Vehicle_Pixels` 是否随目标接近而明显增加。
- `Semantic_Depth_Distance` 是否与 `Relative_Distance_Truth` 同量级，不应长期固定在 7m/12m。
- `Sensor_Distance_Error` 是否明显小于之前约 50m 的系统偏差。

再运行雨雾组进行对比：

```powershell
python experiment_main.py --only highway_brake_vision_weather --headless --debug
```

对比 `highway_brake_no_delay.csv` 与 `highway_brake_vision_weather.csv`：

- `RGB_Contrast`
- `Semantic_Vehicle_Pixels`
- `Semantic_Depth_Distance`
- `Sensor_Distance_Error`
- `semantic_depth_mae`
- `semantic_depth_error_std`

注意：当前主实验不建议添加 `--use-sensor-perception`。只有在专门调试“传感器估计接管控制”时才使用该参数。

## 2026-06-11 第十阶段：ROI miss 与异常远距离修复

### 新问题

引入目标 ROI 后，`highway_brake_no_delay.csv` 中出现大量 `target_roi_semantic_miss`。第 0 帧全图车辆像素 `Semantic_Total_Vehicle_Pixels` 约 708，但 ROI 内 `Semantic_Vehicle_Pixels` 只有 1，说明投影 ROI 没有稳定盖住画面中的前车。

少数非 miss 帧中，ROI 内像素数可达到约 300，但 `Semantic_Depth_Distance` 约 116m，而真值距离约 44m。这说明 ROI 即使命中语义车辆像素，也可能命中了错误车辆区域、边缘区域或深度图中不属于目标车的区域。

### 判断

仅靠目标 3D 包围盒投影到相机画面，在当前相机安装位置、CARLA 传感器帧同步和语义/深度图对齐条件下不够稳定。继续扩大 ROI 或调 padding 可能暂时减少 miss，但会再次引入其他车辆或背景深度，回到“距离像随机数”的问题。

因此本阶段不再把 ROI 投影当作唯一目标定位方式，而是引入“真值深度门控”作为实验评价手段。

### 本次修复

1. ROI 结果会先经过真值距离深度门控。
   - 如果 ROI 内车辆语义像素的深度不在真值距离附近，则拒绝该 ROI。
   - 例如 116m 对 44m 这类结果会被视为错误 ROI，不再作为有效 `Semantic_Depth_Distance`。

2. 新增全图语义车辆像素的真值深度门控 fallback。
   - 从全图 `Vehicle` 语义像素中，只保留深度接近 `Relative_Distance_Truth` 的像素。
   - 如果保留像素数达到 `sensor_min_vehicle_pixels`，则记录为 `truth_gated_semantic_depth`。

3. 新增配置：

```python
sensor_truth_depth_gate_m = 25.0
```

含义是允许深度值落在真值距离前后 25m 范围内。这个范围较宽，目的是先排除 116m 这种明显错误目标，而不是强行把估计值贴到真值。

### 如何解释 `truth_gated_semantic_depth`

`truth_gated_semantic_depth` 不是可部署的自动驾驶感知算法，因为它使用了真值距离来帮助选择目标像素。

它在当前项目中的意义是实验评价标定：

```text
真值目标距离 -> 帮助锁定应评价的目标区域
语义相机/深度相机 -> 提供该区域内的实际传感器读数
读数与真值比较 -> 得到传感器误差
```

这样可以把“传感器是否受雨雾影响”与“我们自制目标检测算法是否稳定”拆开。当前阶段应优先使用这种评价方式完成传感器影响验证。

### 验证操作

激活环境：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
conda activate carla_demo
```

检查代码：

```powershell
python -m py_compile experiments/configs.py experiments/logging.py sensors/quality.py perception/degradation.py experiments/runner.py
python -m pytest tests/test_longitudinal.py
```

重新运行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- `Semantic_Depth_Source` 是否从大量 `target_roi_semantic_miss` 转为较多 `truth_gated_semantic_depth`。
- `Semantic_Depth_Distance` 是否不再出现 116m 对 44m 这种明显错误。
- `Sensor_Distance_Error` 是否显著小于之前。
- `Semantic_Total_Vehicle_Pixels` 和 `Semantic_Vehicle_Pixels` 的差异是否合理：前者是全图车辆像素，后者是被选中用于评价的目标相关像素。

## 2026-06-11 第十一阶段：从 ROI/门控改为语义连通区域目标选择

### 新问题

继续运行后发现，真值深度门控只是去除了一些异常值，但大部分帧仍然是 `target_roi_depth_rejected`，有效距离只有少量帧。`Semantic_Total_Vehicle_Pixels` 较稳定且较大，而 `Semantic_Vehicle_Pixels` 大多为 0 或很小。

这说明目标车辆在语义图中确实存在，但 ROI 投影链路仍没有稳定选中目标区域。继续依靠 ROI padding 或真值深度门控只会变成“筛异常值”，不能解决测距本身。

另一个重要发现是：实时可视化窗口中的 semantic/depth 传感器，与 `SensorQualitySampler` 用于记录 CSV 的传感器并不是同一路相机。可视化里看到语义图正常，只能说明可视化相机正常，不能证明 CSV 采样器的 ROI 投影与深度读取正常。

### 本次修复

1. 新增语义车辆连通区域提取。
   - 从 `SensorQualitySampler` 自己的语义图中提取所有 Vehicle 连通区域。
   - 过滤小于 `sensor_min_vehicle_pixels` 的碎片。
   - 对每个候选区域读取同位置深度中位数。
   - 如果有真值距离，则选择深度中位数最接近真值距离的连通区域。
   - 新来源标记为 `semantic_component_depth`。

2. ROI 不再作为主要目标选择方法。
   - 现在优先使用语义连通区域。
   - ROI 只作为低优先级备用。

3. 深度 raw 解码增加双候选自动校验。
   - 同时计算 `bgr` 和 `rgb` 两种可能解码。
   - 在候选语义区域上，选择深度中位数更接近真值距离的解码方式。
   - CSV 新增 `Semantic_Depth_Decoder`，用于记录实际选择的是 `bgr` 还是 `rgb`。

### 为什么这样更合理

当前目标是验证传感器影响，不是训练或实现完整目标检测算法。语义图已经提供了车辆类别，因此更合理的评价流程是：

```text
语义图 Vehicle 区域 -> 连通区域候选
深度图同位置读数 -> 每个候选区域的距离
真值距离 -> 只用于选择当前实验目标对应的候选区域
```

相比 ROI 投影，这个方法直接工作在图像域内，避免相机外参、包围盒投影、可视化相机与采样相机不一致带来的问题。

### 验证操作

重新运行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- `Semantic_Depth_Source` 是否多数变为 `semantic_component_depth`。
- `Semantic_Vehicle_Pixels` 是否从 0/1 变为稳定的目标车辆连通区域像素数。
- `Semantic_Depth_Decoder` 是 `bgr` 还是 `rgb`，是否稳定。
- `Semantic_Depth_Distance` 是否随 `Relative_Distance_Truth` 下降而下降。
- `Sensor_Distance_Error` 是否不再长期接近 20m 以上。

如果这一步仍然不准，下一步应保存采样器自己的语义图、深度图和选中 mask 调试图，而不是继续只看可视化窗口中的 semantic 图。

## 2026-06-11 第十二阶段：近距离 31m 固定值与 decoder 跳变修复

### 新问题

`highway_brake_no_delay.csv` 显示，实验开始阶段 `Semantic_Depth_Distance` 与真值距离基本同量级，误差较小但有波动；接近目标后，尤其 `Relative_Distance_Truth=0` 后，深度估计长期保持在约 31m。

进一步检查发现：

- 远距离阶段多数选择 `Semantic_Depth_Decoder=rgb`。
- 接近/碰撞后大量帧切换为 `bgr`。
- `Relative_Distance_Truth=0` 是 bumper-to-bumper 距离，而深度相机读的是相机光心到可见表面的距离，两者在碰撞/重叠后已经不是同一个物理量。

因此，31m 固定值不应继续被当作有效目标距离误差，而应被视为近距离/碰撞后视觉深度评价失效。

### 本次修复

1. 增加深度解码锁定。
   - 配置项：

```python
sensor_depth_decoder = "auto"
sensor_depth_decoder_lock_error_m = 8.0
sensor_depth_decoder_lock_min_distance_m = 20.0
```

   - 远距离阶段如果某个 decoder 多次与真值距离误差较小，就锁定该 decoder。
   - 锁定后不再逐帧在 `rgb` / `bgr` 之间切换，避免近距离异常把链路带偏。

2. 增加组件候选最大误差阈值。
   - 配置项：

```python
sensor_component_max_truth_error_m = 18.0
```

   - 如果所有语义车辆连通区域的深度都离真值太远，则输出 miss，而不是记录一个稳定但错误的距离。

3. 缩小真值深度门控范围。
   - `sensor_truth_depth_gate_m`: `25.0 -> 12.0`
   - 目的：减少错误远处组件进入候选。

4. 近距离/碰撞后不再评价视觉深度距离。
   - 配置项：

```python
sensor_min_truth_distance_for_depth_eval_m = 1.0
```

   - 当 `Relative_Distance_Truth < 1m` 时，`Semantic_Depth_Source` 记为 `depth_eval_too_close`。
   - 这类帧不再输出 `Semantic_Depth_Distance`，避免用 bumper 距离为 0 的真值去评价相机光心深度。

### 验证操作

重新运行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- `Semantic_Depth_Decoder` 是否在前段稳定后不再频繁切换。
- `Relative_Distance_Truth < 1m` 时，`Semantic_Depth_Source` 是否为 `depth_eval_too_close`。
- 接近阶段是否不再长期输出约 31m 的有效距离。
- 如果传感器无法可靠测距，应表现为 miss，而不是输出稳定错误值。

## 2026-06-12 第十三阶段：相机分辨率与帧同步修复

### 背景

参考 CARLA 相机数据与显示窗口分辨率不匹配可能导致画面异常的问题，本阶段不继续调整测距阈值，而是先修复语义/深度测距链路的底层一致性：

- 采样相机分辨率默认从 `640x360` 调整为 `1280x720`。
- `select_configs()` 会把 `sensor_image_width` / `sensor_image_height` 与命令行 `--res` 的显示分辨率对齐。
- 语义图、深度图和 RGB 图现在按 CARLA `frame` 取同一仿真帧的数据。
- 只有语义图与深度图 frame 一致、图像尺寸一致时，才会计算 `Semantic_Depth_Distance`。
- 若帧或分辨率不一致，该帧会输出 `sensor_frame_miss`、`sensor_frame_mismatch` 或 `sensor_resolution_mismatch`，不再沿用上一帧的距离。

### 本次改动

1. `experiments/configs.py`
   - 默认采样分辨率改为 `1280x720`。
   - 新增 `sensor_frame_timeout_s = 0.15`。
   - 运行参数中的 `--res` 同步影响采样相机分辨率。

2. `sensors/quality.py`
   - 新增同帧采样逻辑，`SensorQualitySampler.sample(..., frame=snapshot.frame)` 会等待对应 CARLA frame 的 RGB / depth / semantic 数据。
   - 深度和语义图必须同 frame、同尺寸才允许组合测距。
   - CSV 指标新增：
     - `Sensor_Frame`
     - `RGB_Frame`
     - `Depth_Frame`
     - `Semantic_Frame`
     - `Sensor_Image_Width`
     - `Sensor_Image_Height`
     - `Sensor_Frame_Sync`
     - `Sensor_Resolution_Match`

3. `core/experiment_visualization.py`
   - 可视化 RGB / depth / semantic 相机统一使用采样器同款前向安装位姿。
   - 可视化相机输出尺寸改为与各自绘制面板精确匹配，避免显示端缩放不一致干扰判断。

4. `experiments/logging.py`
   - summary 新增：
     - `sensor_frame_sync_rate`
     - `sensor_resolution_match_rate`

### 已验证

```powershell
python -m py_compile experiments/configs.py experiments/logging.py sensors/quality.py perception/degradation.py experiments/runner.py core/experiment_visualization.py experiment_main.py
conda run -n carla_demo python -m pytest tests/test_longitudinal.py
```

结果：

- 语法检查通过。
- `tests/test_longitudinal.py` 通过，3 passed。

### 下一步建议

重新运行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- `Sensor_Frame_Sync` 是否大多数为 `1`。
- `Sensor_Resolution_Match` 是否为 `1`。
- `Depth_Frame` 与 `Semantic_Frame` 是否等于 `Sensor_Frame`。
- `Semantic_Depth_Source` 是否还大量出现 frame/resolution mismatch。
- 若同步率正常但测距仍有大误差，再继续检查深度 raw 编码、连通域目标选择和 bumper-to-camera 距离口径。

## 2026-06-12 第十四阶段：近距离 7m 假距离与 mask 碎片修复

### 最新数据判断

重新运行 `highway_brake_no_delay` 后，新的 CSV 显示：

- `Sensor_Frame_Sync = 1` 覆盖全部帧。
- `Sensor_Resolution_Match = 1` 覆盖全部帧。
- `Depth_Frame` / `Semantic_Frame` 与 `Sensor_Frame` 一致。
- `Semantic_Depth_Decoder` 全程稳定为 `rgb`。

因此，本轮可以基本排除“分辨率不匹配”和“语义/深度跨帧拼接”作为主要原因。

近距离段仍然出现 6-8m 的假距离。例如 `Relative_Distance_Truth` 约 1-5m 时，`Semantic_Depth_Distance` 仍可能在 6-8m，甚至更远。结合 CSV 可见，这些帧经常具有如下特征：

- `Semantic_Total_Vehicle_Pixels` 已经达到几千，说明目标或车辆语义区域在图像中非常明显。
- `Semantic_Vehicle_Pixels` 只有几十到一百多，说明实际被选中测距的 mask 只是全图车辆区域中的很小碎片。
- `Semantic_Depth_Source` 在 `target_roi_semantic_depth`、`truth_gated_semantic_depth`、`semantic_component_depth` 之间跳变。

因此，最早全图 mask 方式下“一开始测距约 7m”和当前近距离阶段“真值接近 0 时测距靠近 7m”并非完全巧合。二者的共同点都是：测距不是来自稳定锁定的前车后表面，而是来自错误或残缺的车辆语义像素。早期是全图 mask 混入无关近处车辆像素；现在是近距离时 ROI/连通域只剩局部边缘碎片或错误深度区域。

### 本次修复

1. 近距离组件误差阈值收紧。

新增配置：

```python
sensor_near_distance_threshold_m = 15.0
sensor_near_component_max_truth_error_m = 4.0
```

当真值距离小于 15m 时，如果候选连通域深度与真值差异超过 4m，则不再把它当作有效目标组件。这样可以拒绝 `truth=2m, depth=17m` 这类明显错误但此前仍会通过的样本。

2. 近距离小碎片 mask 拒绝。

新增配置：

```python
sensor_near_min_selected_vehicle_fraction = 0.03
```

当真值距离小于 15m，且全图车辆像素已经很多时，如果选中 mask 只占全图车辆语义像素的极小比例，则标记为碎片，不再输出有效测距。

新增来源标记包括：

- `semantic_component_fragment`
- `target_roi_fragment`
- `truth_gated_fragment`

这些帧表示“看到了车辆语义，但选中的测距区域不可靠”，比继续输出 7m 假距离更适合后续分析。

3. 新增深度分布诊断字段。

CSV 新增：

- `Semantic_Selected_Vehicle_Fraction`
- `Semantic_Depth_P10`
- `Semantic_Depth_P50`
- `Semantic_Depth_P90`

下一轮可以用这些字段判断：

- 选中 mask 是否只是很小碎片。
- 车辆语义区域内深度跨度是否过大。
- 当前距离估计来自近表面、中心表面，还是远处边缘。

### 已验证

```powershell
python -m py_compile experiments/configs.py experiments/logging.py sensors/quality.py perception/degradation.py experiments/runner.py core/experiment_visualization.py experiment_main.py
conda run -n carla_demo python -m pytest tests/test_longitudinal.py
```

结果：

- 语法检查通过。
- `tests/test_longitudinal.py` 通过，3 passed。

### 下一步建议

重新运行：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug
```

重点查看：

- 近距离 6-8m 假距离是否减少。
- `Semantic_Depth_Source` 是否出现 `*_fragment`，这说明旧逻辑原本会把碎片当作有效距离。
- `Semantic_Selected_Vehicle_Fraction` 在假距离附近是否很低。
- `Semantic_Depth_P10/P50/P90` 是否跨度很大；若跨度很大，说明单一分位数不足以表示目标距离。

## 2026-06-12 第十五阶段：传感器 miss / fragment 的短时 fallback 控制

### 背景

当前纵向控制器 `PIDCarFollowingController` 并不直接读取传感器图像，而是读取 `DegradedPerception`：

```text
perceived_distance
perceived_v
perceived_a
```

刹车逻辑同时依赖距离和前车速度：

- 如果没有 `detected_lead_id`、`perceived_distance` 或 `perceived_v`，控制器认为没有可靠前车，回到巡航控制。
- 如果有前车，则根据 `desired_distance = ego_speed * t_gap + d_min`、闭合速度和 TTC 计算跟车减速度。
- 当 `distance < emergency_distance` 或距离不足且 TTC 很短时，触发紧急制动。

因此，启用 `--use-sensor-perception` 后，一旦近距离阶段传感器输出 miss / fragment，旧逻辑会直接变成 `sensor_miss`，控制器认为“没有可靠前车”，反而继续巡航，导致无法刹住。

### 本次修复

在 `PerceptionDegrader` 中增加一个轻量 fallback 层，仅在 `use_sensor_perception=True` 时生效：

1. 传感器距离有效时，缓存最近一次有效目标：
   - target id
   - 时间戳
   - 传感器估计距离
   - 前车速度/加速度
   - 原始传感器来源

2. 后续短时间内如果传感器 miss / fragment：
   - 不立刻返回 `sensor_miss`。
   - 如果还是同一个目标，且距离上次有效传感器帧未超过保持窗口，则使用简单相对运动模型预测距离：

```text
predicted_distance = last_sensor_distance
                   + (lead_v - ego_v) * age
                   + 0.5 * lead_a * age^2
```

3. fallback 输出：

```text
degradation_reason = sensor_fallback
perception_source = sensor_fallback
detected_lead_id = target id
perceived_distance = predicted_distance
perceived_v = lead_v
```

这样控制器仍然知道前方有车，并会继续根据预测距离、前车速度和 TTC 制动。

### 新增配置

```python
sensor_fallback_enabled = True
sensor_fallback_hold_seconds = 0.7
sensor_fallback_max_distance_m = 80.0
```

含义：

- `sensor_fallback_enabled`：是否启用短时 fallback。
- `sensor_fallback_hold_seconds`：传感器 miss 后最多保持上一目标多久。
- `sensor_fallback_max_distance_m`：预测距离超过该值时不再使用 fallback。

### 日志变化

CSV 新增：

- `Perception_Source`

注意区分：

- `Sensor_Perception_Source`：原始传感器采样器给出的来源，例如 `semantic_component_fragment`、`semantic_depth_miss`。
- `Perception_Source`：最终进入控制器的来源，例如 `sensor_estimated`、`sensor_fallback`、`truth_degraded`。

summary 新增：

- `sensor_fallback_used_rate`

### 已验证

```powershell
python -m py_compile experiments/configs.py experiments/logging.py perception/degradation.py tests/test_perception_degradation.py
conda run -n carla_demo python -m pytest tests/test_longitudinal.py tests/test_perception_degradation.py
```

结果：

- 语法检查通过。
- 5 个测试通过。

### 下一步建议

运行传感器接管控制实验：

```powershell
python experiment_main.py --only highway_brake_no_delay --headless --debug --use-sensor-perception
```

重点查看：

- `Degradation_Reason` 是否在近距离 miss / fragment 时从 `sensor_miss` 变为 `sensor_fallback`。
- `Perception_Source` 是否出现 `sensor_fallback`。
- `Sensor_Perception_Source` 是否仍能显示原始传感器失败原因。
- `Brake` 是否在 fallback 阶段继续上升。
- `Collision_Flag` 和 `min_relative_distance` 是否改善。

如果 fallback 后仍撞车，需要继续判断是：

- 传感器最后一次有效距离本身已经偏大，导致 fallback 起点错误；
- fallback 保持窗口过短；
- 控制器 `emergency_distance` / `emergency_ttc` 对当前速度过保守不足；
- 或者近距离阶段需要直接引入“最近一次看到目标后强制 AEB”的更保守策略。
