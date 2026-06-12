from __future__ import annotations

import math
import random
from typing import List

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla

from utils.helpers import get_actor_blueprints


class ExperimentWorld:
    """Small CARLA world wrapper for synchronous, headless experiments."""

    def __init__(self, client: "carla.Client", config):
        self.client = client
        self.config = config
        self.world = None
        self.map = None
        self.original_settings = None
        self.actors: List["carla.Actor"] = []
        self.sensors: List["carla.Actor"] = []
        self.ego = None
        self.targets: List["carla.Vehicle"] = []
        self.collision_count = 0
        self._pending_collision_events = 0

    def setup(self):
        world = self.client.get_world()
        if not world.get_map().name.endswith(self.config.town):
            world = self.client.load_world(self.config.town)
        self.world = world
        self.map = world.get_map()
        self.original_settings = world.get_settings()

        settings = world.get_settings()
        settings.synchronous_mode = True
        settings.fixed_delta_seconds = self.config.fixed_delta_seconds
        settings.no_rendering_mode = self.config.no_rendering and not getattr(
            self.config,
            "collect_sensor_metrics",
            False,
        )
        world.apply_settings(settings)
        self._apply_weather()

        random.seed(self.config.seed)
        self.world.tick()
        return self

    def spawn_ego(self, transform):
        self.ego = self._spawn_vehicle(
            transform,
            self.config.ego_filter,
            role_name="hero",
        )
        self._attach_collision_sensor(self.ego)
        return self.ego

    def spawn_target(self, transform, role_name="target"):
        target = self._spawn_vehicle(
            transform,
            self.config.target_filter,
            role_name=role_name,
        )
        self.targets.append(target)
        return target

    def tick(self):
        snapshot = self.world.tick()
        if hasattr(snapshot, "timestamp"):
            return snapshot
        return self.world.get_snapshot()

    def destroy(self):
        for sensor in list(self.sensors):
            try:
                sensor.stop()
            except RuntimeError:
                pass
            try:
                sensor.destroy()
            except RuntimeError:
                pass
        self.sensors = []

        for actor in reversed(self.actors):
            try:
                if actor is not None and actor.is_alive:
                    actor.destroy()
            except RuntimeError:
                pass
        self.actors = []
        self.ego = None
        self.targets = []
        self.collision_count = 0
        self._pending_collision_events = 0

        if self.world is not None and self.original_settings is not None:
            try:
                self.world.apply_settings(self.original_settings)
            except RuntimeError:
                pass

    def _spawn_vehicle(self, transform, blueprint_filter, role_name):
        blueprints = list(get_actor_blueprints(self.world, blueprint_filter, "All"))
        if not blueprints:
            raise RuntimeError("no vehicle blueprint matches '{}'".format(blueprint_filter))
        blueprint = random.choice(blueprints)
        blueprint.set_attribute("role_name", role_name)
        if blueprint.has_attribute("color"):
            colors = blueprint.get_attribute("color").recommended_values
            blueprint.set_attribute("color", random.choice(colors))
        if blueprint.has_attribute("driver_id"):
            driver_ids = blueprint.get_attribute("driver_id").recommended_values
            blueprint.set_attribute("driver_id", random.choice(driver_ids))
        if blueprint.has_attribute("is_invincible"):
            blueprint.set_attribute("is_invincible", "false")

        actor = self.world.try_spawn_actor(blueprint, transform)
        if actor is None:
            raise RuntimeError("failed to spawn {} at {}".format(role_name, transform))
        self._modify_vehicle_physics(actor)
        self.actors.append(actor)
        return actor

    def consume_collision_flag(self) -> bool:
        collided = self._pending_collision_events > 0
        self._pending_collision_events = 0
        return collided

    def _attach_collision_sensor(self, actor):
        bp = self.world.get_blueprint_library().find("sensor.other.collision")
        sensor = self.world.spawn_actor(bp, carla.Transform(), attach_to=actor)
        sensor.listen(lambda event: self._on_collision(event))
        self.sensors.append(sensor)

    def _on_collision(self, event):
        impulse = event.normal_impulse
        intensity = math.sqrt(impulse.x * impulse.x + impulse.y * impulse.y + impulse.z * impulse.z)
        if intensity <= 0.0:
            return
        self.collision_count += 1
        self._pending_collision_events += 1

    def _apply_weather(self):
        preset_name = getattr(self.config, "weather_preset", "ClearNoon")
        weather = getattr(carla.WeatherParameters, preset_name, carla.WeatherParameters.ClearNoon)
        for attr_name in (
            "cloudiness",
            "precipitation",
            "precipitation_deposits",
            "wind_intensity",
            "fog_density",
            "fog_distance",
            "wetness",
            "sun_altitude_angle",
        ):
            value = getattr(self.config, attr_name, None)
            if value is not None and hasattr(weather, attr_name):
                setattr(weather, attr_name, float(value))
        self.world.set_weather(weather)

    @staticmethod
    def _modify_vehicle_physics(actor):
        try:
            physics_control = actor.get_physics_control()
            physics_control.use_sweep_wheel_collision = True
            actor.apply_physics_control(physics_control)
        except RuntimeError:
            pass
