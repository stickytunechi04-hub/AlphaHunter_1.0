"""
==========================================
ALPHA HUNTER
UTILITIES
==========================================
"""


def to_float(value, default=0.0):
    """Convert API values (None, str, int) to float safely."""

    try:
        if value is None:
            return default
        return float(value)

    except (TypeError, ValueError):
        return default


def to_int(value, default=0):

    return int(to_float(value, default))


def as_dict(value):
    """API fields are sometimes null instead of {}."""

    return value if isinstance(value, dict) else {}


def as_list(value):

    return value if isinstance(value, list) else []
