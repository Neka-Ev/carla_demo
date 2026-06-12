from __future__ import annotations

import math
from typing import Optional

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla

from control.lateral import StanleyController
from perception.truth import extract_target_state


class BaseScenario:
    def __init__(self, config):
        self.config = config
        self.experiment_world = None
        self.ego = None

    def setup(self, experiment_world):
        raise NotImplementedError

    def update(self, frame: int, sim_time: float):
        raise NotImplementedError

    def get_truth_target(self, sim_time: float):
        raise NotImplementedError

    def teardown(self):
        pass


class AEBScenario(BaseScenario):
    def __init__(self, config):
        super().__init__(config)
        self.lead = None
        self.lead_lateral = StanleyController()
        self.braking_started = False

    def setup(self, experiment_world):
        self.experiment_world = experiment_world
        ego_transform = find_straight_spawn(experiment_world.map)
        lead_transform = transform_ahead(
            experiment_world.map,
            ego_transform,
            distance=self.config.lead_initial_distance_m,
        )
        self.ego = experiment_world.spawn_ego(ego_transform)
        self.lead = experiment_world.spawn_target(lead_transform, role_name="brake_lead")
        set_initial_speed(self.ego, self.config.cruise_speed_mps)
        set_initial_speed(self.lead, self.config.cruise_speed_mps * self.config.target_speed_ratio)
        return self

    def update(self, frame: int, sim_time: float):
        steer = lane_center_steer(self.lead, self.experiment_world.map, self.lead_lateral)
        if sim_time >= self.config.aeb_trigger_time:
            self.braking_started = True
            self.lead.apply_control(
                carla.VehicleControl(throttle=0.0, steer=steer, brake=self.config.aeb_lead_brake)
            )
        else:
            control = speed_hold_control(self.lead, self.config.cruise_speed_mps * self.config.target_speed_ratio)
            self.lead.apply_control(
                carla.VehicleControl(throttle=control.throttle, steer=steer, brake=control.brake)
            )

    def get_truth_target(self, sim_time: float):
        return extract_target_state(
            self.lead,
            self.ego,
            self.experiment_world.map,
            sim_time,
        )


