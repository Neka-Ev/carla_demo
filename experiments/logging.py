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
    "Weather_Preset",
    "Fog_Density",
    "Precipitation",
    "Wetness",
    "RGB_Brightness",
    "RGB_Contrast",
    "Semantic_Total_Vehicle_Pixels",
    "Semantic_Vehicle_Pixels",
    "Sensor_Detection_Flag",
    "Sensor_Estimated_Distance",
    "Sensor_Distance_Error",
    "Sensor_Perception_Source",
    "Perception_Source",
    "Sensor_Perception_Used",
    "Semantic_Depth_Distance",
    "Semantic_Depth_Source",
    "Semantic_Depth_Decoder",
    "Sensor_Frame",
    "RGB_Frame",
    "Depth_Frame",
    "Semantic_Frame",
    "Sensor_Image_Width",
    "Sensor_Image_Height",
    "Sensor_Frame_Sync",
    "Sensor_Resolution_Match",
    "Semantic_Selected_Vehicle_Fraction",
    "Semantic_Depth_P10",
    "Semantic_Depth_P50",
    "Semantic_Depth_P90",
]


class CSVLogger:
    def __init__(self, config):
        self.config = config
        self.rows: List[Dict[str, object]] = []

    def record(self, frame, ego_state, truth_target, degraded, control, collision_flag=False, sensor_metrics=None):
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
                "Weather_Preset": getattr(self.config, "weather_preset", ""),
                "Fog_Density": getattr(self.config, "fog_density", None),
                "Precipitation": getattr(self.config, "precipitation", None),
                "Wetness": getattr(self.config, "wetness", None),
                "RGB_Brightness": metric_value(sensor_metrics, "rgb_brightness"),
                "RGB_Contrast": metric_value(sensor_metrics, "rgb_contrast"),
                "Semantic_Total_Vehicle_Pixels": metric_value(sensor_metrics, "semantic_total_vehicle_pixels"),
                "Semantic_Vehicle_Pixels": metric_value(sensor_metrics, "semantic_vehicle_pixels"),
                "Sensor_Detection_Flag": metric_value(sensor_metrics, "sensor_detection_flag"),
                "Sensor_Estimated_Distance": degraded.sensor_estimated_distance,
                "Sensor_Distance_Error": distance_error(degraded.sensor_estimated_distance, truth_distance),
                "Sensor_Perception_Source": metric_value(sensor_metrics, "sensor_perception_source"),
                "Perception_Source": getattr(degraded, "perception_source", ""),
                "Sensor_Perception_Used": degraded.sensor_perception_used,
                "Semantic_Depth_Distance": metric_value(sensor_metrics, "semantic_depth_distance"),
                "Semantic_Depth_Source": metric_value(sensor_metrics, "semantic_depth_source"),
                "Semantic_Depth_Decoder": metric_value(sensor_metrics, "semantic_depth_decoder"),
                "Sensor_Frame": metric_value(sensor_metrics, "sensor_frame"),
                "RGB_Frame": metric_value(sensor_metrics, "rgb_frame"),
                "Depth_Frame": metric_value(sensor_metrics, "depth_frame"),
                "Semantic_Frame": metric_value(sensor_metrics, "semantic_frame"),
                "Sensor_Image_Width": metric_value(sensor_metrics, "sensor_image_width"),
                "Sensor_Image_Height": metric_value(sensor_metrics, "sensor_image_height"),
                "Sensor_Frame_Sync": metric_value(sensor_metrics, "sensor_frame_sync"),
                "Sensor_Resolution_Match": metric_value(sensor_metrics, "sensor_resolution_match"),
                "Semantic_Selected_Vehicle_Fraction": metric_value(sensor_metrics, "semantic_selected_vehicle_fraction"),
                "Semantic_Depth_P10": metric_value(sensor_metrics, "semantic_depth_p10"),
                "Semantic_Depth_P50": metric_value(sensor_metrics, "semantic_depth_p50"),
                "Semantic_Depth_P90": metric_value(sensor_metrics, "semantic_depth_p90"),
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
    sensor_detection_flags = [int_value(row.get("Sensor_Detection_Flag")) for row in rows]
    sensor_detection_flags = [v for v in sensor_detection_flags if v is not None]
    rgb_brightness = [float_value(row.get("RGB_Brightness")) for row in rows]
    rgb_contrast = [float_value(row.get("RGB_Contrast")) for row in rows]
    semantic_total_vehicle_pixels = [float_value(row.get("Semantic_Total_Vehicle_Pixels")) for row in rows]
    semantic_vehicle_pixels = [float_value(row.get("Semantic_Vehicle_Pixels")) for row in rows]
    sensor_distance_errors = [float_value(row.get("Sensor_Distance_Error")) for row in rows]
    sensor_used_flags = [int_value(row.get("Sensor_Perception_Used")) for row in rows]
    sensor_frame_sync_flags = [int_value(row.get("Sensor_Frame_Sync")) for row in rows]
    sensor_resolution_match_flags = [int_value(row.get("Sensor_Resolution_Match")) for row in rows]
    sensor_fallback_flags = [
        1 if str(row.get("Perception_Source", "")) == "sensor_fallback" else 0
        for row in rows
    ]
    semantic_depth_errors = [
        distance_error(row.get("Semantic_Depth_Distance"), row.get("Relative_Distance_Truth"))
        for row in rows
    ]
    valid_acc = [v for v in accelerations if v is not None]
    valid_speeds = [v for v in speeds if v is not None]
    valid_distances = [v for v in distances if v is not None]
    valid_rgb_brightness = [v for v in rgb_brightness if v is not None]
    valid_rgb_contrast = [v for v in rgb_contrast if v is not None]
    valid_semantic_total_vehicle_pixels = [v for v in semantic_total_vehicle_pixels if v is not None]
    valid_semantic_vehicle_pixels = [v for v in semantic_vehicle_pixels if v is not None]
    valid_sensor_distance_errors = [v for v in sensor_distance_errors if v is not None]
    valid_sensor_used_flags = [v for v in sensor_used_flags if v is not None]
    valid_sensor_frame_sync_flags = [v for v in sensor_frame_sync_flags if v is not None]
    valid_sensor_resolution_match_flags = [v for v in sensor_resolution_match_flags if v is not None]
    valid_semantic_depth_errors = [v for v in semantic_depth_errors if v is not None]
    return {
        "experiment": config.name,
        "scenario": config.scenario,
        "group": config.group,
        "weather_preset": getattr(config, "weather_preset", ""),
        "fog_density": getattr(config, "fog_density", None),
        "precipitation": getattr(config, "precipitation", None),
        "wetness": getattr(config, "wetness", None),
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
        "sensor_detection_rate": mean(sensor_detection_flags),
        "mean_rgb_brightness": mean(valid_rgb_brightness),
        "mean_rgb_contrast": mean(valid_rgb_contrast),
        "mean_semantic_total_vehicle_pixels": mean(valid_semantic_total_vehicle_pixels),
        "mean_semantic_vehicle_pixels": mean(valid_semantic_vehicle_pixels),
        "sensor_perception_used_rate": mean(valid_sensor_used_flags),
        "sensor_distance_mae": mean([abs(v) for v in valid_sensor_distance_errors]),
        "sensor_distance_error_std": std(valid_sensor_distance_errors),
        "sensor_frame_sync_rate": mean(valid_sensor_frame_sync_flags),
        "sensor_resolution_match_rate": mean(valid_sensor_resolution_match_flags),
        "sensor_fallback_used_rate": mean(sensor_fallback_flags),
        "semantic_depth_mae": mean([abs(v) for v in valid_semantic_depth_errors]),
        "semantic_depth_error_std": std(valid_semantic_depth_errors),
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


def int_value(value) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def metric_value(metrics, attr_name):
    if metrics is None:
        return None
    return getattr(metrics, attr_name, None)


def distance_error(sensor_distance, truth_distance):
    if sensor_distance is None or truth_distance is None:
        return None
    try:
        return float(sensor_distance) - float(truth_distance)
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

