from __future__ import annotations

import math

import numpy as np


class StanleyController:
    def __init__(
        self,
        k: float = 0.8,
        softening: float = 1.0,
        max_steer_rad: float = math.radians(35.0),
        smoothing: float = 0.65,
        min_lookahead_m: float = 4.0,
        max_lookahead_m: float = 14.0,
        lookahead_time_s: float = 0.6,
    ):
        self.k = k
        self.softening = softening
        self.max_steer_rad = max_steer_rad
        self.smoothing = smoothing
        self.min_lookahead_m = min_lookahead_m
        self.max_lookahead_m = max_lookahead_m
        self.lookahead_time_s = lookahead_time_s
        self._last_steer = 0.0
        self.last_debug = None

    def run_step(self, ego_actor, carla_map, speed_mps: float) -> float:
        transform = ego_actor.get_transform()
        location = transform.location
        forward = transform.get_forward_vector()
        right = transform.get_right_vector()
        front_axle_offset = getattr(ego_actor.bounding_box.extent, "x", 1.5)
        front_axle_location = location + forward * front_axle_offset

        waypoint = carla_map.get_waypoint(front_axle_location, project_to_road=True)
        if waypoint is None:
            self.last_debug = None
            return 0.0

        lookahead_m = float(np.clip(
            speed_mps * self.lookahead_time_s,
            self.min_lookahead_m,
            self.max_lookahead_m,
        ))
        target_waypoint = select_lookahead_waypoint(waypoint, lookahead_m, transform.rotation.yaw)

        path_yaw = math.radians(target_waypoint.transform.rotation.yaw)
        ego_yaw = math.radians(transform.rotation.yaw)
        heading_error = normalize_angle(path_yaw - ego_yaw)

        center = waypoint.transform.location
        relative = front_axle_location - center
        cross_track_error = relative.x * right.x + relative.y * right.y + relative.z * right.z

        correction = math.atan2(-self.k * cross_track_error, speed_mps + self.softening)
        steer_rad = heading_error + correction
        steer = float(np.clip(steer_rad / self.max_steer_rad, -1.0, 1.0))
        steer = self.smoothing * self._last_steer + (1.0 - self.smoothing) * steer
        self._last_steer = steer
        self.last_debug = {
            "front_axle_location": front_axle_location,
            "nearest_waypoint": waypoint,
            "target_waypoint": target_waypoint,
            "lookahead_m": lookahead_m,
            "cross_track_error": cross_track_error,
            "heading_error": heading_error,
            "correction": correction,
            "steer_rad": steer_rad,
            "steer": steer,
        }
        return float(np.clip(steer, -1.0, 1.0))


def select_lookahead_waypoint(waypoint, distance: float, ego_yaw_degrees: float):
    next_points = waypoint.next(distance)
    if not next_points:
        return waypoint
    return min(
        next_points,
        key=lambda candidate: abs(normalize_angle(math.radians(candidate.transform.rotation.yaw - ego_yaw_degrees))),
    )


def normalize_angle(angle: float) -> float:
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle < -math.pi:
        angle += 2.0 * math.pi
    return angle
