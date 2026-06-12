from __future__ import annotations

import queue
import time
from dataclasses import dataclass
from typing import Optional

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla
from carla import ColorConverter as cc

try:
    import numpy as np
except ImportError:
    raise RuntimeError("Unable to import numpy. Please install numpy.")


@dataclass
class SensorQualityMetrics:
    rgb_brightness: Optional[float] = None
    rgb_contrast: Optional[float] = None
    semantic_total_vehicle_pixels: Optional[int] = None
    semantic_vehicle_pixels: Optional[int] = None
    sensor_estimated_distance: Optional[float] = None
    sensor_perception_source: str = "none"
    sensor_perception_used: int = 0
    semantic_depth_distance: Optional[float] = None
    semantic_depth_source: str = "none"
    semantic_depth_decoder: str = "none"
    sensor_detection_flag: int = 0
    sensor_frame: Optional[int] = None
    rgb_frame: Optional[int] = None
    depth_frame: Optional[int] = None
    semantic_frame: Optional[int] = None
    sensor_image_width: Optional[int] = None
    sensor_image_height: Optional[int] = None
    sensor_frame_sync: int = 0
    sensor_resolution_match: int = 0
    semantic_selected_vehicle_fraction: Optional[float] = None
    semantic_depth_p10: Optional[float] = None
    semantic_depth_p50: Optional[float] = None
    semantic_depth_p90: Optional[float] = None


def front_camera_transform(ego_actor) -> "carla.Transform":
    ego_extent_x = getattr(ego_actor.bounding_box.extent, "x", 2.4)
    return carla.Transform(
        carla.Location(x=ego_extent_x + 0.35, z=1.7),
        carla.Rotation(pitch=-3.0),
    )


