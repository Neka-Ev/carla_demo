from __future__ import annotations

import math
import queue
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from utils.carla_setup import setup_carla_path

setup_carla_path()

import carla
from carla import ColorConverter as cc
from sensors.quality import front_camera_transform

try:
    import numpy as np
except ImportError:
    raise RuntimeError("Unable to import numpy. Please install numpy.")

try:
    import pygame
except ImportError:
    raise RuntimeError("Unable to import pygame. Please install pygame.")


@dataclass
class SensorView:
    title: str
    sensor: "carla.Actor"
    inbox: "queue.Queue"
    mode: str
    surface: Optional["pygame.Surface"] = None
    error: Optional[str] = None


class ExperimentVisualizer:
    """Pygame presentation window for synchronous experiment runs."""

    def __init__(self, experiment_world, config):
        self.experiment_world = experiment_world
        self.config = config
        self.width = int(config.display_width)
        self.height = int(config.display_height)
        self.display = None
        self.clock = None
        self.font = None
        self.small_font = None
        self.views = []
        self._closed = False

    def setup(self):
        pygame.init()
        pygame.font.init()
        self.display = pygame.display.set_mode((self.width, self.height), pygame.HWSURFACE | pygame.DOUBLEBUF)
        pygame.display.set_caption("CARLA Experiment Demo - {}".format(self.config.name))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(self._font_path(), 18)
        self.small_font = pygame.font.Font(self._font_path(), 14)
        self._spawn_sensors()
        return self

    def tick(self, frame, sim_elapsed, ego_state, truth_target, degraded, control) -> bool:
        try:
            if self._handle_events():
                return False
            for view in self.views:
                self._drain_sensor(view)
            self._render(frame, sim_elapsed, ego_state, truth_target, degraded, control)
            pygame.display.flip()
            self.clock.tick_busy_loop(max(1, self.config.fps))
            return True
        except Exception as exc:
            self._report_error("visualization tick failed", exc)
            self._render_error("Visualization error: {}".format(exc))
            return False

    def destroy(self):
        self.views = []
        try:
            pygame.quit()
        except RuntimeError:
            pass

    def _spawn_sensors(self):
        world = self.experiment_world.world
        blueprints = world.get_blueprint_library()
        layout = self._layout()
        camera_transform = front_camera_transform(self.experiment_world.ego)

        self._spawn_camera(
            blueprints,
            "sensor.camera.rgb",
            "Front RGB",
            "rgb",
            camera_transform,
            layout["rgb"].width,
            layout["rgb"].height,
        )
        self._spawn_camera(
            blueprints,
            "sensor.camera.depth",
            "Depth",
            "depth",
            camera_transform,
            layout["depth"].width,
            layout["depth"].height,
        )
        self._spawn_camera(
            blueprints,
            "sensor.camera.semantic_segmentation",
            "Semantic",
            "semantic",
            camera_transform,
            layout["semantic"].width,
            layout["semantic"].height,
        )

    def _spawn_camera(self, blueprints, sensor_type, title, mode, transform, width, height):
        try:
            blueprint = blueprints.find(sensor_type)
            blueprint.set_attribute("image_size_x", str(width))
            blueprint.set_attribute("image_size_y", str(height))
            if blueprint.has_attribute("fov"):
                blueprint.set_attribute("fov", str(float(getattr(self.config, "sensor_fov", 90.0))))
            if blueprint.has_attribute("gamma"):
                blueprint.set_attribute("gamma", "2.2")
            if blueprint.has_attribute("sensor_tick"):
                blueprint.set_attribute("sensor_tick", str(self.config.fixed_delta_seconds))
            self._spawn_sensor(blueprint, title, mode, transform)
        except Exception as exc:
            self._add_failed_view(title, mode, exc)

    def _spawn_sensor(self, blueprint, title, mode, transform):
        sensor = self.experiment_world.world.try_spawn_actor(
            blueprint,
            transform,
            attach_to=self.experiment_world.ego,
            attachment_type=carla.AttachmentType.Rigid,
        )
        if sensor is None:
            raise RuntimeError("CARLA returned no actor for {}".format(title))
        inbox = queue.Queue(maxsize=2)
        sensor.listen(lambda data: self._push_latest(inbox, data))
        self.experiment_world.sensors.append(sensor)
        self.views.append(SensorView(title=title, sensor=sensor, inbox=inbox, mode=mode))

    def _add_failed_view(self, title, mode, exc):
        message = "{} unavailable: {}".format(title, exc)
        print("[visualization] {}".format(message))
        self.views.append(SensorView(title=title, sensor=None, inbox=queue.Queue(maxsize=1), mode=mode, error=message))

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

    def _drain_sensor(self, view: SensorView):
        if view.sensor is None:
            return
        latest = None
        while True:
            try:
                latest = view.inbox.get_nowait()
            except queue.Empty:
                break
        if latest is None:
            return
        try:
            view.surface = self._image_to_surface(latest, view.mode)
            view.error = None
        except Exception as exc:
            view.error = "{} parse failed: {}".format(view.title, exc)
            self._report_error(view.error, exc)

    def _image_to_surface(self, image, mode):
        if mode == "depth":
            image.convert(cc.LogarithmicDepth)
        elif mode == "semantic":
            image.convert(cc.CityScapesPalette)
        else:
            image.convert(cc.Raw)
        array = np.frombuffer(image.raw_data, dtype=np.uint8)
        array = np.reshape(array, (image.height, image.width, 4))
        array = array[:, :, :3]
        array = array[:, :, ::-1]
        return pygame.surfarray.make_surface(array.swapaxes(0, 1))

    def _render(self, frame, sim_elapsed, ego_state, truth_target, degraded, control):
        self.display.fill((18, 20, 22))
        layout = self._layout()
        self._draw_panel(self.views[0] if self.views else None, layout["rgb"])

        for idx, view in enumerate(self.views[1:3]):
            self._draw_panel(view, layout["depth"] if idx == 0 else layout["semantic"])

        self._draw_birdseye(layout["bird"], truth_target, degraded)
        self._draw_status(layout["status"], frame, sim_elapsed, ego_state, truth_target, degraded, control)

    def _layout(self):
        margin = 12
        main_rect = pygame.Rect(margin, margin, int(self.width * 0.68), self.height - margin * 2)
        side_x = main_rect.right + 12
        side_w = self.width - side_x - 12
        main_h = int(self.height * 0.66)
        thumb_h = max(150, int((self.height - 48) / 3))
        depth_rect = pygame.Rect(side_x, 12, side_w, thumb_h)
        semantic_rect = pygame.Rect(side_x, 12 + thumb_h + 12, side_w, thumb_h)
        bird_y = 12 + 2 * (thumb_h + 12)
        return {
            "rgb": pygame.Rect(margin, margin, main_rect.width, main_h),
            "depth": depth_rect,
            "semantic": semantic_rect,
            "bird": pygame.Rect(side_x, bird_y, side_w, self.height - bird_y - 12),
            "status": pygame.Rect(12, main_h + 24, main_rect.width, self.height - main_h - 36),
        }

    def _draw_panel(self, view: Optional[SensorView], rect):
        pygame.draw.rect(self.display, (30, 34, 38), rect, border_radius=4)
        if view and view.surface:
            image = pygame.transform.smoothscale(view.surface, rect.size)
            self.display.blit(image, rect.topleft)
        elif view and view.error:
            self._draw_wrapped_text(view.error, rect, (238, 116, 116))
        else:
            label = self.font.render("Waiting for sensor...", True, (180, 188, 196))
            self.display.blit(label, label.get_rect(center=rect.center))
        if view:
            self._draw_tag(rect.x + 10, rect.y + 10, view.title)

    def _draw_status(self, rect, frame, sim_elapsed, ego_state, truth_target, degraded, control):
        pygame.draw.rect(self.display, (25, 29, 33), rect, border_radius=4)
        title = "{} / {}".format(self.config.name, self.config.group)
        left_w = max(360, rect.width - 210)
        y = rect.y + 10
        self._draw_label_value(rect.x + 12, y, title, "", highlight=True)
        y += 26
        self._draw_label_value(
            rect.x + 12,
            y,
            "Run",
            "{}   frame {}   t={:.2f}s".format(self.config.scenario, frame, sim_elapsed),
        )
        y += 20
        self._draw_label_value(
            rect.x + 12,
            y,
            "Ego",
            "{:.1f} km/h   a={:.2f} m/s2   lane {}   road {}".format(
                ego_state.v * 3.6,
                ego_state.a,
                ego_state.lane_id,
                ego_state.road_id,
            ),
        )
        y += 20
        self._draw_label_value(rect.x + 12, y, "Truth", self._target_text(ego_state, truth_target))
        y += 20
        self._draw_label_value(rect.x + 12, y, "Perceived", self._perception_text(degraded), max_width=left_w)
        self._draw_control_bars(rect, control)

    def _draw_control_bars(self, rect, control):
        bar_w = 160
        x = rect.right - bar_w - 18
        y = rect.y + 20
        for label, value, min_value, max_value in (
            ("Throttle", control.throttle, 0.0, 1.0),
            ("Brake", control.brake, 0.0, 1.0),
            ("Steer", control.steer, -1.0, 1.0),
        ):
            text = self.small_font.render(label, True, (210, 218, 224))
            self.display.blit(text, (x, y))
            bar_rect = pygame.Rect(x, y + 18, bar_w, 8)
            pygame.draw.rect(self.display, (70, 76, 84), bar_rect, border_radius=2)
            if min_value < 0.0:
                center_x = bar_rect.x + bar_rect.width // 2
                pygame.draw.line(self.display, (170, 178, 186), (center_x, bar_rect.y - 2), (center_x, bar_rect.bottom + 2), 1)
                fill_w = int(min(1.0, abs(value)) * (bar_w / 2))
                if value >= 0.0:
                    fill_rect = pygame.Rect(center_x, bar_rect.y, fill_w, bar_rect.height)
                else:
                    fill_rect = pygame.Rect(center_x - fill_w, bar_rect.y, fill_w, bar_rect.height)
            else:
                normalized = (value - min_value) / (max_value - min_value)
                fill_w = int(max(0.0, min(1.0, normalized)) * bar_w)
                fill_rect = pygame.Rect(x, y + 18, fill_w, 8)
            color = (238, 116, 116) if label == "Brake" and value > 0.05 else (84, 190, 140)
            pygame.draw.rect(self.display, color, fill_rect, border_radius=2)
            value_text = self.small_font.render("{:.2f}".format(value), True, (225, 231, 236))
            self.display.blit(value_text, (bar_rect.right - value_text.get_width(), y))
            y += 42

    def _draw_birdseye(self, rect, truth_target, degraded):
        pygame.draw.rect(self.display, (25, 29, 33), rect, border_radius=4)
        title = self.small_font.render("Relative View", True, (245, 248, 250))
        self.display.blit(title, (rect.x + 10, rect.y + 8))
        plot = rect.inflate(-28, -42)
        plot.y += 20
        pygame.draw.rect(self.display, (20, 23, 26), plot, border_radius=3)
        center_x = plot.centerx
        ego_y = plot.bottom - 30
        lane_px = max(22, int(plot.width / 5))
        for offset in (-1.5, -0.5, 0.5, 1.5):
            x = int(center_x + offset * lane_px)
            pygame.draw.line(self.display, (72, 78, 84), (x, plot.y + 8), (x, plot.bottom - 8), 1)
        self._draw_vehicle_marker(center_x, ego_y, (82, 156, 255), "ego")

        if truth_target is not None:
            lateral_offset = self._display_lateral_offset(truth_target)
            x = int(center_x + np.clip(lateral_offset / 3.5, -2.0, 2.0) * lane_px)
            y = int(ego_y - np.clip(truth_target.longitudinal_gap, 0.0, 80.0) / 80.0 * (plot.height - 55))
            self._draw_vehicle_marker(x, y, (84, 190, 140), "truth")
        if degraded.perceived_distance is not None:
            y = int(ego_y - np.clip(degraded.perceived_distance, 0.0, 80.0) / 80.0 * (plot.height - 55))
            pygame.draw.circle(self.display, (255, 220, 80), (center_x, y), 6, 2)
        if truth_target is None and degraded.perceived_distance is None:
            surface = self.small_font.render("no target", True, (180, 188, 196))
            self.display.blit(surface, surface.get_rect(center=plot.center))

    def _draw_vehicle_marker(self, x, y, color, label):
        vehicle = pygame.Rect(0, 0, 18, 30)
        vehicle.center = (x, y)
        pygame.draw.rect(self.display, color, vehicle, border_radius=3)
        text = self.small_font.render(label, True, (230, 236, 240))
        self.display.blit(text, (vehicle.right + 6, vehicle.y + 6))

    def _draw_label_value(self, x, y, label, value, highlight=False, max_width=None):
        color = (245, 248, 250) if highlight else (142, 151, 160)
        font = self.font if highlight else self.small_font
        label_text = label if not value else "{}:".format(label)
        label_surface = font.render(label_text, True, color)
        self.display.blit(label_surface, (x, y))
        if not value:
            return
        value_x = x + label_surface.get_width() + 8
        value_surface = self.small_font.render(value, True, (218, 226, 232))
        if max_width is not None and value_surface.get_width() > max_width - label_surface.get_width() - 8:
            value = self._ellipsize(value, max_width - label_surface.get_width() - 8)
            value_surface = self.small_font.render(value, True, (218, 226, 232))
        self.display.blit(value_surface, (value_x, y + 2))

    def _ellipsize(self, text, max_width):
        if self.small_font.size(text)[0] <= max_width:
            return text
        suffix = "..."
        while text and self.small_font.size(text + suffix)[0] > max_width:
            text = text[:-1]
        return text + suffix

    def _draw_tag(self, x, y, text):
        surface = self.small_font.render(text, True, (255, 255, 255))
        padding = 6
        rect = pygame.Rect(x, y, surface.get_width() + padding * 2, surface.get_height() + padding)
        tag = pygame.Surface(rect.size, pygame.SRCALPHA)
        tag.fill((0, 0, 0, 135))
        self.display.blit(tag, rect.topleft)
        self.display.blit(surface, (x + padding, y + padding // 2))

    @staticmethod
    def _target_text(ego_state, target):
        if target is None:
            return "none"
        ttc = math.inf
        if target.distance is not None:
            closing_speed = ego_state.v - target.v
            if closing_speed > 0.01:
                ttc = target.distance / closing_speed
        ttc_text = "inf" if math.isinf(ttc) else "{:.1f}s".format(ttc)
        lateral_offset = ExperimentVisualizer._display_lateral_offset(target)
        intent_offset = target.lateral_offset
        lateral_text = "{:.1f}m".format(lateral_offset)
        if abs(intent_offset - lateral_offset) > 0.05:
            lateral_text = "{}  intent {:.1f}m".format(lateral_text, intent_offset)
        return "id {}  dist {:.1f}m  gap {:.1f}m  lateral {}  speed {:.1f}km/h  ttc {}".format(
            target.actor_id,
            target.distance,
            target.longitudinal_gap,
            lateral_text,
            target.v * 3.6,
            ttc_text,
        )

    @staticmethod
    def _display_lateral_offset(target):
        return (
            target.actual_lateral_offset
            if getattr(target, "actual_lateral_offset", None) is not None
            else target.lateral_offset
        )

    @staticmethod
    def _perception_text(degraded):
        if degraded.perceived_distance is None:
            target = "none"
        else:
            target = "id {}  dist {:.1f}m  speed {:.1f}km/h".format(
                degraded.detected_lead_id,
                degraded.perceived_distance,
                (degraded.perceived_v or 0.0) * 3.6,
            )
        return "{}  reason={}  delay={} frames  visibility={:.1f}m  changing={}".format(
            target,
            degraded.degradation_reason,
            degraded.delay_steps,
            degraded.visibility_limit_m,
            degraded.is_target_changing,
        ) + "  source={}".format(getattr(degraded, "perception_source", "truth_degraded"))

    def _handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self._closed = True
            elif event.type == pygame.KEYUP and event.key == pygame.K_ESCAPE:
                self._closed = True
        return self._closed

    def _render_error(self, message):
        self.display.fill((18, 20, 22))
        rect = pygame.Rect(24, 24, self.width - 48, self.height - 48)
        pygame.draw.rect(self.display, (40, 26, 28), rect, border_radius=4)
        self._draw_wrapped_text(
            "{}\nSee outputs/experiments/visualization_error.log for details.\nPress ESC or close the window.".format(message),
            rect.inflate(-24, -24),
            (255, 220, 220),
        )
        pygame.display.flip()
        pygame.time.wait(2500)

    def _draw_wrapped_text(self, text, rect, color):
        x = rect.x + 12
        y = rect.y + 12
        max_width = max(40, rect.width - 24)
        for raw_line in str(text).splitlines():
            words = raw_line.split(" ") or [""]
            line = ""
            for word in words:
                candidate = word if not line else "{} {}".format(line, word)
                if self.small_font.size(candidate)[0] <= max_width:
                    line = candidate
                    continue
                if line:
                    surface = self.small_font.render(line, True, color)
                    self.display.blit(surface, (x, y))
                    y += 18
                line = word
            if line:
                surface = self.small_font.render(line, True, color)
                self.display.blit(surface, (x, y))
                y += 18
            y += 4
            if y > rect.bottom - 18:
                break

    def _report_error(self, context, exc):
        print("[visualization] {}: {}".format(context, exc))
        traceback.print_exc()
        output_dir = Path(self.config.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        with (output_dir / "visualization_error.log").open("a", encoding="utf-8") as handle:
            handle.write("\n[{}] {}\n".format(self.config.name, context))
            handle.write(traceback.format_exc())

    @staticmethod
    def _font_path():
        default = pygame.font.match_font(pygame.font.get_default_font())
        return default or None
