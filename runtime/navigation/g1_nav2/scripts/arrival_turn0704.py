"""Exclusive pure-rotation selection after the existing obstacle guard."""
import math

TURN_INPUT = '/guidebot/nav2/arrival_turn0704/input'
TURN_OUTPUT = '/guidebot/nav2/arrival_turn0704/guarded'
TURN_STATUS = '/guidebot/nav2/arrival_turn0704/status'
TURN_NODE = 'guidebot_arrival_turn_guard0704'


def guard_parameters(original):
    parameters = dict(original)
    parameters.update(input_topic=TURN_INPUT, output_topic=TURN_OUTPUT,
                      status_topic=TURN_STATUS)
    return {TURN_NODE: {'ros__parameters': parameters}}


def guarded_turn_values(linear_x, linear_y, angular, requested):
    values = (linear_x, linear_y, angular, requested)
    if not all(math.isfinite(value) for value in values):
        raise ValueError('non-finite arrival turn output')
    if abs(linear_x) > 1e-6 or abs(linear_y) > 1e-6:
        raise ValueError('arrival turn guard produced translation')
    # Old sign packets at a direction reversal are not a new turn request.
    if angular*requested <= 0.:
        return (0., 0., 0.)
    return (0., 0., angular)
