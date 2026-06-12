from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class VehicleState:
    t: float
    actor_id: int
    x: float
    y: float
    z: float
    v: float
    a: float
    yaw: float
    lane_id: int
    road_id: int
    s: float


@dataclass
class TargetVehicleState:
    t: float
    actor_id: int
    x: float
    y: float
    z: float
    v: float
    a: float
    yaw: float
    lane_id: int
    road_id: int
    s: float
    lateral_offset: float
    longitudinal_gap: float
    distance: float
    actual_lateral_offset: Optional[float] = None


@dataclass
class DegradedPerception:
    t: float
    detected_lead_id: Optional[int]
    perceived_v: Optional[float]
    perceived_distance: Optional[float]
    perceived_a: Optional[float]
    is_target_changing: bool
    degradation_reason: str
    delay_steps: int
    visibility_limit_m: float
    perception_source: str = "truth_degraded"
    sensor_estimated_distance: Optional[float] = None
    sensor_vehicle_pixels: Optional[int] = None
    sensor_perception_used: int = 0


@dataclass
class ControlCommand:
    throttle: float
    brake: float
    steer: float
