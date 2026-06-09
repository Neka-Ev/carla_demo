# 最简环境配置

本文档对应当前目录下的 `main.py`，只保留运行它所需的最少依赖。

## 必需依赖

- Python 3.9
- `numpy==1.24.4`
- `pygame==2.5.2`
- CARLA Python API

## 可选依赖

- `matplotlib`
- `scipy`

这两个包在当前 `main.py` 中没有直接导入，不影响脚本运行，可以不装。

## 推荐安装方式

### 1. 创建环境

```bash
conda create -n carla python=3.9
conda activate carla
```

### 2. 安装基础包

```bash
pip install numpy==1.24.4 pygame==2.5.2
```


## 当前最简依赖文件

如果你只想用 `requirements.txt`，最简内容可以是：

```txt
numpy==1.24.4
pygame==2.5.2
```

注意：`carla` 不会通过 `pip` 直接安装，仍然需要单独配置 CARLA Python API。
