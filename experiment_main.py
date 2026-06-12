from __future__ import print_function

import argparse
import logging
import traceback
from pathlib import Path

from utils.carla_setup import setup_carla_path

setup_carla_path()

from experiments.configs import select_configs


def parse_args():
    parser = argparse.ArgumentParser(
        description="CARLA T-CPS information degradation batch experiments"
    )
    parser.add_argument("--host", default="127.0.0.1", help="CARLA server host")
    parser.add_argument("-p", "--port", default=2000, type=int, help="CARLA server TCP port")
    parser.add_argument("--town", default="Town03", help="CARLA town/map name")
    parser.add_argument("--seed", default=42, type=int, help="random seed")
    parser.add_argument("--duration", default=30.0, type=float, help="experiment duration in seconds")
    parser.add_argument("--fps", default=50, type=int, help="synchronous simulation frequency")
    parser.add_argument("--output", default="outputs/experiments", help="output directory")
    parser.add_argument(
        "--res",
        default="1280x720",
        help="visualization window resolution (default: 1280x720)",
    )
    parser.add_argument(
        "--only",
        choices=[
            "highway_cut_in_no_delay",
            "highway_cut_in_delay_only",
            "highway_cut_in_vision_weather",
            "highway_cut_in_sensor_weather_lidar",
            "highway_cut_in_delay",
            "highway_brake_no_delay",
            "highway_brake_delay_only",
            "highway_brake_vision_weather",
            "highway_brake_sensor_weather_lidar",
            "highway_brake_delay",
        ],
        help="run only one experiment",
    )
    parser.add_argument(
        "--no-rendering",
        action="store_true",
        default=True,
        help="enable CARLA no_rendering_mode (default)",
    )
    parser.add_argument(
        "--debug-render",
        action="store_true",
        help="disable no_rendering_mode so the CARLA server viewport can be observed",
    )
    parser.add_argument(
        "--visualize",
        action="store_true",
        help="open a pygame live demo window with RGB/depth/semantic camera views",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="run without the live pygame visualization window",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="print once-per-second experiment state",
    )
    parser.add_argument(
        "--stop-on-collision",
        action="store_true",
        help="end the current experiment immediately after a collision",
    )
    parser.add_argument(
        "--use-sensor-perception",
        action="store_true",
        help="use sensor-estimated distance for control instead of the stable degradation model",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    from experiments.runner import run_batch

    width, height = [int(x) for x in args.res.split("x")]
    visualize = args.visualize or (args.only is not None and not args.headless)
    no_rendering = not args.debug_render
    if visualize:
        no_rendering = False
    configs = select_configs(
        only=args.only,
        town=args.town,
        duration=args.duration,
        fps=args.fps,
        seed=args.seed,
        output=args.output,
        no_rendering=no_rendering,
        host=args.host,
        port=args.port,
        debug=args.debug,
        visualize=visualize,
        display_width=width,
        display_height=height,
        stop_on_collision=args.stop_on_collision,
        use_sensor_perception=args.use_sensor_perception,
    )
    if visualize:
        print("Live visualization enabled. Close the window or press ESC to stop a demo run.")
    csv_paths = run_batch(configs)
    print("Finished {} experiment(s).".format(len(csv_paths)))
    for path in csv_paths:
        print("  {}".format(path))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n用户已取消。")
    except Exception:
        traceback.print_exc()
        output_dir = Path("outputs/experiments")
        output_dir.mkdir(parents=True, exist_ok=True)
        with (output_dir / "fatal_error.log").open("a", encoding="utf-8") as handle:
            handle.write("\n[experiment_main]\n")
            handle.write(traceback.format_exc())
        print("\n完整错误已写入 outputs/experiments/fatal_error.log")
