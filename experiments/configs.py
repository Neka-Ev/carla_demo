from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional


@dataclass
class ExperimentConfig:
    name: str
    scenario: str
    group: str
    town: str = "Town03"
    duration_s: float = 30.0
    fps: int = 50
    seed: int = 42
    visibility_limit_m: float = 100.0
    delay_seconds: float = 0.0
    intent_threshold_m: float = 0.1
    no_rendering: bool = True
    host: str = "127.0.0.1"
    port: int = 2000
    output_dir: str = "outputs/experiments"
    visualize: bool = False
    display_width: int = 1280
    display_height: int = 720
    ego_filter: str = "vehicle.tesla.model3"
    target_filter: str = "vehicle.lincoln.mkz_2020"
    cruise_speed_mps: float = 22.22
    warmup_ticks: int = 20
    aeb_trigger_time: float = 4.0
    cut_in_trigger_time: float = 2.2
    lead_initial_distance_m: float = 62.0
    cut_in_ego_advance_m: float = 18.0
    cut_in_target_advance_m: float = 36.0
    target_speed_ratio: float = 0.92
    cut_in_merge_throttle: float = 0.34
    cut_in_steer: float = 0.34
    cut_in_merge_duration_s: float = 1.2
    aeb_lead_brake: float = 1.0
    debug: bool = False
    stop_on_collision: bool = False
    weather_preset: str = "ClearNoon"
    cloudiness: Optional[float] = None
    precipitation: Optional[float] = None
    precipitation_deposits: Optional[float] = None
    wind_intensity: Optional[float] = None
    fog_density: Optional[float] = None
    fog_distance: Optional[float] = None
    wetness: Optional[float] = None
    sun_altitude_angle: Optional[float] = None
    collect_sensor_metrics: bool = True
    use_sensor_perception: bool = False
    sensor_image_width: int = 1280
    sensor_image_height: int = 720
    sensor_fov: float = 90.0
    sensor_frame_timeout_s: float = 0.15
    sensor_min_vehicle_pixels: int = 40
    sensor_min_detection_distance_m: float = 0.5
    sensor_depth_percentile: float = 50.0
    sensor_depth_distance_offset_m: float = 0.0
    sensor_max_detection_distance_m: float = 120.0
    sensor_ignore_bottom_fraction: float = 0.0
    sensor_target_roi_padding_px: int = 24
    sensor_truth_depth_gate_m: float = 12.0
    sensor_depth_decoder: str = "auto"
    sensor_depth_decoder_lock_error_m: float = 8.0
    sensor_depth_decoder_lock_min_distance_m: float = 20.0
    sensor_component_max_truth_error_m: float = 18.0
    sensor_near_distance_threshold_m: float = 15.0
    sensor_near_component_max_truth_error_m: float = 4.0
    sensor_near_min_selected_vehicle_fraction: float = 0.03
    sensor_min_truth_distance_for_depth_eval_m: float = 1.0
    sensor_fallback_enabled: bool = True
    sensor_fallback_hold_seconds: float = 0.7
    sensor_fallback_max_distance_m: float = 80.0

    @property
    def fixed_delta_seconds(self) -> float:
        return 1.0 / float(self.fps)


def make_default_experiment_matrix() -> List[ExperimentConfig]:
    cut_in_common = dict(
        scenario="cut_in",
        visibility_limit_m=150.0,
        intent_threshold_m=0.0,
        cruise_speed_mps=22.22,
        cut_in_trigger_time=2.2,
        cut_in_target_advance_m=36.0,
        target_speed_ratio=0.90,
        cut_in_merge_throttle=0.34,
        cut_in_steer=0.24,
    )
    brake_common = dict(
        scenario="brake",
        visibility_limit_m=150.0,
        intent_threshold_m=0.0,
        cruise_speed_mps=22.22,
        aeb_trigger_time=4.0,
        lead_initial_distance_m=62.0,
        target_speed_ratio=0.94,
    )
    rain_fog = dict(
        weather_preset="HardRainNoon",
        cloudiness=80.0,
        precipitation=70.0,
        precipitation_deposits=80.0,
        wind_intensity=35.0,
        fog_density=35.0,
        fog_distance=30.0,
        wetness=90.0,
        sun_altitude_angle=25.0,
    )
    return [
        ExperimentConfig(
            name="highway_cut_in_no_delay",
            group="Control",
            delay_seconds=0.0,
            **cut_in_common,
        ),
        ExperimentConfig(
            name="highway_cut_in_delay_only",
            group="Communication delay only",
            delay_seconds=0.35,
            intent_threshold_m=1.8,
            **{k: v for k, v in cut_in_common.items() if k != "intent_threshold_m"},
        ),
        ExperimentConfig(
            name="highway_cut_in_vision_weather",
            group="Vision weather only",
            delay_seconds=0.0,
            **cut_in_common,
            **rain_fog,
        ),
        ExperimentConfig(
            name="highway_cut_in_sensor_weather_lidar",
            group="Vision weather repeat",
            delay_seconds=0.0,
            **cut_in_common,
            **rain_fog,
        ),
        ExperimentConfig(
            name="highway_cut_in_delay",
            group="Full stack degradation",
            delay_seconds=0.35,
            intent_threshold_m=1.8,
            **{k: v for k, v in cut_in_common.items() if k != "intent_threshold_m"},
            **rain_fog,
        ),
        ExperimentConfig(
            name="highway_brake_no_delay",
            group="Control",
            delay_seconds=0.0,
            **brake_common,
        ),
        ExperimentConfig(
            name="highway_brake_delay_only",
            group="Communication delay only",
            delay_seconds=0.35,
            **brake_common,
        ),
        ExperimentConfig(
            name="highway_brake_vision_weather",
            group="Vision weather only",
            delay_seconds=0.0,
            **brake_common,
            **rain_fog,
        ),
        ExperimentConfig(
            name="highway_brake_sensor_weather_lidar",
            group="Vision weather repeat",
            delay_seconds=0.0,
            **brake_common,
            **rain_fog,
        ),
        ExperimentConfig(
            name="highway_brake_delay",
            group="Full stack degradation",
            visibility_limit_m=48.0,
            delay_seconds=0.35,
            **{k: v for k, v in brake_common.items() if k != "visibility_limit_m"},
            **rain_fog,
        ),
    ]


def config_by_name() -> Dict[str, ExperimentConfig]:
    return {config.name: config for config in make_default_experiment_matrix()}


def select_configs(
    only: Optional[str],
    town: str,
    duration: float,
    fps: int,
    seed: int,
    output: str,
    no_rendering: bool,
    host: str,
    port: int,
    debug: bool,
    visualize: bool = False,
    display_width: int = 1280,
    display_height: int = 720,
    stop_on_collision: bool = False,
    use_sensor_perception: bool = False,
) -> List[ExperimentConfig]:
    configs: Iterable[ExperimentConfig]
    if only:
        known = config_by_name()
        if only not in known:
            valid = ", ".join(sorted(known))
            raise ValueError("unknown experiment '{}'; valid names: {}".format(only, valid))
        configs = [known[only]]
    else:
        configs = make_default_experiment_matrix()

    return [
        replace(
            config,
            town=town,
            duration_s=duration,
            fps=fps,
            seed=seed,
            output_dir=output,
            no_rendering=no_rendering,
            host=host,
            port=port,
            debug=debug,
            visualize=visualize,
            display_width=display_width,
            display_height=display_height,
            sensor_image_width=display_width,
            sensor_image_height=display_height,
            stop_on_collision=stop_on_collision,
            use_sensor_perception=use_sensor_perception,
        )
        for config in configs
    ]
