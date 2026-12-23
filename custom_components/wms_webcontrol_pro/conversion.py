"""Conversion between the values of the hub and those of Home Assistant.

The library uses the values of the hub: the percentage of a drive is 0 open
and 100 closed, the rotation of slats is in degrees, 0 is horizontal. A cover
of Home Assistant has a position (0 closed, 100 open) and a tilt from 0 to
100. The minimum rotation is tilt 100 and the maximum rotation tilt 0, so
the slats that the hub turns to the minimum when it drives up show tilt 100.
The position of an awning is the percentage itself, 0 retracted (closed).
"""

import math

from pywmswebcontrolpro.travel import clamp_percent, closed_rotations, open_rotation


def position_from_percentage(percentage: float | None) -> int | None:
    """Return the position of a percentage of the hub."""
    if percentage is None:
        return None
    return int(100 - clamp_percent(percentage) + 0.5)


def position_from_extension(percentage: float | None) -> int | None:
    """Return the position of an awning, the percentage that it is extended."""
    if percentage is None:
        return None
    return int(clamp_percent(percentage) + 0.5)


def percentage_from_position(position: float) -> float:
    """Return the percentage of the hub of a position."""
    return 100 - clamp_percent(position)


def rotation_to_tilt(rotation: float, minimum: float, maximum: float) -> int:
    """Convert a rotation to a tilt, a rotation beyond the limits to the nearest end."""
    span = maximum - minimum
    if span <= 0:
        return 0
    return int(clamp_percent(100 * (maximum - rotation) / span) + 0.5)


def tilt_to_rotation(tilt: float, minimum: float, maximum: float) -> int:
    """Convert a tilt to a rotation within the limits, the hub takes whole degrees."""
    rotation = maximum - clamp_percent(tilt) / 100 * (maximum - minimum)
    return math.floor(rotation + 0.5)


def open_tilt(minimum: float, maximum: float) -> int:
    """Return the tilt of the open rotation of the library."""
    return rotation_to_tilt(open_rotation(minimum, maximum), minimum, maximum)


def closed_tilts(minimum: float, maximum: float) -> list[int]:
    """Return the tilts of the closed rotations of the library, the first to close to.

    Home Assistant takes the ends only: the maximum rotation is tilt 0, the
    minimum tilt 100. The end of the open tilt is left out. Only limits
    without width have no other end, then the other tilt is closed.
    """
    opened = open_tilt(minimum, maximum)
    upper = math.floor(maximum + 0.5)
    tilts = [
        tilt
        for tilt in (
            0 if rotation == upper else 100
            for rotation in closed_rotations(minimum, maximum)
        )
        if tilt != opened
    ]
    return tilts or [100 - opened]


def rotation_to_angle(rotation: float) -> int:
    """Convert a rotation to a slat angle in whole degrees from -90 to 90."""
    return max(-90, min(90, math.floor(rotation + 0.5)))


def tilt_angles(minimum: float, maximum: float) -> tuple[int, int] | None:
    """Return the slat angles at tilt 0 and at tilt 100.

    None if the limits do not give two different angles.
    """
    if maximum <= minimum:
        return None
    start, end = rotation_to_angle(maximum), rotation_to_angle(minimum)
    if start == end:
        return None
    return start, end