class CutInScenario(BaseScenario):
    def __init__(self, config):
        super().__init__(config)
        self.cut_in = None
        self.initial_abs_lateral_offset: Optional[float] = None
        self.merge_started = False
        self.merge_complete = False
        self.merge_start_transform = None
        self.merge_end_transform = None
        self.merge_start_time = None
        self.merge_lateral = None
        self.merge_target_lateral = 0.0
        self.cut_in_lateral = StanleyController()

    def setup(self, experiment_world):
        self.experiment_world = experiment_world
        ego_transform, cut_in_transform = find_adjacent_lane_pair(
            experiment_world.map,
            ego_advance_m=self.config.cut_in_ego_advance_m,
            target_advance_m=self.config.cut_in_target_advance_m,
        )
        self.ego = experiment_world.spawn_ego(ego_transform)
        self.cut_in = experiment_world.spawn_target(cut_in_transform, role_name="cut_in")
        set_initial_speed(self.ego, self.config.cruise_speed_mps)
        set_initial_speed(self.cut_in, self.config.cruise_speed_mps * self.config.target_speed_ratio)
        return self

    def update(self, frame: int, sim_time: float):
        if sim_time >= self.config.cut_in_trigger_time and not self.merge_started:
            self.merge_started = True
            self.merge_start_time = sim_time
            self.merge_start_transform = self.cut_in.get_transform()
            self.merge_lateral = self._signed_lateral_offset_from_ego()
            self.merge_end_transform = self.ego.get_transform()
        if self.merge_started:
            self._apply_scripted_lane_change(sim_time)
            lateral = self._signed_lateral_offset_from_ego()
            self.merge_complete = self.merge_complete or abs(lateral) < 0.50
            if self.merge_complete:
                steer = lane_center_steer(self.cut_in, self.experiment_world.map, self.cut_in_lateral)
                control = speed_hold_control(self.cut_in, self.config.cruise_speed_mps * self.config.target_speed_ratio)
                set_initial_speed(self.cut_in, self.config.cruise_speed_mps * self.config.target_speed_ratio)
                self.cut_in.apply_control(
                    carla.VehicleControl(throttle=control.throttle, steer=steer, brake=control.brake)
                )
        else:
            self.cut_in.apply_control(
                speed_hold_control(self.cut_in, self.config.cruise_speed_mps * self.config.target_speed_ratio)
            )

    def get_truth_target(self, sim_time: float):
        target = extract_target_state(
            self.cut_in,
            self.ego,
            self.experiment_world.map,
            sim_time,
        )
        current_abs_offset = abs(target.lateral_offset)
        if self.initial_abs_lateral_offset is None:
            self.initial_abs_lateral_offset = current_abs_offset
        target.lateral_offset = max(0.0, self.initial_abs_lateral_offset - current_abs_offset)
        return target

    def _cut_in_is_left_of_ego(self) -> bool:
        return self._signed_lateral_offset_from_ego() < 0.0

    def _signed_lateral_offset_from_ego(self) -> float:
        ego_transform = self.ego.get_transform()
        rel = self.cut_in.get_location() - ego_transform.location
        right = ego_transform.get_right_vector()
        return rel.x * right.x + rel.y * right.y + rel.z * right.z

    def _longitudinal_gap_from_ego(self) -> float:
        ego_transform = self.ego.get_transform()
        rel = self.cut_in.get_location() - ego_transform.location
        forward = ego_transform.get_forward_vector()
        return rel.x * forward.x + rel.y * forward.y + rel.z * forward.z

    def _apply_scripted_lane_change(self, sim_time: float):
        if self.merge_complete or self.merge_start_transform is None:
            return
        duration = max(0.1, float(self.config.cut_in_merge_duration_s))
        start_time = self.merge_start_time if self.merge_start_time is not None else self.config.cut_in_trigger_time
        alpha = min(1.0, max(0.0, (sim_time - start_time) / duration))
        smooth = alpha * alpha * (3.0 - 2.0 * alpha)
        initial_lateral = self.merge_lateral if self.merge_lateral is not None else self._signed_lateral_offset_from_ego()
        desired_lateral = lerp(initial_lateral, self.merge_target_lateral, smooth)
        ego_transform = self.ego.get_transform()
        start = self.merge_start_transform
        right = ego_transform.get_right_vector()
        forward = ego_transform.get_forward_vector()
        speed = self.config.cruise_speed_mps * self.config.target_speed_ratio
        elapsed = max(0.0, sim_time - start_time)
        longitudinal_advance = speed * elapsed
        lateral_delta = desired_lateral - (self.merge_lateral if self.merge_lateral is not None else desired_lateral)
        location = carla.Location(
            x=start.location.x + forward.x * longitudinal_advance + right.x * lateral_delta,
            y=start.location.y + forward.y * longitudinal_advance + right.y * lateral_delta,
            z=start.location.z,
        )
        lateral_speed = 0.0
        if duration > 0.0:
            initial_lateral = self.merge_lateral if self.merge_lateral is not None else desired_lateral
            lateral_speed = (self.merge_target_lateral - initial_lateral) / duration
        velocity = carla.Vector3D(
            x=forward.x * speed + right.x * lateral_speed,
            y=forward.y * speed + right.y * lateral_speed,
            z=0.0,
        )
        yaw = math.degrees(math.atan2(velocity.y, velocity.x))
        self.cut_in.set_transform(
            carla.Transform(
                location,
                carla.Rotation(pitch=ego_transform.rotation.pitch, yaw=yaw, roll=ego_transform.rotation.roll),
            )
        )
        self.cut_in.set_target_velocity(velocity)
        self.cut_in.apply_control(carla.VehicleControl(throttle=0.0, steer=0.0, brake=0.0))


def create_scenario(config):
    if config.scenario in ("aeb", "brake"):
        return AEBScenario(config)
    if config.scenario == "cut_in":
        return CutInScenario(config)
    raise ValueError("unknown scenario '{}'".format(config.scenario))


def find_straight_spawn(carla_map, min_straight_distance_m: float = 90.0):
    spawn_points = carla_map.get_spawn_points()
    for transform in spawn_points:
        waypoint = carla_map.get_waypoint(transform.location, project_to_road=True)
        if waypoint is None:
            continue
        next_points = waypoint.next(min_straight_distance_m)
        if not next_points:
            continue
        yaw_diff = abs(normalize_degrees(next_points[0].transform.rotation.yaw - waypoint.transform.rotation.yaw))
        if yaw_diff < 5.0:
            return spawn_transform_from_waypoint(waypoint)
    if not spawn_points:
        raise RuntimeError("map has no vehicle spawn points")
    fallback_wp = carla_map.get_waypoint(spawn_points[0].location, project_to_road=True)
    if fallback_wp is not None:
        return spawn_transform_from_waypoint(fallback_wp)
    return elevated_transform(spawn_points[0])


