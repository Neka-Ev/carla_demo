from __future__ import annotations

import math
from typing import Optional

from experiments.state import TargetVehicleState, VehicleState


def extract_vehicle_state(actor, carla_map, sim_time: float) -> VehicleState:
    transform = actor.get_transform()
    location = transform.location
    velocity = actor.get_velocity()
    acceleration = actor.get_acceleration()
    forward = transform.get_forward_vector()
    waypoint = carla_map.get_waypoint(location, project_to_road=True)

    speed = vector_norm(velocity)
    longitudinal_acceleration = dot(acceleration, forward)
    yaw = math.radians(transform.rotation.yaw)

    return VehicleState(
        t=sim_time,
        actor_id=actor.id,
        x=location.x,
        y=location.y,
        z=location.z,
        v=speed,
        a=longitudinal_acceleration,
        yaw=yaw,
        lane_id=waypoint.lane_id if waypoint else 0,
        road_id=waypoint.road_id if waypoint else 0,
        s=waypoint.s if waypoint else 0.0,
    )


def extract_target_state(actor, ego_actor, carla_map, sim_time: float) -> TargetVehicleState:
    state = extract_vehicle_state(actor, carla_map, sim_time)
    ego_transform = ego_actor.get_transform()
    ego_location = ego_transform.location
    target_location = actor.get_location()
    forward = ego_transform.get_forward_vector()
    right = ego_transform.get_right_vector()
    relative = target_location - ego_location
    longitudinal_gap = dot(relative, forward)
    lateral_offset = dot(relative, right)
    distance = bumper_to_bumper_distance(ego_actor, actor, longitudinal_gap)
    return TargetVehicleState(
        t=state.t,
        actor_id=state.actor_id,
        x=state.x,
        y=state.y,
        z=state.z,
        v=state.v,
        a=state.a,
        yaw=state.yaw,
        lane_id=state.lane_id,
        road_id=state.road_id,
        s=state.s,
        lateral_offset=lateral_offset,
        longitudinal_gap=longitudinal_gap,
        distance=distance,
        actual_lateral_offset=lateral_offset,
    )


def compute_ttc(ego_v: float, lead_v: Optional[float], distance: Optional[float]) -> float:
    if lead_v is None or distance is None:
        return math.inf
    closing_speed = ego_v - lead_v
    if closing_speed > 0.01:
        return distance / closing_speed
    return math.inf


def bumper_to_bumper_distance(ego_actor, target_actor, longitudinal_gap: float) -> float:
    ego_extent = ego_actor.bounding_box.extent.x
    target_extent = target_actor.bounding_box.extent.x
    return max(0.0, longitudinal_gap - ego_extent - target_extent)


def vector_norm(vector) -> float:
    return math.sqrt(vector.x * vector.x + vector.y * vector.y + vector.z * vector.z)


def dot(a, b) -> float:
    return a.x * b.x + a.y * b.y + a.z * b.z
