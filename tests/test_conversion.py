"""Tests of the conversion between the values of the hub and Home Assistant."""

import pytest

from custom_components.wms_webcontrol_pro.conversion import (
    closed_tilts,
    open_tilt,
    percentage_from_position,
    position_from_percentage,
    rotation_to_tilt,
    tilt_angles,
    tilt_to_rotation,
)


@pytest.mark.parametrize(
    ("percentage", "position"),
    [(0, 100), (100, 0), (37.4, 63), (37.6, 62), (None, None)],
)
def test_position_is_the_inverse_percentage(
    percentage: float | None, position: int | None
) -> None:
    """Percentage 0 of the hub is open, position 100 of Home Assistant too."""
    assert position_from_percentage(percentage) == position


@pytest.mark.parametrize(("position", "percentage"), [(100, 0), (0, 100), (30, 70)])
def test_percentage_of_a_position(position: int, percentage: float) -> None:
    """A position becomes the percentage that is sent to the hub."""
    assert percentage_from_position(position) == percentage


@pytest.mark.parametrize(
    ("rotation", "tilt"),
    [(-75, 100), (-38, 75), (0, 50), (38, 25), (75, 0), (-127, 100), (127, 0)],
)
def test_rotation_to_tilt_is_linear_and_limited(rotation: int, tilt: int) -> None:
    """The minimum rotation is tilt 100, beyond the limits the nearest end."""
    assert rotation_to_tilt(rotation, -75, 75) == tilt


@pytest.mark.parametrize(
    ("tilt", "rotation"),
    [(100, -75), (75, -37), (50, 0), (25, 38), (0, 75), (120, -75), (-5, 75)],
)
def test_tilt_to_rotation_stays_within_the_limits(tilt: int, rotation: int) -> None:
    """A tilt becomes a whole rotation within the limits."""
    assert tilt_to_rotation(tilt, -75, 75) == rotation


def test_rotation_to_tilt_without_a_range() -> None:
    """Limits without width give tilt 0."""
    assert rotation_to_tilt(0, 0, 0) == 0


@pytest.mark.parametrize(
    ("minimum", "maximum", "tilt"),
    [
        (-75, 75, 50),
        (-90, 90, 50),
        (-75, 78, 51),
        (-60, 80, 57),
        (-75, 0, 0),
        (0, 75, 100),
        (10, 75, 100),
        (-75, -10, 0),
        (-74.6, 74.4, 50),
    ],
)
def test_open_tilt_is_the_tilt_of_the_open_rotation(
    minimum: float, maximum: float, tilt: int
) -> None:
    """The open rotation of the library, 0 or the limit closest to it."""
    assert open_tilt(minimum, maximum) == tilt


@pytest.mark.parametrize(
    ("minimum", "maximum", "closed"),
    [
        (-75, 75, [0, 100]),
        (-75, 78, [0]),
        (-74.6, 74.4, [100]),
        (-90, 90, [0, 100]),
        (-60, 80, [0]),
        (-100, 50, [100]),
        (-50, 100, [0]),
        (-75, 0, [100]),
        (10, 75, [0]),
        (-75, -10, [100]),
        (0, 0, [100]),
    ],
)
def test_closed_tilts_are_the_ends_of_the_closed_rotations(
    minimum: float, maximum: float, closed: list[int]
) -> None:
    """The flattest ends close, tilt 0 first, never the end of the open tilt."""
    assert closed_tilts(minimum, maximum) == closed


@pytest.mark.parametrize(
    ("minimum", "maximum", "angles"),
    [
        (-75, 75, (75, -75)),
        (-60, 80, (80, -60)),
        (-74.6, 74.4, (74, -75)),
        (-127, 127, (90, -90)),
        (-75, 0, (0, -75)),
        (0, 0, None),
        (10, 5, None),
        (-0.4, 0.4, None),
        (91, 127, None),
    ],
)
def test_tilt_angles_follow_the_limits(
    minimum: float, maximum: float, angles: tuple[int, int] | None
) -> None:
    """The angles at tilt 0 and tilt 100, None without two different angles."""
    assert tilt_angles(minimum, maximum) == angles
