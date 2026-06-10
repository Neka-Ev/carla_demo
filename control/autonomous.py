from __future__ import annotations

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla

from control.lateral import StanleyController
from control.longitudinal import PIDCarFollowingController


class AutonomousController:
    def __init__(self, config):
        self.config = config
        self.lateral = StanleyController()
        self.longitudinal = PIDCarFollowingController(cruise_speed_mps=config.cruise_speed_mps)

    def run_step(self, ego_actor, ego_state, degraded_perception, carla_map):
        steer = self.lateral.run_step(ego_actor, carla_map, ego_state.v)
        throttle, brake = self.longitudinal.run_step(
            ego_state,
            degraded_perception,
            self.config.fixed_delta_seconds,
        )
        if self.config.debug or self.config.visualize:
            self._draw_lateral_debug(ego_actor)
        return carla.VehicleControl(throttle=throttle, steer=steer, brake=brake)

    def _draw_lateral_debug(self, ego_actor):
        debug = self.lateral.last_debug
        if not debug:
            return
        try:
            world_debug = ego_actor.get_world().debug
            front = copy_location(debug["front_axle_location"])
            nearest = copy_location(debug["nearest_waypoint"].transform.location)
            target = copy_location(debug["target_waypoint"].transform.location)
            front.z += 0.35
            nearest.z += 0.35
            target.z += 0.35
            world_debug.draw_point(front, size=0.08, color=carla.Color(255, 255, 255), life_time=0.08)
            world_debug.draw_point(target, size=0.12, color=carla.Color(80, 220, 120), life_time=0.08)
            world_debug.draw_line(front, nearest, thickness=0.03, color=carla.Color(255, 220, 80), life_time=0.08)
            previous = nearest
            for waypoint in debug["nearest_waypoint"].next_until_lane_end(2.0)[:12]:
                current = copy_location(waypoint.transform.location)
                current.z += 0.35
                world_debug.draw_line(previous, current, thickness=0.04, color=carla.Color(80, 220, 120), life_time=0.08)
                previous = current
        except RuntimeError:
            pass


def copy_location(location):
    return carla.Location(x=location.x, y=location.y, z=location.z)
