from __future__ import annotations

import math
from typing import Optional, Tuple

from experiments.state import DegradedPerception, VehicleState


class PIDCarFollowingController:
    def __init__(
        self,
        cruise_speed_mps: float = 11.11,
        t_gap: float = 1.35,
        d_min: float = 6.0,
        kp: float = 0.12,
        ki: float = 0.004,
        kd: float = 0.38,
        k_speed: float = 0.55,
        max_accel_cmd: float = 2.2,
        max_decel_cmd: float = -7.5,
        throttle_rate_limit: float = 0.08,
        brake_rate_limit: float = 0.20,
        brake_deadband_accel: float = 0.25,
        emergency_distance: float = 7.0,
        emergency_ttc: float = 1.25,
        emergency_brake: float = 0.85,
        soft_ttc: float = 3.0,
        distance_hysteresis_m: float = 8.0,
        cruise_feedforward_throttle: float = 0.30,
        max_throttle: float = 0.72,
        stopped_speed_mps: float = 0.8,
    ):
        self.cruise_speed_mps = cruise_speed_mps
        self.t_gap = t_gap
        self.d_min = d_min
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.k_speed = k_speed
        self.max_accel_cmd = max_accel_cmd
        self.max_decel_cmd = max_decel_cmd
        self.throttle_rate_limit = throttle_rate_limit
        self.brake_rate_limit = brake_rate_limit
        self.brake_deadband_accel = brake_deadband_accel
        self.emergency_distance = emergency_distance
        self.emergency_ttc = emergency_ttc
        self.emergency_brake = emergency_brake
        self.soft_ttc = soft_ttc
        self.distance_hysteresis_m = distance_hysteresis_m
        self.cruise_feedforward_throttle = cruise_feedforward_throttle
        self.max_throttle = max_throttle
        self.stopped_speed_mps = stopped_speed_mps
        self.integral = 0.0
        self.last_target_id: Optional[int] = None
        self.derivative_freeze_frames = 0
        self.last_throttle = 0.0
        self.last_brake = 0.0

    def run_step(self, ego_state: VehicleState, perception: DegradedPerception, dt: float) -> Tuple[float, float]:
        target_id = perception.detected_lead_id
        if target_id != self.last_target_id:
            self.integral = 0.0
            self.derivative_freeze_frames = 5
            self.last_target_id = target_id

        has_lead = target_id is not None and perception.perceived_distance is not None and perception.perceived_v is not None
        if not has_lead:
            self.integral = decay_towards_zero(self.integral, 0.9)
            u = self._cruise_accel(ego_state.v)
        else:
            u = self._lead_accel(ego_state, perception, dt)

        throttle, brake = self._accel_to_control(u, ego_state.v)
        throttle, brake = self._apply_safety_override(ego_state, perception, throttle, brake)
        throttle, brake = self._anti_stall(ego_state, perception, throttle, brake)
        throttle = rate_limit(throttle, self.last_throttle, self.throttle_rate_limit)
        brake = rate_limit(brake, self.last_brake, self.brake_rate_limit)
        throttle, brake = exclusive_pedals(throttle, brake)
        self.last_throttle = throttle
        self.last_brake = brake
        return throttle, brake

    def _cruise_accel(self, ego_speed_mps: float) -> float:
        speed_error = self.cruise_speed_mps - ego_speed_mps
        if speed_error > -0.6:
            return clip(self.k_speed * speed_error, 0.0, self.max_accel_cmd)
        if speed_error > -2.0:
            return -0.05
        return clip(self.k_speed * speed_error, self.max_decel_cmd * 0.35, 0.0)

    def _lead_accel(self, ego_state: VehicleState, perception: DegradedPerception, dt: float) -> float:
        assert perception.perceived_distance is not None
        assert perception.perceived_v is not None

        distance = perception.perceived_distance
        lead_v = perception.perceived_v
        desired_distance = ego_state.v * self.t_gap + self.d_min
        closing_speed = ego_state.v - lead_v
        ttc = distance / closing_speed if closing_speed > 0.01 else math.inf

        if distance > desired_distance + self.distance_hysteresis_m:
            self.integral = decay_towards_zero(self.integral, 0.92)
            return self._cruise_accel(ego_state.v)

        distance_error = distance - desired_distance
        self.integral += distance_error * dt
        self.integral = clip(self.integral, -20.0, 25.0)

        derivative_term = 0.0 if self.derivative_freeze_frames > 0 else -closing_speed
        follow_accel = self.kp * distance_error + self.ki * self.integral + self.kd * derivative_term
        if perception.perceived_a is not None and perception.perceived_a < -0.5 and distance < desired_distance + 8.0:
            follow_accel += 0.25 * perception.perceived_a
        if self.derivative_freeze_frames > 0:
            self.derivative_freeze_frames -= 1

        cruise_accel = self._cruise_accel(ego_state.v)
        return clip(min(cruise_accel, follow_accel), self.max_decel_cmd, self.max_accel_cmd)

    def _accel_to_control(self, u: float, ego_speed_mps: float) -> Tuple[float, float]:
        if u >= 0.0:
            if u < 0.01 and ego_speed_mps > self.cruise_speed_mps + 0.2:
                return 0.0, 0.0
            accel_fraction = clip(u / self.max_accel_cmd, 0.0, 1.0)
            throttle = self.cruise_feedforward_throttle + accel_fraction * (
                self.max_throttle - self.cruise_feedforward_throttle
            )
            if ego_speed_mps < self.cruise_speed_mps * 0.45:
                throttle = max(throttle, 0.42)
            return clip(throttle, 0.0, self.max_throttle), 0.0
        if u > -self.brake_deadband_accel:
            return 0.0, 0.0
        return 0.0, clip(-u / abs(self.max_decel_cmd), 0.0, 1.0)

    def _apply_safety_override(
        self,
        ego_state: VehicleState,
        perception: DegradedPerception,
        throttle: float,
        brake: float,
    ) -> Tuple[float, float]:
        distance = perception.perceived_distance
        lead_v = perception.perceived_v
        if distance is None or lead_v is None:
            return throttle, brake
        closing_speed = ego_state.v - lead_v
        ttc = distance / closing_speed if closing_speed > 0.01 else math.inf
        if distance < self.emergency_distance or (distance < ego_state.v * self.t_gap + self.d_min and ttc < self.emergency_ttc):
            return 0.0, max(brake, self.emergency_brake)
        return throttle, brake

    def _anti_stall(
        self,
        ego_state: VehicleState,
        perception: DegradedPerception,
        throttle: float,
        brake: float,
    ) -> Tuple[float, float]:
        if ego_state.v > self.stopped_speed_mps:
            return throttle, brake
        distance = perception.perceived_distance
        lead_v = perception.perceived_v
        if distance is not None and lead_v is not None:
            closing_speed = ego_state.v - lead_v
            ttc = distance / closing_speed if closing_speed > 0.01 else math.inf
            if distance < self.d_min + 2.0 or ttc < self.emergency_ttc:
                return throttle, brake
        return max(throttle, 0.38), 0.0


def rate_limit(value: float, previous: float, max_delta: float) -> float:
    return clip(value, previous - max_delta, previous + max_delta)


def exclusive_pedals(throttle: float, brake: float) -> Tuple[float, float]:
    if brake > 0.02:
        return 0.0, brake
    if throttle > 0.02:
        return throttle, 0.0
    return 0.0, 0.0


def decay_towards_zero(value: float, factor: float) -> float:
    value *= factor
    if abs(value) < 0.01:
        return 0.0
    return value


def clip(value: float, low: float, high: float) -> float:
    return float(min(max(value, low), high))
