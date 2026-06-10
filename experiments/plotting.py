from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import numpy as np

from experiments.logging import float_value, read_csv_rows


plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.linewidth": 0.8,
        "lines.linewidth": 1.8,
        "figure.dpi": 150,
        "savefig.dpi": 300,
    }
)

BLUE = "#1f4e9e"
RED = "#9e1f1f"
GREY = "#666666"


def plot_all_results(output_dir):
    output_dir = Path(output_dir)
    if (
        (output_dir / "highway_cut_in_no_delay.csv").exists()
        and (output_dir / "highway_cut_in_delay.csv").exists()
    ):
        plot_cut_in(output_dir)
    if (
        (output_dir / "highway_brake_no_delay.csv").exists()
        and (output_dir / "highway_brake_delay.csv").exists()
    ):
        plot_aeb(output_dir)


def plot_cut_in(output_dir: Path):
    ideal = series_from_csv(output_dir / "highway_cut_in_no_delay.csv")
    degraded = series_from_csv(output_dir / "highway_cut_in_delay.csv")
    fig, axes = plt.subplots(2, 1, figsize=(7.0, 5.0), sharex=True)
    axes[0].plot(ideal["t"], np.array(ideal["ego_v"]) * 3.6, color=BLUE, label="No delay")
    axes[0].plot(degraded["t"], np.array(degraded["ego_v"]) * 3.6, color=RED, label="Delay + intent lag")
    axes[0].set_ylabel("Velocity (km/h)")
    axes[0].legend(frameon=False)
    axes[0].grid(True, alpha=0.25)

    axes[1].plot(ideal["t"], ideal["ego_a"], color=BLUE, label="No delay")
    axes[1].plot(degraded["t"], degraded["ego_a"], color=RED, label="Delay + intent lag")
    axes[1].axhline(2.0, color=GREY, linestyle="--", linewidth=1.0)
    axes[1].axhline(-2.0, color=GREY, linestyle="--", linewidth=1.0)
    for data, color, label in [(ideal, BLUE, "No-delay switch"), (degraded, RED, "Delayed switch")]:
        if data["switch_time"] is not None:
            axes[1].axvline(data["switch_time"], color=color, linestyle=":", linewidth=1.2)
            axes[1].text(data["switch_time"], axes[1].get_ylim()[1] * 0.85, label, color=color, rotation=90)
    axes[1].set_ylabel("Acceleration (m/s2)")
    axes[1].set_xlabel("Time (s)")
    axes[1].grid(True, alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "fig_highway_cut_in_velocity_acceleration.png")
    fig.savefig(output_dir / "fig_highway_cut_in_velocity_acceleration.pdf")
    plt.close(fig)


def plot_aeb(output_dir: Path):
    early = series_from_csv(output_dir / "highway_brake_no_delay.csv")
    late = series_from_csv(output_dir / "highway_brake_delay.csv")
    fig, ax1 = plt.subplots(figsize=(7.0, 4.0))
    ax2 = ax1.twinx()
    ax1.plot(early["t"], early["distance"], color=BLUE, label="No-delay distance")
    ax1.plot(late["t"], late["distance"], color=RED, label="Delayed distance")
    ax2.plot(early["t"], early["ego_a"], color=BLUE, linestyle="--", label="No-delay acceleration")
    ax2.plot(late["t"], late["ego_a"], color=RED, linestyle="--", label="Delayed acceleration")
    late_t = np.array(late["t"])
    late_a = np.array(late["ego_a"])
    danger = late_a < -6.0
    if danger.any():
        ax1.fill_between(late_t, 0, 1, where=danger, transform=ax1.get_xaxis_transform(), color=RED, alpha=0.12)
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Relative distance (m)")
    ax2.set_ylabel("Acceleration (m/s2)")
    ax1.grid(True, alpha=0.25)
    lines, labels = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines + lines2, labels + labels2, frameon=False, loc="best")
    fig.tight_layout()
    fig.savefig(output_dir / "fig_highway_brake_distance_acceleration.png")
    fig.savefig(output_dir / "fig_highway_brake_distance_acceleration.pdf")
    plt.close(fig)


def series_from_csv(path: Path) -> Dict[str, List[float]]:
    rows = read_csv_rows(path)
    t = [float_value(row["Timestamp"]) for row in rows]
    start = next((value for value in t if value is not None), 0.0) or 0.0
    switch_time = None
    for row in rows:
        if int(row["Is_Target_Changing"]) == 1:
            timestamp = float_value(row["Timestamp"])
            switch_time = timestamp - start if timestamp is not None else None
            break
    return {
        "t": [safe_float(value) - start for value in t],
        "ego_v": [safe_float(float_value(row["Ego_Velocity"])) for row in rows],
        "ego_a": [safe_float(float_value(row["Ego_Acceleration"])) for row in rows],
        "distance": [safe_float(float_value(row["Relative_Distance_Truth"])) for row in rows],
        "switch_time": switch_time,
    }


def safe_float(value):
    if value is None or math.isinf(value):
        return np.nan
    return float(value)
