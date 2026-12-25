import builtins
import math
import socket

import numpy as np
import pytest
from PIL import Image

from backend.privacy_scrubber import (
    extract_doorway_features,
    create_synthetic_depth_frame,
    get_audit_counters,
    reset_audit_counters
)


@pytest.fixture(autouse=True)
def clean_audit_counters():
    reset_audit_counters()


def test_no_image_arrays_or_point_clouds_in_output():
    synth = create_synthetic_depth_frame(door_width_m=0.91, door_distance_m=2.5)
    out = extract_doorway_features(synth)

    assert out["status"] == "SUCCESS"
    assert out["doorway_detected"] is True

    # Check that width, lateral offset, approach angle, distance are float scalars
    for key in ["width", "lateral_offset", "approach_angle", "distance"]:
        assert key in out
        assert isinstance(out[key], float)

    # Strictly assert that NO numpy array or point cloud vector exists anywhere in out
    for k, v in out.items():
        assert not isinstance(v, np.ndarray), f"Key '{k}' contains an ndarray!"
        if isinstance(v, (list, tuple)):
            for item in v:
                assert not isinstance(item, (list, tuple, np.ndarray)), f"Key '{k}' contains nested sequence!"


def test_nothing_is_written_or_sent_while_measuring(monkeypatch):
    synth = create_synthetic_depth_frame(door_width_m=1.0, door_distance_m=3.0)
    rgb = np.zeros((480, 640, 3), dtype=np.uint8)

    def forbidden(*args, **kwargs):
        raise AssertionError("the measurement tried to use a file or the network")
    for target, name in ((builtins, "open"), (np, "save"), (np, "savez"), (Image.Image, "save"), (socket, "socket"),
                         (socket, "create_connection")):
        monkeypatch.setattr(target, name, forbidden)
    out = extract_doorway_features(synth, rgb_image=rgb)
    monkeypatch.undo()

    assert out["doorway_detected"] and get_audit_counters()["rgb_discarded"] == 1


# Angled walls only work with a narrow view: at the edge of a wide one the wall itself looks as deep as an opening.
@pytest.mark.parametrize("hfov,side,angle", [
    *((hfov, side, 0.0) for hfov in (65.0, 87.0, 121.0) for side in (-0.4, 0.0, 0.4)), (65.0, 0.0, -15.0), (65.0, 0.0, 15.0)])
def test_measures_a_doorway_drawn_independently(hfov, side, angle):
    """Every pixel is traced to the wall here, and stores the distance along the camera axis like a real depth camera."""
    width, forward, columns = 0.90, 2.0, 640
    across = np.tan(math.radians(hfov / 2)) * (np.arange(columns) - columns / 2) / (columns / 2)
    a = math.radians(angle)
    # The wall passes through (side, forward) in direction (cos a, -sin a). A pixel's ray is z * (across, 1).
    z = (side * math.sin(a) + forward * math.cos(a)) / (across * math.sin(a) + math.cos(a))
    along = (across * z - side) * math.cos(a) - (z - forward) * math.sin(a)
    row = np.where(np.abs(along) < width / 2, z + 3.0, z)
    out = extract_doorway_features(np.tile(row, (480, 1)), hfov_deg=hfov)

    assert out["width_m"] == pytest.approx(width, abs=0.06)
    assert out["lateral_offset_m"] == pytest.approx(side, abs=0.05)
    assert out["distance_m"] == pytest.approx(forward, abs=0.05)
    assert out["approach_angle_deg"] == pytest.approx(angle, abs=2.0)


def test_rgb_is_immediately_discarded():
    rgb_received = np.ones((100, 100, 3), dtype=np.uint8) * 200
    synth = create_synthetic_depth_frame(door_width_m=0.81, door_distance_m=2.0)

    out = extract_doorway_features(synth, rgb_image=rgb_received)
    audit = get_audit_counters()

    assert audit["rgb_discarded"] == 1
    assert "rgb" not in out
    assert "rgb_image" not in out
    assert "image" not in out


def test_processes_npy_file(tmp_path):
    depth_array = create_synthetic_depth_frame(door_width_m=0.91, door_distance_m=2.2)
    npy_file = tmp_path / "test_depth.npy"
    np.save(npy_file, depth_array)

    out = extract_doorway_features(npy_file)
    assert out["doorway_detected"] is True
    assert abs(out["width_m"] - 0.91) < 0.15
    assert abs(out["distance_m"] - 2.2) < 0.25


def test_processes_16bit_png(tmp_path):
    # 16-bit millimeter depth PNG (standard RealSense / NYU Depth format)
    depth_array = create_synthetic_depth_frame(door_width_m=1.1, door_distance_m=2.8)
    depth_mm = (depth_array * 1000.0).astype(np.uint16)

    png_file = tmp_path / "test_depth_16bit.png"
    Image.fromarray(depth_mm).save(png_file)

    out = extract_doorway_features(png_file)
    assert out["doorway_detected"] is True
    assert abs(out["width_m"] - 1.1) < 0.20
    assert abs(out["distance_m"] - 2.8) < 0.35
