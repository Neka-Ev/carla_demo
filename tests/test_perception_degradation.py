from types import SimpleNamespace

from experiments.state import TargetVehicleState, VehicleState
from perception.degradation import DegradationConfig, PerceptionDegrader


def ego_state(t, speed_mps):
    return VehicleState(
        t=t,
        actor_id=1,
        x=0.0,
        y=0.0,
        z=0.0,
        v=speed_mps,
        a=0.0,
        yaw=0.0,
        lane_id=1,
        road_id=1,
        s=0.0,
    )


def target_state(t, distance, speed_mps):
    return TargetVehicleState(
        t=t,
        actor_id=2,
        x=distance,
        y=0.0,
        z=0.0,
        v=speed_mps,
        a=0.0,
        yaw=0.0,
        lane_id=1,
        road_id=1,
        s=distance,
        lateral_offset=0.0,
        longitudinal_gap=distance,
        distance=distance,
    )


def sensor(distance, source="semantic_depth"):
    return SimpleNamespace(
        sensor_estimated_distance=distance,
        semantic_vehicle_pixels=100 if distance is not None else 0,
        sensor_perception_source=source if distance is not None else "semantic_component_fragment",
    )


def degrader():
    return PerceptionDegrader(
        DegradationConfig(
            visibility_limit_m=150.0,
            delay_seconds=0.0,
            fps=50,
            intent_threshold_m=0.0,
            use_sensor_perception=True,
            sensor_fallback_enabled=True,
            sensor_fallback_hold_seconds=0.7,
        )
    )


def test_sensor_miss_uses_short_term_fallback_prediction():
    perception = degrader()

    first = perception.step(
        ego_state(0.0, 20.0),
        target_state(0.0, 30.0, 10.0),
        sensor(30.0),
    )
    assert first.degradation_reason == "sensor_estimated"
    assert first.perceived_distance == 30.0

    fallback = perception.step(
        ego_state(0.2, 20.0),
        target_state(0.2, 28.0, 10.0),
        sensor(None),
    )

    assert fallback.degradation_reason == "sensor_fallback"
    assert fallback.detected_lead_id == 2
    assert fallback.perceived_distance == 28.0
    assert fallback.sensor_perception_used == 1


def test_sensor_fallback_expires_after_hold_window():
    perception = degrader()
    perception.step(
        ego_state(0.0, 20.0),
        target_state(0.0, 30.0, 10.0),
        sensor(30.0),
    )

    expired = perception.step(
        ego_state(1.0, 20.0),
        target_state(1.0, 20.0, 10.0),
        sensor(None),
    )

    assert expired.degradation_reason == "sensor_miss"
    assert expired.detected_lead_id is None
    assert expired.perceived_distance is None