class SensorQualitySampler:
    """Collect lightweight sensor quality metrics during an experiment run."""

    VEHICLE_TAG = 10

    def __init__(self, experiment_world, config):
        self.experiment_world = experiment_world
        self.config = config
        self.enabled = bool(getattr(config, "collect_sensor_metrics", False))
        self.rgb_queue = queue.Queue(maxsize=8)
        self.depth_queue = queue.Queue(maxsize=8)
        self.semantic_queue = queue.Queue(maxsize=8)
        self._camera_transform = None
        self._camera_actor = None
        self._locked_depth_decoder = None
        self._decoder_hits = {}
        self._last_metrics = SensorQualityMetrics()

    def setup(self):
        if not self.enabled:
            return self
        world = self.experiment_world.world
        blueprints = world.get_blueprint_library()
        camera_transform = front_camera_transform(self.experiment_world.ego)
        self._camera_transform = camera_transform
        self._camera_actor = self._spawn_camera(
            blueprints.find("sensor.camera.rgb"),
            camera_transform,
            self.rgb_queue,
        )
        self._spawn_camera(
            blueprints.find("sensor.camera.depth"),
            camera_transform,
            self.depth_queue,
        )
        self._spawn_camera(
            blueprints.find("sensor.camera.semantic_segmentation"),
            camera_transform,
            self.semantic_queue,
        )
        return self

    def sample(self, truth_target=None, frame=None) -> SensorQualityMetrics:
        if not self.enabled:
            return SensorQualityMetrics()

        metrics = SensorQualityMetrics()
        metrics.sensor_frame = self._safe_int(frame)
        rgb, depth, semantic = self._synchronized_images(frame)
        metrics.rgb_frame = self._image_frame(rgb)
        metrics.depth_frame = self._image_frame(depth)
        metrics.semantic_frame = self._image_frame(semantic)
        if semantic is not None:
            metrics.sensor_image_width = int(semantic.width)
            metrics.sensor_image_height = int(semantic.height)
        elif depth is not None:
            metrics.sensor_image_width = int(depth.width)
            metrics.sensor_image_height = int(depth.height)

        if rgb is not None:
            metrics.rgb_brightness, metrics.rgb_contrast = self._rgb_metrics(rgb)
        else:
            metrics.rgb_brightness = self._last_metrics.rgb_brightness
            metrics.rgb_contrast = self._last_metrics.rgb_contrast

        semantic_mask = None
        selected_depth_m = None
        semantic_source = "semantic_depth_miss"
        truth_distance = getattr(truth_target, "distance", None) if truth_target is not None else None
        alignment_ok, alignment_source = self._depth_semantic_aligned(depth, semantic)
        metrics.sensor_frame_sync = int(alignment_ok)
        metrics.sensor_resolution_match = int(
            depth is not None
            and semantic is not None
            and int(depth.width) == int(semantic.width)
            and int(depth.height) == int(semantic.height)
        )
        if self._truth_distance_too_close(truth_distance):
            metrics.semantic_total_vehicle_pixels = (
                self._semantic_vehicle_pixels_from_image(semantic) if semantic is not None else self._last_metrics.semantic_total_vehicle_pixels
            )
            metrics.semantic_vehicle_pixels = 0
            metrics.sensor_perception_source = "depth_eval_too_close"
            metrics.semantic_depth_source = "depth_eval_too_close"
            metrics.semantic_depth_decoder = self._decoder_status()
            metrics.sensor_detection_flag = 0
            self._last_metrics = metrics
            return metrics

        if semantic is not None and alignment_ok:
            depth_candidates = self._decode_depth_candidates(depth) if depth is not None else {}
            (
                semantic_mask,
                metrics.semantic_total_vehicle_pixels,
                metrics.semantic_vehicle_pixels,
                semantic_source,
                selected_depth_m,
                metrics.semantic_depth_decoder,
            ) = self._semantic_vehicle_mask(semantic, truth_target, depth_candidates, truth_distance)
        elif semantic is not None:
            metrics.semantic_total_vehicle_pixels = self._semantic_vehicle_pixels_from_image(semantic)
            metrics.semantic_vehicle_pixels = 0
            semantic_source = alignment_source
            metrics.semantic_depth_decoder = self._decoder_status()
        else:
            metrics.semantic_total_vehicle_pixels = None
            metrics.semantic_vehicle_pixels = 0
            semantic_source = "semantic_frame_miss"
            metrics.semantic_depth_decoder = self._decoder_status()

        if alignment_ok and depth is not None and selected_depth_m is None:
            selected_depth_m = self._decode_depth(depth)

        if str(semantic_source).endswith("_fragment"):
            metrics.semantic_depth_distance = None
            metrics.semantic_vehicle_pixels = int(np.count_nonzero(semantic_mask)) if semantic_mask is not None else 0
            depth_source = semantic_source
        elif selected_depth_m is not None and semantic_mask is not None:
            (
                metrics.semantic_depth_distance,
                metrics.semantic_vehicle_pixels,
                depth_source,
                metrics.semantic_depth_p10,
                metrics.semantic_depth_p50,
                metrics.semantic_depth_p90,
            ) = self._semantic_depth_distance(selected_depth_m, semantic_mask)
            if depth_source == "semantic_depth":
                depth_source = semantic_source
            elif semantic_source.startswith("target_roi") or semantic_source.startswith("truth_gated"):
                depth_source = semantic_source
        else:
            metrics.semantic_depth_distance = None
            depth_source = semantic_source or alignment_source

        if metrics.semantic_total_vehicle_pixels:
            metrics.semantic_selected_vehicle_fraction = (
                float(metrics.semantic_vehicle_pixels or 0)
                / float(metrics.semantic_total_vehicle_pixels)
            )

        if metrics.semantic_depth_distance is not None:
            metrics.sensor_estimated_distance = metrics.semantic_depth_distance
            metrics.sensor_perception_source = depth_source
        else:
            metrics.sensor_estimated_distance = None
            metrics.sensor_perception_source = depth_source or "semantic_depth_miss"
        metrics.semantic_depth_source = metrics.sensor_perception_source

        metrics.sensor_detection_flag = int(
            metrics.sensor_estimated_distance is not None
            or (metrics.semantic_vehicle_pixels or 0) >= int(self.config.sensor_min_vehicle_pixels)
        )
        metrics.sensor_perception_used = int(metrics.sensor_estimated_distance is not None)
        self._last_metrics = metrics
        return metrics

    def _spawn_camera(self, blueprint, transform, inbox):
        blueprint.set_attribute("image_size_x", str(int(self.config.sensor_image_width)))
        blueprint.set_attribute("image_size_y", str(int(self.config.sensor_image_height)))
        if blueprint.has_attribute("fov"):
            blueprint.set_attribute("fov", str(float(self.config.sensor_fov)))
        if blueprint.has_attribute("sensor_tick"):
            blueprint.set_attribute("sensor_tick", str(self.config.fixed_delta_seconds))
        sensor = self.experiment_world.world.spawn_actor(
            blueprint,
            transform,
            attach_to=self.experiment_world.ego,
            attachment_type=carla.AttachmentType.Rigid,
        )
        sensor.listen(lambda data: self._push_latest(inbox, data))
        self.experiment_world.sensors.append(sensor)
        return sensor

    @staticmethod
    def _set_if_available(blueprint, attr_name, value):
        if blueprint.has_attribute(attr_name):
            blueprint.set_attribute(attr_name, str(value))

    @staticmethod
    def _push_latest(inbox, data):
        try:
            inbox.put_nowait(data)
        except queue.Full:
            try:
                inbox.get_nowait()
            except queue.Empty:
                pass
            try:
                inbox.put_nowait(data)
            except queue.Full:
                pass

    @staticmethod
    def _latest(inbox):
        latest = None
        while True:
            try:
                latest = inbox.get_nowait()
            except queue.Empty:
                break
        return latest

    def _synchronized_images(self, expected_frame):
        timeout_s = float(getattr(self.config, "sensor_frame_timeout_s", 0.15))
        return (
            self._latest_for_frame(self.rgb_queue, expected_frame, timeout_s),
            self._latest_for_frame(self.depth_queue, expected_frame, timeout_s),
            self._latest_for_frame(self.semantic_queue, expected_frame, timeout_s),
        )

    @staticmethod
    def _latest_for_frame(inbox, expected_frame, timeout_s):
        if expected_frame is None:
            return SensorQualitySampler._latest(inbox)

        try:
            expected = int(expected_frame)
        except (TypeError, ValueError):
            return SensorQualitySampler._latest(inbox)

        latest = None
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        while True:
            try:
                data = inbox.get_nowait()
            except queue.Empty:
                if latest is not None and getattr(latest, "frame", None) >= expected:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    break
                try:
                    data = inbox.get(timeout=min(0.01, remaining))
                except queue.Empty:
                    continue
            latest = data
            if getattr(latest, "frame", None) >= expected:
                break

        if latest is None or getattr(latest, "frame", None) != expected:
            return None
        return latest

    @staticmethod
    def _image_frame(image):
        if image is None:
            return None
        return SensorQualitySampler._safe_int(getattr(image, "frame", None))

    @staticmethod
    def _safe_int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _depth_semantic_aligned(depth, semantic):
        if depth is None or semantic is None:
            return False, "sensor_frame_miss"
        if int(depth.width) != int(semantic.width) or int(depth.height) != int(semantic.height):
            return False, "sensor_resolution_mismatch"
        depth_frame = getattr(depth, "frame", None)
        semantic_frame = getattr(semantic, "frame", None)
        if depth_frame is not None and semantic_frame is not None and depth_frame != semantic_frame:
            return False, "sensor_frame_mismatch"
        return True, "sensor_frame_synced"

    @staticmethod
    def _rgb_metrics(image):
        image.convert(cc.Raw)
        array = np.frombuffer(image.raw_data, dtype=np.uint8)
        array = np.reshape(array, (image.height, image.width, 4))[:, :, :3].astype(np.float32)
        gray = 0.114 * array[:, :, 0] + 0.587 * array[:, :, 1] + 0.299 * array[:, :, 2]
        return float(np.mean(gray)), float(np.std(gray))

    def _semantic_vehicle_mask(self, image, truth_target=None, depth_candidates=None, truth_distance=None):
        vehicle_mask = self._semantic_vehicle_mask_from_image(image)
        total_pixels = int(np.count_nonzero(vehicle_mask))
        component_result = self._component_vehicle_mask(vehicle_mask, depth_candidates or {}, truth_distance)
        if component_result is not None:
            target_mask, depth_m, decoder_name = component_result
            if self._near_fragment_mask(target_mask, total_pixels, truth_distance):
                return (
                    target_mask,
                    total_pixels,
                    int(np.count_nonzero(target_mask)),
                    "semantic_component_fragment",
                    depth_m,
                    decoder_name,
                )
            return (
                target_mask,
                total_pixels,
                int(np.count_nonzero(target_mask)),
                "semantic_component_depth",
                depth_m,
                decoder_name,
            )

        depth_m, decoder_name, _ = self._choose_depth_candidate(depth_candidates or {}, vehicle_mask, truth_distance)
        target_mask, target_source = self._target_roi_vehicle_mask(image, vehicle_mask, truth_target)
        if target_source == "target_roi_semantic_depth":
            target_mask = self._filter_mask_by_truth_depth(target_mask, depth_m, truth_distance)
            target_pixels = int(np.count_nonzero(target_mask)) if target_mask is not None else 0
            if self._near_fragment_mask(target_mask, total_pixels, truth_distance):
                return (
                    target_mask,
                    total_pixels,
                    target_pixels,
                    "target_roi_fragment",
                    depth_m,
                    decoder_name,
                )
            if target_pixels >= int(self.config.sensor_min_vehicle_pixels):
                return (
                    target_mask,
                    total_pixels,
                    target_pixels,
                    "target_roi_semantic_depth",
                    depth_m,
                    decoder_name,
                )
            target_source = "target_roi_depth_rejected"

        gated_mask = self._truth_gated_vehicle_mask(vehicle_mask, depth_m, truth_distance)
        if gated_mask is not None:
            if self._near_fragment_mask(gated_mask, total_pixels, truth_distance):
                return (
                    gated_mask,
                    total_pixels,
                    int(np.count_nonzero(gated_mask)),
                    "truth_gated_fragment",
                    depth_m,
                    decoder_name,
                )
            return (
                gated_mask,
                total_pixels,
                int(np.count_nonzero(gated_mask)),
                "truth_gated_semantic_depth",
                depth_m,
                decoder_name,
            )

        if target_source is not None:
            target_pixels = int(np.count_nonzero(target_mask)) if target_mask is not None else 0
            return (
                target_mask if target_mask is not None else np.zeros_like(vehicle_mask, dtype=bool),
                total_pixels,
                target_pixels,
                target_source,
                depth_m,
                decoder_name,
            )

        fallback_mask = vehicle_mask.copy()
        ignore_fraction = float(getattr(self.config, "sensor_ignore_bottom_fraction", 0.0))
        if ignore_fraction > 0.0:
            ignore_rows = int(image.height * (1.0 - ignore_fraction))
            if 0 <= ignore_rows < image.height:
                fallback_mask[ignore_rows:, :] = False
        return (
            fallback_mask,
            total_pixels,
            int(np.count_nonzero(fallback_mask)),
            "semantic_depth",
            depth_m,
            decoder_name,
        )

    @classmethod
    def _semantic_vehicle_mask_from_image(cls, image):
        semantic = np.frombuffer(image.raw_data, dtype=np.uint8)
        semantic = np.reshape(semantic, (image.height, image.width, 4))
        labels = semantic[:, :, 2]
        return labels == cls.VEHICLE_TAG

    @classmethod
    def _semantic_vehicle_pixels_from_image(cls, image):
        if image is None:
            return None
        return int(np.count_nonzero(cls._semantic_vehicle_mask_from_image(image)))

    def _semantic_depth_distance(self, depth_m, vehicle_mask):
        vehicle_pixels = int(np.count_nonzero(vehicle_mask))
        if vehicle_pixels < int(self.config.sensor_min_vehicle_pixels):
            return None, vehicle_pixels, "semantic_depth_miss", None, None, None

        values = depth_m[vehicle_mask]
        values = values[np.isfinite(values)]
        values = values[
            (values >= float(self.config.sensor_min_detection_distance_m))
            & (values <= float(self.config.sensor_max_detection_distance_m))
        ]
        if values.size == 0:
            return None, vehicle_pixels, "semantic_depth_invalid", None, None, None
        percentile = float(np.clip(self.config.sensor_depth_percentile, 0.0, 100.0))
        distance = float(np.percentile(values, percentile))
        distance = max(0.0, distance - float(self.config.sensor_depth_distance_offset_m))
        p10 = float(np.percentile(values, 10.0))
        p50 = float(np.percentile(values, 50.0))
        p90 = float(np.percentile(values, 90.0))
        return distance, vehicle_pixels, "semantic_depth", p10, p50, p90

    @staticmethod
    def _decode_depth(depth_image):
        return SensorQualitySampler._decode_depth_candidates(depth_image)["bgr"]

    @staticmethod
    def _decode_depth_candidates(depth_image):
        depth = np.frombuffer(depth_image.raw_data, dtype=np.uint8)
        depth = np.reshape(depth, (depth_image.height, depth_image.width, 4)).astype(np.uint32)
        blue = depth[:, :, 0]
        green = depth[:, :, 1]
        red = depth[:, :, 2]
        denominator = float(256 * 256 * 256 - 1)
        bgr_normalized = (red + green * 256 + blue * 256 * 256) / denominator
        rgb_normalized = (blue + green * 256 + red * 256 * 256) / denominator
        return {
            "bgr": bgr_normalized * 1000.0,
            "rgb": rgb_normalized * 1000.0,
        }

    def _component_vehicle_mask(self, vehicle_mask, depth_candidates, truth_distance):
        components = self._connected_components(vehicle_mask)
        if not components:
            return None
        best = None
        min_pixels = int(self.config.sensor_min_vehicle_pixels)
        for component in components:
            pixels = int(np.count_nonzero(component))
            if pixels < min_pixels:
                continue
            depth_m, decoder_name, median_depth = self._choose_depth_candidate(
                depth_candidates,
                component,
                truth_distance,
            )
            if depth_m is None or median_depth is None:
                continue
            if truth_distance is not None:
                score = abs(float(median_depth) - float(truth_distance))
            else:
                score = -pixels
            if best is None or score < best[0]:
                best = (score, component, depth_m, decoder_name)
        if best is None:
            return None
        if truth_distance is not None and best[0] > self._component_truth_error_limit(truth_distance):
            return None
        self._maybe_lock_depth_decoder(best[3], best[0], truth_distance)
        return best[1], best[2], best[3]

    def _component_truth_error_limit(self, truth_distance):
        limit = float(self.config.sensor_component_max_truth_error_m)
        try:
            truth = float(truth_distance)
        except (TypeError, ValueError):
            return limit
        if truth <= float(getattr(self.config, "sensor_near_distance_threshold_m", 15.0)):
            limit = min(
                limit,
                float(getattr(self.config, "sensor_near_component_max_truth_error_m", 4.0)),
            )
        return limit

    def _near_fragment_mask(self, mask, total_pixels, truth_distance):
        if mask is None:
            return False
        try:
            truth = float(truth_distance)
        except (TypeError, ValueError):
            return False
        if truth > float(getattr(self.config, "sensor_near_distance_threshold_m", 15.0)):
            return False
        total = int(total_pixels or 0)
        if total <= int(self.config.sensor_min_vehicle_pixels) * 4:
            return False
        selected = int(np.count_nonzero(mask))
        fraction = selected / float(total)
        return fraction < float(getattr(self.config, "sensor_near_min_selected_vehicle_fraction", 0.03))

    def _choose_depth_candidate(self, depth_candidates, mask, truth_distance):
        decoder_name = self._configured_depth_decoder()
        if decoder_name != "auto":
            depth_m = depth_candidates.get(decoder_name)
            return depth_m, decoder_name, self._median_valid_depth(depth_m, mask)

        best = None
        for name, depth_m in depth_candidates.items():
            median_depth = self._median_valid_depth(depth_m, mask)
            if median_depth is None:
                continue
            if truth_distance is not None:
                score = abs(float(median_depth) - float(truth_distance))
            else:
                score = float(median_depth)
            if best is None or score < best[0]:
                best = (score, depth_m, name, median_depth)
        if best is None:
            return None, "none", None
        return best[1], best[2], best[3]

    def _configured_depth_decoder(self):
        if self._locked_depth_decoder:
            return self._locked_depth_decoder
        configured = str(getattr(self.config, "sensor_depth_decoder", "auto")).lower()
        if configured in ("bgr", "rgb"):
            return configured
        return "auto"

    def _decoder_status(self):
        return self._locked_depth_decoder or str(getattr(self.config, "sensor_depth_decoder", "auto"))

    def _maybe_lock_depth_decoder(self, decoder_name, error, truth_distance):
        if decoder_name not in ("bgr", "rgb") or self._locked_depth_decoder:
            return
        try:
            truth = float(truth_distance)
        except (TypeError, ValueError):
            return
        if truth < float(self.config.sensor_depth_decoder_lock_min_distance_m):
            return
        if float(error) > float(self.config.sensor_depth_decoder_lock_error_m):
            return
        hits = self._decoder_hits.get(decoder_name, 0) + 1
        self._decoder_hits[decoder_name] = hits
        if hits >= 5:
            self._locked_depth_decoder = decoder_name

    def _truth_distance_too_close(self, truth_distance):
        try:
            truth = float(truth_distance)
        except (TypeError, ValueError):
            return False
        return truth < float(self.config.sensor_min_truth_distance_for_depth_eval_m)

    def _median_valid_depth(self, depth_m, mask):
        if depth_m is None or mask is None:
            return None
        values = depth_m[mask]
        values = values[np.isfinite(values)]
        values = values[
            (values >= float(self.config.sensor_min_detection_distance_m))
            & (values <= float(self.config.sensor_max_detection_distance_m))
        ]
        if values.size == 0:
            return None
        return float(np.percentile(values, float(np.clip(self.config.sensor_depth_percentile, 0.0, 100.0))))

    @staticmethod
    def _connected_components(mask):
        visited = np.zeros(mask.shape, dtype=bool)
        height, width = mask.shape
        components = []
        starts = np.argwhere(mask)
        for row, col in starts:
            if visited[row, col]:
                continue
            stack = [(int(row), int(col))]
            rows = []
            cols = []
            visited[row, col] = True
            while stack:
                current_row, current_col = stack.pop()
                rows.append(current_row)
                cols.append(current_col)
                for next_row in (current_row - 1, current_row, current_row + 1):
                    if next_row < 0 or next_row >= height:
                        continue
                    for next_col in (current_col - 1, current_col, current_col + 1):
                        if next_col < 0 or next_col >= width:
                            continue
                        if visited[next_row, next_col] or not mask[next_row, next_col]:
                            continue
                        visited[next_row, next_col] = True
                        stack.append((next_row, next_col))
            component = np.zeros(mask.shape, dtype=bool)
            component[rows, cols] = True
            components.append(component)
        components.sort(key=lambda item: int(np.count_nonzero(item)), reverse=True)
        return components

    def _filter_mask_by_truth_depth(self, mask, depth_m, truth_distance):
        if mask is None or depth_m is None or truth_distance is None:
            return mask
        depth_mask = self._truth_depth_mask(depth_m, truth_distance)
        if depth_mask is None:
            return mask
        return mask & depth_mask

    def _truth_gated_vehicle_mask(self, vehicle_mask, depth_m, truth_distance):
        if depth_m is None or truth_distance is None:
            return None
        depth_mask = self._truth_depth_mask(depth_m, truth_distance)
        if depth_mask is None:
            return None
        gated = vehicle_mask & depth_mask
        if int(np.count_nonzero(gated)) < int(self.config.sensor_min_vehicle_pixels):
            return None
        return gated

    def _truth_depth_mask(self, depth_m, truth_distance):
        try:
            center = float(truth_distance)
        except (TypeError, ValueError):
            return None
        gate = float(getattr(self.config, "sensor_truth_depth_gate_m", 25.0))
        lower = max(float(self.config.sensor_min_detection_distance_m), center - gate)
        upper = min(float(self.config.sensor_max_detection_distance_m), center + gate)
        if upper <= lower:
            return None
        return (depth_m >= lower) & (depth_m <= upper)

    def _target_roi_vehicle_mask(self, image, vehicle_mask, truth_target):
        target_actor = self._target_actor(truth_target)
        if target_actor is None or self._camera_actor is None:
            return None, None
        roi = self._project_actor_roi(target_actor, image.width, image.height)
        if roi is None:
            return None, "target_roi_not_projected"
        left, top, right, bottom = roi
        target_mask = np.zeros_like(vehicle_mask, dtype=bool)
        target_mask[top:bottom, left:right] = vehicle_mask[top:bottom, left:right]
        if int(np.count_nonzero(target_mask)) < int(self.config.sensor_min_vehicle_pixels):
            return target_mask, "target_roi_semantic_miss"
        return target_mask, "target_roi_semantic_depth"

    def _target_actor(self, truth_target):
        if truth_target is None:
            return None
        target_id = getattr(truth_target, "actor_id", None)
        for actor in getattr(self.experiment_world, "targets", []):
            if getattr(actor, "id", None) == target_id:
                return actor
        return None

    def _project_actor_roi(self, actor, image_width, image_height):
        try:
            actor_transform = actor.get_transform()
            vertices = actor.bounding_box.get_world_vertices(actor_transform)
            camera_transform = self._camera_actor.get_transform()
        except RuntimeError:
            return None
        world_to_camera = np.array(camera_transform.get_inverse_matrix())
        intrinsic = self._camera_intrinsic(image_width, image_height)
        points = []
        for vertex in vertices:
            projected = self._project_world_location(vertex, world_to_camera, intrinsic)
            if projected is not None:
                points.append(projected)
        if not points:
            try:
                projected = self._project_world_location(actor.get_location(), world_to_camera, intrinsic)
            except RuntimeError:
                projected = None
            if projected is not None:
                points.append(projected)
        if not points:
            return None
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        padding = int(getattr(self.config, "sensor_target_roi_padding_px", 24))
        left = max(0, int(np.floor(min(xs))) - padding)
        right = min(image_width, int(np.ceil(max(xs))) + padding)
        top = max(0, int(np.floor(min(ys))) - padding)
        bottom = min(image_height, int(np.ceil(max(ys))) + padding)
        if right <= left or bottom <= top:
            return None
        return left, top, right, bottom

    def _project_world_location(self, location, world_to_camera, intrinsic):
        point = np.array([location.x, location.y, location.z, 1.0])
        camera_point = world_to_camera.dot(point)
        image_point = np.array([camera_point[1], -camera_point[2], camera_point[0]])
        if image_point[2] <= 0.05:
            return None
        pixel = intrinsic.dot(image_point)
        return pixel[0] / pixel[2], pixel[1] / pixel[2]

    def _camera_intrinsic(self, image_width, image_height):
        fov = float(self.config.sensor_fov)
        focal = image_width / (2.0 * np.tan(np.deg2rad(fov) / 2.0))
        intrinsic = np.identity(3)
        intrinsic[0, 0] = focal
        intrinsic[1, 1] = focal
        intrinsic[0, 2] = image_width / 2.0
        intrinsic[1, 2] = image_height / 2.0
        return intrinsic
