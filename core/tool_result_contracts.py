"""Operational failure envelopes; these checks never establish scientific truth."""
import json
import math


def failure_markers(output):
    """Inspect explicit envelopes, not error mentions inside scientific prose.

    Only result/data wrappers are traversed. Measurement objects and quoted
    observations are not interpreted as service status. Numeric error estimates
    remain valid data. Ambiguous JSON or non-boolean success is not success.
    """
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate key')
            result[key] = value
        return result

    def constant(value):
        raise ValueError('nonfinite number')

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('nonfinite number')
        return number

    try:
        value = output
        if isinstance(value, str):
            if not value.lstrip().startswith(('{', '[')):
                return []
            value = json.loads(value, object_pairs_hook=pairs, parse_constant=constant, parse_float=finite_float)
        elif isinstance(value, (dict, list)):
            json.dumps(value, allow_nan=False)
        else:
            return []
    except (ValueError, TypeError, RecursionError, OverflowError):
        return ['invalid structured tool output']

    markers = []
    def inspect(item, depth=0):
        if depth > 32:
            markers.append('tool envelope exceeds supported depth')
            return
        if isinstance(item, list):
            for entry in item:
                inspect(entry, depth+1)
            return
        if not isinstance(item, dict):
            return
        if 'success' in item:
            if item['success'] is False:
                markers.append('service reported success:false')
            elif type(item['success']) is not bool:
                markers.append('service success flag is not boolean')
        error = item.get('error')
        if ((isinstance(error, str) and error.strip())
                or (isinstance(error, (dict, list)) and error) or error is True):
            markers.append('service reported error')
        status = item.get('status')
        if isinstance(status, str) and status.strip().lower() in {
            'error', 'failed', 'failure', 'unavailable', 'unsupported',
            'not_implemented', 'timeout', 'cancelled', 'canceled',
        }:
            markers.append('service reported unavailable or failed status')
        if item.get('scientific_result_produced') is False:
            markers.append('service produced no scientific result')
        for key in ('result', 'data'):
            inspect(item.get(key), depth+1)
    inspect(value)
    return list(dict.fromkeys(markers))
