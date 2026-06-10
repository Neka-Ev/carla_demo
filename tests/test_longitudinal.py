from experiments.state import DegradedPerception, VehicleState
from control.longitudinal import PIDCarFollowingController


def vehicle_state(speed_mps):
    return VehicleState(
        t=0.0,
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


def perception(distance=None, lead_speed=None, lead_accel=0.0):
    return DegradedPerception(
        t=0.0,
        detected_lead_id=2 if distance is not None and lead_speed is not None else None,
        perceived_v=lead_speed,
        perceived_distance=distance,
        perceived_a=lead_accel if distance is not None else None,
        is_target_changing=False,
        degradation_reason="visible" if distance is not None else "no_target",
        delay_steps=0,
        visibility_limit_m=150.0,
    )


def test_far_lead_does_not_trigger_braking():
    controller = PIDCarFollowingController(cruise_speed_mps=22.22)

    throttle, brake = controller.run_step(
        vehicle_state(22.0),
        perception(distance=70.0, lead_speed=20.5),
        dt=0.02,
    )

    assert throttle > 0.0
    assert brake == 0.0


def test_close_slow_lead_triggers_braking():
    controller = PIDCarFollowingController(cruise_speed_mps=22.22)

    throttle, brake = controller.run_step(
        vehicle_state(22.0),
        perception(distance=18.0, lead_speed=12.0, lead_accel=-5.0),
        dt=0.02,
    )

    assert throttle == 0.0
    assert brake > 0.0


def test_stopped_ego_without_hazard_gets_restart_throttle():
    controller = PIDCarFollowingController(cruise_speed_mps=22.22)

    throttle, brake = controller.run_step(
        vehicle_state(0.1),
        perception(distance=None, lead_speed=None),
        dt=0.02,
    )

    assert throttle > 0.0
    assert brake == 0.0
