from __future__ import annotations

import collections
from dataclasses import dataclass, replace
from typing import Deque, Optional

from experiments.state import DegradedPerception, TargetVehicleState, VehicleState


@dataclass
class DegradationConfig:
    visibility_limit_m: float
    delay_seconds: float
    fps: int
    intent_threshold_m: float
    use_sensor_perception: bool = True
    target_switch_hold_frames: int = 3

    @property
    def delay_steps(self) -> int:
        return int(round(self.delay_seconds * self.fps))


class PerceptionDegrader:
    def __init__(self, config: DegradationConfig):
        self.config = config
        self.buffer: Deque[DegradedPerception] = collections.deque(maxlen=config.delay_steps + 1)
        self._confirmed_target_id: Optional[int] = None
        self._candidate_target_id: Optional[int] = None
        self._candidate_frames = 0

    @classmethod
    def from_experiment_config(cls, config):
        return cls(
            DegradationConfig(
                visibility_limit_m=config.visibility_limit_m,
                delay_seconds=config.delay_seconds,
                fps=config.fps,
                intent_threshold_m=config.intent_threshold_m,
                use_sensor_perception=(
                    getattr(config, "use_sensor_perception", True)
                    and getattr(config, "collect_sensor_metrics", False)
                ),
            )
        )

    def step(
        self,
        ego_state: VehicleState,
        target_state: Optional[TargetVehicleState],
        sensor_metrics=None,
    ) -> DegradedPerception:
        current = self._make_current_packet(ego_state, target_state, sensor_metrics)
        self.buffer.append(current)
        if self.config.delay_steps <= 0:
            return current
        if len(self.buffer) < self.buffer.maxlen:
            delayed = self.buffer[0]
        else:
            delayed = self.buffer[0]
        if delayed.degradation_reason == "visible":
            delayed = replace(delayed, degradation_reason="delayed")
        elif delayed.degradation_reason == "sensor_estimated":
            delayed = replace(delayed, degradation_reason="sensor_estimated_delayed")
        return delayed

    def _make_current_packet(
        self,
        ego_state: VehicleState,
        target_state: Optional[TargetVehicleState],
        sensor_metrics=None,
    ) -> DegradedPerception:
        if target_state is None:
            return self._empty_packet(ego_state.t, "no_target", sensor_metrics)

        is_target_changing = self._update_target_switch(target_state)
        if self._confirmed_target_id != target_state.actor_id:
            return self._empty_packet(ego_state.t, "intent_lag", sensor_metrics)

        if target_state.distance > self.config.visibility_limit_m:
            return self._empty_packet(ego_state.t, "out_of_range", sensor_metrics)

        perceived_distance = target_state.distance
        perception_source = "truth_degraded"
        degradation_reason = "visible"
        sensor_distance = self._sensor_distance(sensor_metrics)
        sensor_pixels = self._sensor_vehicle_pixels(sensor_metrics)
        sensor_used = 0
        if self.config.use_sensor_perception:
            if sensor_distance is None:
                return self._empty_packet(ego_state.t, "sensor_miss", sensor_metrics)
            perceived_distance = sensor_distance
            perception_source = self._sensor_source(sensor_metrics)
            degradation_reason = "sensor_estimated"
            sensor_used = 1

        return DegradedPerception(
            t=ego_state.t,
            detected_lead_id=target_state.actor_id,
            perceived_v=target_state.v,
            perceived_distance=perceived_distance,
            perceived_a=target_state.a,
            is_target_changing=is_target_changing,
            degradation_reason=degradation_reason,
            delay_steps=self.config.delay_steps,
            visibility_limit_m=self.config.visibility_limit_m,
            perception_source=perception_source,
            sensor_estimated_distance=sensor_distance,
            sensor_vehicle_pixels=sensor_pixels,
            sensor_perception_used=sensor_used,
        )

    def _update_target_switch(self, target_state: TargetVehicleState) -> bool:
        if self.config.intent_threshold_m <= 0:
            self._confirmed_target_id = target_state.actor_id
            return False

        if self._confirmed_target_id == target_state.actor_id:
            return False

        if abs(target_state.lateral_offset) >= self.config.intent_threshold_m:
            candidate_id = target_state.actor_id
        else:
            candidate_id = None

        if candidate_id is None:
            self._candidate_target_id = None
            self._candidate_frames = 0
            return False

        if candidate_id == self._candidate_target_id:
            self._candidate_frames += 1
        else:
            self._candidate_target_id = candidate_id
            self._candidate_frames = 1

        if self._candidate_frames >= self.config.target_switch_hold_frames:
            self._confirmed_target_id = candidate_id
            return True
        return False

    def _empty_packet(self, t: float, reason: str, sensor_metrics=None) -> DegradedPerception:
        return DegradedPerception(
            t=t,
            detected_lead_id=None,
            perceived_v=None,
            perceived_distance=None,
            perceived_a=None,
            is_target_changing=False,
            degradation_reason=reason,
            delay_steps=self.config.delay_steps,
            visibility_limit_m=self.config.visibility_limit_m,
            perception_source=self._sensor_source(sensor_metrics) if sensor_metrics else "none",
            sensor_estimated_distance=self._sensor_distance(sensor_metrics),
            sensor_vehicle_pixels=self._sensor_vehicle_pixels(sensor_metrics),
            sensor_perception_used=0,
        )

    @staticmethod
    def _sensor_distance(sensor_metrics):
        if sensor_metrics is None:
            return None
        return getattr(sensor_metrics, "sensor_estimated_distance", None)

    @staticmethod
    def _sensor_vehicle_pixels(sensor_metrics):
        if sensor_metrics is None:
            return None
        return getattr(sensor_metrics, "semantic_vehicle_pixels", None)

    @staticmethod
    def _sensor_source(sensor_metrics):
        if sensor_metrics is None:
            return "none"
        return getattr(sensor_metrics, "sensor_perception_source", "none") or "none"
