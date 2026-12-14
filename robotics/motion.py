"""Free-space target following. No obstacle avoidance, path planning or motor dynamics."""
import math

from robotics.hardware import Pose, wrap_angle

ARRIVAL_TOLERANCE_M = 0.05
TURN_IN_PLACE_RAD = 0.35
HEADING_GAIN = 2.5
DISTANCE_GAIN = 1.5
CRAWL_MPS = 0.05


def go_to(pose: Pose, target: tuple[float, float], speed_mps: float,
          turn_rate_radps: float) -> tuple[float, float, float]:
    """Return (linear m/s, angular rad/s, remaining m) that drives `pose` towards `target`.

    Turn on the spot until roughly facing the target, then drive while correcting heading and
    slowing down near the end. Zero velocity means the target is reached.
    """
    dx, dy = target[0] - pose.x_m, target[1] - pose.y_m
    remaining = math.hypot(dx, dy)
    if remaining <= ARRIVAL_TOLERANCE_M:
        return 0.0, 0.0, remaining
    error = wrap_angle(math.atan2(dy, dx) - pose.yaw_rad)
    angular = max(-turn_rate_radps, min(turn_rate_radps, HEADING_GAIN * error))
    if abs(error) > TURN_IN_PLACE_RAD:
        return 0.0, angular, remaining
    return min(speed_mps, max(CRAWL_MPS, DISTANCE_GAIN * remaining)), angular, remaining