def find_adjacent_lane_pair(carla_map, ego_advance_m: float = 18.0, target_advance_m: float = 45.0):
    spawn_points = carla_map.get_spawn_points()
    for transform in spawn_points:
        ego_wp = carla_map.get_waypoint(transform.location, project_to_road=True)
        if ego_wp is None:
            continue
        if not is_straight_segment(ego_wp, max(90.0, target_advance_m + 35.0)):
            continue
        for adjacent_wp in (ego_wp.get_left_lane(), ego_wp.get_right_lane()):
            if adjacent_wp is None or adjacent_wp.lane_type != carla.LaneType.Driving:
                continue
            if ego_wp.lane_id * adjacent_wp.lane_id < 0:
                continue
            if abs(normalize_degrees(adjacent_wp.transform.rotation.yaw - ego_wp.transform.rotation.yaw)) > 5.0:
                continue
            if not is_straight_segment(adjacent_wp, max(90.0, target_advance_m + 35.0)):
                continue
            ego_next = ego_wp.next(ego_advance_m)
            cut_next = adjacent_wp.next(target_advance_m)
            if not ego_next or not cut_next:
                continue
            ego_transform = spawn_transform_from_waypoint(ego_next[0])
            cut_transform = spawn_transform_from_waypoint(cut_next[0])
            return ego_transform, cut_transform
    ego_transform = find_straight_spawn(carla_map)
    cut_transform = transform_ahead(carla_map, ego_transform, distance=22.0)
    return ego_transform, cut_transform


def is_straight_segment(waypoint, distance_m: float, max_yaw_change_degrees: float = 5.0) -> bool:
    next_points = waypoint.next(distance_m)
    if not next_points:
        return False
    yaw_diff = abs(normalize_degrees(next_points[0].transform.rotation.yaw - waypoint.transform.rotation.yaw))
    return yaw_diff <= max_yaw_change_degrees


def transform_ahead(carla_map, transform, distance: float):
    waypoint = carla_map.get_waypoint(transform.location, project_to_road=True)
    if waypoint is None:
        forward = transform.get_forward_vector()
        location = transform.location + forward * distance
        location.z += 0.3
        return carla.Transform(location, transform.rotation)
    next_points = waypoint.next(distance)
    if not next_points:
        forward = transform.get_forward_vector()
        location = transform.location + forward * distance
        location.z += 0.3
        return carla.Transform(location, transform.rotation)
    return spawn_transform_from_waypoint(next_points[0])


def spawn_transform_from_waypoint(waypoint):
    """Place vehicles on the lane centerline so front/rear straight paths match."""
    transform = waypoint.transform
    return elevated_transform(transform)


def elevated_transform(transform, z_offset: float = 0.3):
    location = transform.location
    rotation = transform.rotation
    return carla.Transform(
        carla.Location(x=location.x, y=location.y, z=location.z + z_offset),
        carla.Rotation(pitch=rotation.pitch, yaw=rotation.yaw, roll=rotation.roll),
    )


def set_initial_speed(actor, speed_mps: float):
    transform = actor.get_transform()
    forward = transform.get_forward_vector()
    actor.set_target_velocity(
        carla.Vector3D(
            x=forward.x * speed_mps,
            y=forward.y * speed_mps,
            z=forward.z * speed_mps,
        )
    )


def lane_center_steer(actor, carla_map, lateral_controller: StanleyController) -> float:
    return lateral_controller.run_step(actor, carla_map, actor_speed_mps(actor))


def actor_speed_mps(actor) -> float:
    velocity = actor.get_velocity()
    return math.sqrt(velocity.x * velocity.x + velocity.y * velocity.y + velocity.z * velocity.z)


def vector_length(vector) -> float:
    return math.sqrt(vector.x * vector.x + vector.y * vector.y + vector.z * vector.z)


def speed_hold_control(
    actor,
    target_speed_mps: float,
    base_throttle: float = 0.28,
    max_throttle: float = 0.62,
    max_brake: float = 0.45,
):
    speed = actor_speed_mps(actor)
    error = target_speed_mps - speed
    if error >= -0.4:
        throttle = base_throttle + max(0.0, 0.08 * error)
        return carla.VehicleControl(throttle=min(max_throttle, throttle), brake=0.0)
    if error > -1.2:
        return carla.VehicleControl(throttle=0.0, brake=0.0)
    return carla.VehicleControl(throttle=0.0, brake=min(max_brake, -0.08 * (error + 1.2)))


def normalize_degrees(angle: float) -> float:
    while angle > 180.0:
        angle -= 360.0
    while angle < -180.0:
        angle += 360.0
    return angle


def lerp(start: float, end: float, alpha: float) -> float:
    return start + (end - start) * alpha


def lerp_angle(start_degrees: float, end_degrees: float, alpha: float) -> float:
    delta = normalize_degrees(end_degrees - start_degrees)
    return start_degrees + delta * alpha
