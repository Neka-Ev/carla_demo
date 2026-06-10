from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from perception.truth import compute_ttc


CSV_FIELDS = [
    "Experiment",
    "Scenario",
    "Group",
    "Frame",
    "Timestamp",
    "Ego_ID",
    "Lead_ID_Truth",
    "Lead_ID_Perceived",
    "Ego_X",
    "Ego_Y",
    "Ego_Yaw",
    "Ego_Velocity",
    "Ego_Acceleration",
    "Lead_Velocity_Truth",
    "Lead_Acceleration_Truth",
    "Relative_Distance_Truth",
    "Relative_Distance_Perceived",
    "Relative_Velocity_Truth",
    "TTC",
    "Throttle",
    "Brake",
    "Steer",
    "Is_Target_Changing",
    "Degradation_Reason",
    "Visibility_Limit_M",
    "Delay_Steps",
    "Collision_Flag",
]


class CSVLogger:
    def __init__(self, config):
        self.config = config
        self.rows: List[Dict[str, object]] = []

    def record(self, frame, ego_state, truth_target, degraded, control, collision_flag=False):
        truth_distance = truth_target.distance if truth_target is not None else None
        truth_lead_v = truth_target.v if truth_target is not None else None
        truth_lead_a = truth_target.a if truth_target is not None else None
        relative_velocity = ego_state.v - truth_lead_v if truth_lead_v is not None else None
        ttc = compute_ttc(ego_state.v, truth_lead_v, truth_distance)
        self.rows.append(
            {
                "Experiment": self.config.name,
                "Scenario": self.config.scenario,
                "Group": self.config.group,
                "Frame": frame,
                "Timestamp": ego_state.t,
                "Ego_ID": ego_state.actor_id,
                "Lead_ID_Truth": truth_target.actor_id if truth_target is not None else "",
                "Lead_ID_Perceived": degraded.detected_lead_id if degraded.detected_lead_id is not None else "",
                "Ego_X": ego_state.x,
                "Ego_Y": ego_state.y,
                "Ego_Yaw": ego_state.yaw,
                "Ego_Velocity": ego_state.v,
                "Ego_Acceleration": ego_state.a,
                "Lead_Velocity_Truth": truth_lead_v,
                "Lead_Acceleration_Truth": truth_lead_a,
                "Relative_Distance_Truth": truth_distance,
                "Relative_Distance_Perceived": degraded.perceived_distance,
                "Relative_Velocity_Truth": relative_velocity,
                "TTC": "inf" if math.isinf(ttc) else ttc,
                "Throttle": control.throttle,
                "Brake": control.brake,
                "Steer": control.steer,
                "Is_Target_Changing": int(degraded.is_target_changing),
                "Degradation_Reason": degraded.degradation_reason,
                "Visibility_Limit_M": degraded.visibility_limit_m,
                "Delay_Steps": degraded.delay_steps,
                "Collision_Flag": int(collision_flag),
            }
        )

    def save(self) -> Path:
        output_dir = Path(self.config.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        csv_path = output_dir / "{}.csv".format(self.config.name)
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)
        summary = compute_summary(self.config, self.rows)
        with (output_dir / "{}_summary.json".format(self.config.name)).open("w", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2)
        return csv_path


def compute_summary(config, rows: Iterable[Dict[str, object]]) -> Dict[str, object]:
    rows = list(rows)
    accelerations = [float_value(row["Ego_Acceleration"]) for row in rows]
    speeds = [float_value(row["Ego_Velocity"]) for row in rows]
    distances = [float_value(row["Relative_Distance_Truth"]) for row in rows]
    ttcs = [float_value(row["TTC"]) for row in rows if row["TTC"] != "inf"]
    switch_times = [float_value(row["Timestamp"]) for row in rows if int(row["Is_Target_Changing"]) == 1]
    detection_times = [
        float_value(row["Timestamp"])
        for row in rows
        if str(row["Lead_ID_Perceived"]) != ""
    ]
    valid_acc = [v for v in accelerations if v is not None]
    valid_speeds = [v for v in speeds if v is not None]
    valid_distances = [v for v in distances if v is not None]
    return {
        "experiment": config.name,
        "scenario": config.scenario,
        "group": config.group,
        "min_ttc": min(ttcs) if ttcs else None,
        "min_relative_distance": min(valid_distances) if valid_distances else None,
        "max_deceleration": min(valid_acc) if valid_acc else None,
        "max_acceleration": max(valid_acc) if valid_acc else None,
        "comfort_violation_count_abs_a_gt_2": sum(1 for v in valid_acc if abs(v) > 2.0),
        "danger_brake_count_a_lt_minus_6": sum(1 for v in valid_acc if v < -6.0),
        "collision_count": sum(int(row["Collision_Flag"]) for row in rows),
        "mean_speed": mean(valid_speeds),
        "speed_std": std(valid_speeds),
        "target_switch_time": switch_times[0] if switch_times else None,
        "first_detection_time": detection_times[0] if detection_times else None,
    }


def write_summary_csv(output_dir, summaries: Iterable[Dict[str, object]]):
    summaries = list(summaries)
    if not summaries:
        return None
    output_path = Path(output_dir) / "summary.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(summaries[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summaries)
    return output_path


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def float_value(value) -> Optional[float]:
    if value is None or value == "":
        return None
    if value == "inf":
        return math.inf
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def mean(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def std(values: List[float]) -> Optional[float]:
    if not values:
        return None
    avg = mean(values)
    return math.sqrt(sum((v - avg) ** 2 for v in values) / len(values))

