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
    cut_in_trigger_time: float = 3.8
    lead_initial_distance_m: float = 62.0
    cut_in_ego_advance_m: float = 18.0
    cut_in_target_advance_m: float = 58.0
    target_speed_ratio: float = 0.92
    cut_in_merge_throttle: float = 0.34
    cut_in_steer: float = 0.24
    aeb_lead_brake: float = 1.0
    debug: bool = False

    @property
    def fixed_delta_seconds(self) -> float:
        return 1.0 / float(self.fps)


def make_default_experiment_matrix() -> List[ExperimentConfig]:
    return [
        ExperimentConfig(
            name="highway_cut_in_no_delay",
            scenario="cut_in",
            group="No delay",
            visibility_limit_m=150.0,
            delay_seconds=0.0,
            intent_threshold_m=0.1,
            cruise_speed_mps=22.22,
            cut_in_trigger_time=3.8,
            cut_in_target_advance_m=58.0,
            target_speed_ratio=0.90,
            cut_in_merge_throttle=0.34,
            cut_in_steer=0.24,
        ),
        ExperimentConfig(
            name="highway_cut_in_delay",
            scenario="cut_in",
            group="Delay + intent lag",
            visibility_limit_m=150.0,
            delay_seconds=0.35,
            intent_threshold_m=1.8,
            cruise_speed_mps=22.22,
            cut_in_trigger_time=3.8,
            cut_in_target_advance_m=58.0,
            target_speed_ratio=0.90,
            cut_in_merge_throttle=0.34,
            cut_in_steer=0.24,
        ),
        ExperimentConfig(
            name="highway_brake_no_delay",
            scenario="brake",
            group="No delay",
            visibility_limit_m=150.0,
            delay_seconds=0.0,
            intent_threshold_m=0.0,
            cruise_speed_mps=22.22,
            aeb_trigger_time=4.0,
            lead_initial_distance_m=62.0,
            target_speed_ratio=0.94,
        ),
        ExperimentConfig(
            name="highway_brake_delay",
            scenario="brake",
            group="Visibility + delay",
            visibility_limit_m=48.0,
            delay_seconds=0.35,
            intent_threshold_m=0.0,
            cruise_speed_mps=22.22,
            aeb_trigger_time=4.0,
            lead_initial_distance_m=62.0,
            target_speed_ratio=0.94,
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
        )
        for config in configs
    ]
