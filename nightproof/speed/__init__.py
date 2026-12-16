"""Safe speed per stretch and legal limits (features 4 and 5)."""
from .limits import LEGAL, legal_limit
from .physics import curve_speed, seeing_distance, speed_to_slow_within, speed_to_stop_within, stopping_distance
from .stretch import compute_stretches

__all__ = ["LEGAL", "legal_limit", "stopping_distance", "speed_to_stop_within", "speed_to_slow_within",
           "curve_speed", "seeing_distance", "compute_stretches"]
