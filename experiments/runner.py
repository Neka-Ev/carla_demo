from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Iterable, List

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla

from control.autonomous import AutonomousController
from core.experiment_world import ExperimentWorld
from experiments.logging import CSVLogger, compute_summary, write_summary_csv
from experiments.plotting import plot_all_results
from experiments.scenarios import create_scenario
from perception.degradation import PerceptionDegrader
from perception.truth import extract_vehicle_state
from sensors.quality import SensorQualitySampler


def run_batch(configs: Iterable) -> List[Path]:
    configs = list(configs)
    if not configs:
        return []
    client = carla.Client(configs[0].host, configs[0].port)
    client.set_timeout(10.0)
    csv_paths = []
    summaries = []
    for config in configs:
        print("Running {} ({}, {})".format(config.name, config.scenario, config.group))
        csv_path, summary = run_single_experiment(client, config)
        csv_paths.append(csv_path)
        summaries.append(summary)
    output_dir = Path(configs[0].output_dir)
    write_summary_csv(output_dir, summaries)
    plot_all_results(output_dir)
    return csv_paths


def run_single_experiment(client, config):
    experiment_world = ExperimentWorld(client, config)
    scenario = create_scenario(config)
    logger = CSVLogger(config)
    start_wall = time.time()
    try:
        experiment_world.setup()
        scenario.setup(experiment_world)
        sensor_sampler = SensorQualitySampler(experiment_world, config).setup()
        visualizer = None
        if config.visualize:
            from core.experiment_visualization import ExperimentVisualizer

            visualizer = ExperimentVisualizer(experiment_world, config).setup()
        controller = AutonomousController(config)
        degrader = PerceptionDegrader.from_experiment_config(config)

        for _ in range(config.warmup_ticks):
            snapshot = experiment_world.tick()
            sim_time = snapshot.timestamp.elapsed_seconds
            scenario.update(0, 0.0)

        total_frames = int(round(config.duration_s * config.fps))
        first_sim_time = None
        for frame in range(total_frames):
            snapshot = experiment_world.tick()
            sim_time = snapshot.timestamp.elapsed_seconds
            if first_sim_time is None:
                first_sim_time = sim_time
            scenario_time = sim_time - first_sim_time
            scenario.update(frame, scenario_time)
            ego_state = extract_vehicle_state(
                experiment_world.ego,
                experiment_world.map,
                sim_time,
            )
            truth_target = scenario.get_truth_target(sim_time)
            sensor_metrics = sensor_sampler.sample(truth_target, frame=getattr(snapshot, "frame", None))
            degraded = degrader.step(ego_state, truth_target, sensor_metrics)
            control = controller.run_step(
                experiment_world.ego,
                ego_state,
                degraded,
                experiment_world.map,
            )
            experiment_world.ego.apply_control(control)
            collision_flag = experiment_world.consume_collision_flag()
            logger.record(
                frame,
                ego_state,
                truth_target,
                degraded,
                control,
                collision_flag,
                sensor_metrics,
            )

            if visualizer is not None:
                if not visualizer.tick(
                    frame,
                    scenario_time,
                    ego_state,
                    truth_target,
                    degraded,
                    control,
                ):
                    print("  visualization closed; ending {} early at frame {}".format(config.name, frame))
                    break

            if config.debug and frame % max(1, config.fps) == 0:
                print(
                    "  t={:.1f}s ego={:.1f}m/s dist={} reason={} ctrl=({:.2f},{:.2f},{:.2f})".format(
                        sim_time - first_sim_time,
                        ego_state.v,
                        "{:.1f}m".format(truth_target.distance) if truth_target else "n/a",
                        degraded.degradation_reason,
                        control.throttle,
                        control.brake,
                        control.steer,
                    )
                )

            if collision_flag and config.stop_on_collision:
                if config.debug:
                    print("  collision detected; ending {} at frame {}".format(config.name, frame))
                break

        csv_path = logger.save()
        summary = compute_summary(config, logger.rows)
        write_run_metadata(config, summary, time.time() - start_wall)
        return csv_path, summary
    finally:
        if "visualizer" in locals() and visualizer is not None:
            visualizer.destroy()
        try:
            scenario.teardown()
        finally:
            experiment_world.destroy()


def write_run_metadata(config, summary, wall_seconds: float):
    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "config": config.__dict__,
        "summary": summary,
        "wall_seconds": wall_seconds,
    }
    with (output_dir / "{}_metadata.json".format(config.name)).open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
