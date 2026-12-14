"""Strict JSON decoding untuk protokol dan wire format V2."""

import json


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"Konstanta JSON tidak standar: {value}")


def strict_json_loads(raw_text):
    """Decode JSON dan tolak duplicate keys serta konstanta nonstandar."""
    return json.loads(
        raw_text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_constant,
    )
