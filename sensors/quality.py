from __future__ import annotations

import queue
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


class SensorQualitySampler:
    """Collect lightweight sensor quality metrics during an experiment run."""

    VEHICLE_TAG = 10

    def __init__(self, experiment_world, config):
        self.experiment_world = experiment_world
        self.config = config
        self.enabled = bool(getattr(config, "collect_sensor_metrics", False))
        self.rgb_queue = queue.Queue(maxsize=2)
        self.depth_queue = queue.Queue(maxsize=2)
        self.semantic_queue = queue.Queue(maxsize=2)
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
        ego_extent_x = getattr(self.experiment_world.ego.bounding_box.extent, "x", 2.4)
        camera_transform = carla.Transform(
            carla.Location(x=ego_extent_x + 0.35, z=1.7),
            carla.Rotation(pitch=-3.0),
        )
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

    def sample(self, truth_target=None) -> SensorQualityMetrics:
        if not self.enabled:
            return SensorQualityMetrics()

        metrics = SensorQualityMetrics()
        rgb = self._latest(self.rgb_queue)
        depth = self._latest(self.depth_queue)
        semantic = self._latest(self.semantic_queue)

        if rgb is not None:
            metrics.rgb_brightness, metrics.rgb_contrast = self._rgb_metrics(rgb)
        else:
            metrics.rgb_brightness = self._last_metrics.rgb_brightness
            metrics.rgb_contrast = self._last_metrics.rgb_contrast

        semantic_mask = None
        selected_depth_m = None
        truth_distance = getattr(truth_target, "distance", None) if truth_target is not None else None
        if self._truth_distance_too_close(truth_distance):
            metrics.semantic_total_vehicle_pixels = (
                self._semantic_vehicle_pixels_from_image(semantic) if semantic is not None else self._last_metrics.semantic_total_vehicle_pixels
            )
            metrics.semantic_vehicle_pixels = 0
            metrics.sensor_perception_source = "depth_eval_too_close"
            metrics.semantic_depth_source = "depth_eval_too_close"
            metrics.semantic_depth_decoder = self._locked_depth_decoder or str(getattr(self.config, "sensor_depth_decoder", "auto"))
            metrics.sensor_detection_flag = 0
            self._last_metrics = metrics
            return metrics

        if semantic is not None:
            depth_candidates = self._decode_depth_candidates(depth) if depth is not None else {}
            (
                semantic_mask,
                metrics.semantic_total_vehicle_pixels,
                metrics.semantic_vehicle_pixels,
                semantic_source,
                selected_depth_m,
                metrics.semantic_depth_decoder,
            ) = self._semantic_vehicle_mask(semantic, truth_target, depth_candidates, truth_distance)
        else:
            metrics.semantic_total_vehicle_pixels = self._last_metrics.semantic_total_vehicle_pixels
            metrics.semantic_vehicle_pixels = self._last_metrics.semantic_vehicle_pixels
            semantic_source = self._last_metrics.semantic_depth_source
            metrics.semantic_depth_decoder = self._last_metrics.semantic_depth_decoder

        if depth is not None and selected_depth_m is None:
            selected_depth_m = self._decode_depth(depth)

        if selected_depth_m is not None and semantic_mask is not None:
            (
                metrics.semantic_depth_distance,
                metrics.semantic_vehicle_pixels,
                depth_source,
            ) = self._semantic_depth_distance(selected_depth_m, semantic_mask)
            if depth_source == "semantic_depth":
                depth_source = semantic_source
            elif semantic_source.startswith("target_roi") or semantic_source.startswith("truth_gated"):
                depth_source = semantic_source
        else:
            metrics.semantic_depth_distance = self._last_metrics.semantic_depth_distance
            depth_source = self._last_metrics.semantic_depth_source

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
            return (
                target_mask,
                total_pixels,
                int(np.count_nonzero(target_mask)),
                "semantic_component_depth",
                depth_m,
                decoder_name,
            )

        depth_m = self._choose_depth_candidate(depth_candidates or {}, vehicle_mask, truth_distance)[0]
        target_mask, target_source = self._target_roi_vehicle_mask(image, vehicle_mask, truth_target)
        if target_source == "target_roi_semantic_depth":
            target_mask = self._filter_mask_by_truth_depth(target_mask, depth_m, truth_distance)
            target_pixels = int(np.count_nonzero(target_mask)) if target_mask is not None else 0
            if target_pixels >= int(self.config.sensor_min_vehicle_pixels):
                return (
                    target_mask,
                    total_pixels,
                    target_pixels,
                    "target_roi_semantic_depth",
                    depth_m,
                    "auto",
                )
            target_source = "target_roi_depth_rejected"

        gated_mask = self._truth_gated_vehicle_mask(vehicle_mask, depth_m, truth_distance)
        if gated_mask is not None:
            return (
                gated_mask,
                total_pixels,
                int(np.count_nonzero(gated_mask)),
                "truth_gated_semantic_depth",
                depth_m,
                "auto",
            )

        if target_source is not None:
            target_pixels = int(np.count_nonzero(target_mask)) if target_mask is not None else 0
            return (
                target_mask if target_mask is not None else np.zeros_like(vehicle_mask, dtype=bool),
                total_pixels,
                target_pixels,
                target_source,
                depth_m,
                "auto",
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
            "auto",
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
            return None, vehicle_pixels, "semantic_depth_miss"

        values = depth_m[vehicle_mask]
        values = values[np.isfinite(values)]
        values = values[
            (values >= float(self.config.sensor_min_detection_distance_m))
            & (values <= float(self.config.sensor_max_detection_distance_m))
        ]
        if values.size == 0:
            return None, vehicle_pixels, "semantic_depth_invalid"
        percentile = float(np.clip(self.config.sensor_depth_percentile, 0.0, 100.0))
        distance = float(np.percentile(values, percentile))
        distance = max(0.0, distance - float(self.config.sensor_depth_distance_offset_m))
        return distance, vehicle_pixels, "semantic_depth"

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
        if truth_distance is not None and best[0] > float(self.config.sensor_component_max_truth_error_m):
            return None
        self._maybe_lock_depth_decoder(best[3], best[0], truth_distance)
        return best[1], best[2], best[3]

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
