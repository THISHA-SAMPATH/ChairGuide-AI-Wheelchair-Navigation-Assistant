"""Live driving by a real person: joystick, dead-man rule, voice settings and the browser connection."""
import math
import time

import numpy as np
import pytest

pytest.importorskip("mujoco")
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from backend import live, nebius_client, worlds as wd
from backend.main import app


def _world(boxes=(), walls=()):
    return wd.World(id="t", label="t", description="t", bounds=(-4, -2, 4, 9), start={"x": 0, "y": 0}, route=[(0, 6)],
                    boxes=list(boxes), walls=list(walls))


BOX = {"name": "box", "center": (0.25, 3.0), "size": (0.5, 0.5, 1.2)}


def _drive(session, seconds, forward=0.0, turn=0.0, override=False, begin=0.0):
    """Hold the joystick for a while. Returns the states."""
    states = []
    for i in range(round(seconds * 50)):
        now = begin + i * 0.02
        session.receive(live.LiveMessage(joystick={"forward": forward, "turn": turn, "override": override}), now)
        session.step(now)
        states.append(session.scene.state)
    return states


def test_chair_stops_when_the_messages_stop():
    session = live.LiveDrive(_world())
    assert _drive(session, 3, forward=1)[-1]["v"] > 0.5
    for i in range(100):                             # the browser has gone quiet
        session.step(3.0 + i * 0.02)
    assert abs(session.scene.state["v"]) < 0.01


@pytest.mark.parametrize("assist", [True, False])
def test_chair_never_moves_without_the_driver(assist):
    session = live.LiveDrive(wd.load_worlds()["office_corridor"], assist=assist)
    start = session.scene.state
    end = _drive(session, 5)[-1]
    assert math.dist((start["x"], start["y"]), (end["x"], end["y"])) < 0.01
    assert abs(end["heading_rad"] - start["heading_rad"]) < 0.01


def test_right_turns_right_and_back_goes_back():
    session = live.LiveDrive(_world(), assist=False)
    assert _drive(session, 1, turn=1)[-1]["omega"] > 0.3
    session = live.LiveDrive(_world(), assist=False)
    assert -live.REVERSE_MPS - 0.05 < _drive(session, 2, forward=-1)[-1]["v"] < -0.2


def test_stop_holds_until_resume_even_with_the_joystick_and_override_held():
    session = live.LiveDrive(_world())
    _drive(session, 2, forward=1)
    session.receive(live.LiveMessage(stop=True), 2)
    assert abs(_drive(session, 3, forward=1, override=True, begin=2)[-1]["v"]) < 0.01
    session.receive(live.LiveMessage(settings={"speed_cap_mps": 1.0}), 5)
    assert abs(_drive(session, 1, forward=1, begin=5)[-1]["v"]) < 0.01      # a new setting does not resume
    session.receive(live.LiveMessage(stop=False), 6)
    assert _drive(session, 2, forward=1, begin=6)[-1]["v"] > 0.3


@pytest.mark.parametrize("assist", [True, False])
def test_spoken_speed_limit_is_obeyed(assist):
    answer = nebius_client._fallback_compile_voice("slow down")
    session = live.LiveDrive(_world(), assist=assist)
    session.receive(live.LiveMessage(settings={k: answer[k] for k in live.Settings.model_fields}), 0)
    assert 0.3 < max(s["v"] for s in _drive(session, 4, forward=1)) < answer["speed_cap_mps"] + 0.05


def _gap_to_box(margin):
    session = live.LiveDrive(_world([BOX]))
    session.receive(live.LiveMessage(settings={"clearance_margin_m": margin}), 0)
    states = _drive(session, 9, forward=1)
    assert not session.touches and states[-1]["y"] > 3.5
    return min(wd.chair_gap((x, y), s, session.scene.sim.spec) for s in states for x in (0, .25, .5) for y in (2.75, 3.25))


def test_asking_for_more_room_leaves_more_room():
    assert _gap_to_box(0.50) > _gap_to_box(0.15) + 0.10


def test_no_voice_setting_weakens_the_safety_check():
    session = live.LiveDrive(_world([{"name": "wall", "center": (0, 3.0), "size": (6, 0.2, 1.5)}]))
    session.receive(live.LiveMessage(settings={"speed_cap_mps": 1.0, "clearance_margin_m": 0.05}), 0)
    states = _drive(session, 9, forward=1)
    assert not session.touches and max(s["v"] for s in states) < live.TOP_SPEED_MPS + 0.05


def test_careful_doors_are_taken_slowly():
    walls = [{"name": "w", "start": (-3, 3), "end": (3, 3), "doors": [{"name": "d", "at": 2.55, "width": 0.9}]}]

    def speed_in_door(mode):
        session = live.LiveDrive(_world(walls=walls))
        session.receive(live.LiveMessage(settings={"door_mode": mode}), 0)
        states = _drive(session, 16, forward=1)
        assert not session.touches
        inside = [s["v"] for s in states if abs(s["y"] - 3) < 0.4]
        assert inside, "never reached the door"
        return float(np.mean(inside))

    assert speed_in_door("cautious") < 0.33 < speed_in_door("standard")


@pytest.mark.parametrize("margin", [0.30, 0.50])
def test_wanting_more_room_does_not_keep_the_chair_out_of_a_doorway(margin):
    walls = [{"name": "w", "start": (-3, 3), "end": (3, 3), "doors": [{"name": "d", "at": 2.575, "width": 0.85}]}]
    session = live.LiveDrive(_world(walls=walls))
    session.receive(live.LiveMessage(settings={"clearance_margin_m": margin}), 0)
    assert _drive(session, 20, forward=1)[-1]["y"] > 3.8 and not session.touches


def test_letting_go_near_the_destination_counts_as_arrived():
    session = live.LiveDrive(_world())
    session.receive(live.LiveMessage(goal=(0.2, -0.2)), 0)       # the drive axle starts at y = -0.2
    _drive(session, 1)
    assert session.control["status"] == "arrived"


def test_new_destination_is_followed_and_kept_inside_the_world():
    session = live.LiveDrive(_world())
    session.receive(live.LiveMessage(goal=(0.0, 2.0)), 0)
    end = _drive(session, 8, forward=1)[-1]
    assert session.control["status"] == "arrived" and abs(end["axle_y"] - 2.0) < 0.4
    session.receive(live.LiveMessage(goal=(0.0, 99.0)), 8)
    assert session.pilot.goal == (0.0, 9.0)
    assert _drive(session, 3, forward=1, begin=8)[-1]["axle_y"] > 2.8


def test_touches_are_counted_once_each_when_driving_alone():
    session = live.LiveDrive(_world([{"name": "wall", "center": (0, 2.0), "size": (6, 0.2, 1.5)}]), assist=False)
    _drive(session, 5, forward=1)
    assert [t["object"] for t in session.touches] == ["wall"]
    _drive(session, 2, forward=-1, begin=5)
    _drive(session, 4, forward=1, begin=7)
    assert len(session.touches) == 2


@pytest.mark.parametrize("bad", [{"joystick": {"forward": 2, "turn": 0}}, {"joystick": {"forward": "NaN", "turn": 0}},
                                 {"settings": {"speed_cap_mps": 5}}, {"settings": {"clearance_margin_m": 0}},
                                 {"goal": [1]}, {"velocity": 1}])
def test_out_of_range_messages_are_refused(bad):
    with pytest.raises(ValidationError):
        live.LiveMessage.model_validate(bad)


@pytest.mark.parametrize("text,understood", [("slow down", True), ("give me more room", True), ("normal speed", True),
                                             ("faster please", True), ("banana", False), ("", False)])
def test_voice_says_when_it_did_not_understand(text, understood):
    assert nebius_client._fallback_compile_voice(text)["understood"] is understood


# --- Browser connection --------------------------------------------------------------------------------
def test_connection_drives_in_real_time():
    with TestClient(app).websocket_connect("/api/live") as ws:
        ws.send_json({"world_id": "lift"})
        first = ws.receive_json()
        assert first["spec"]["width"] and first["frame"]["t"] == 0
        began, last = time.monotonic(), first
        while time.monotonic() - began < 2.5:
            ws.send_json({"joystick": {"forward": 1, "turn": 0}})
            last = ws.receive_json()
        assert last["distance_m"] > 0.3
        assert last["frame"]["t"] < time.monotonic() - began + 0.2       # never runs ahead of the clock


@pytest.mark.parametrize("message", ["not json", '{"world_id": "lift", "extra": 1}', '{"world_id": "nowhere"}'])
def test_connection_refuses_bad_starts(message):
    with TestClient(app).websocket_connect("/api/live") as ws:
        ws.send_text(message)
        assert ws.receive_json()["error"]


def test_other_websites_cannot_connect():
    with pytest.raises(WebSocketDisconnect):
        with TestClient(app).websocket_connect("/api/live", headers={"origin": "https://example.com"}):
            pass


def test_sessions_are_limited_and_freed():
    client = TestClient(app)
    with client.websocket_connect("/api/live") as a, client.websocket_connect("/api/live") as b:
        for ws in (a, b):
            ws.send_json({"world_id": "lift"})
            assert "spec" in ws.receive_json()
        with client.websocket_connect("/api/live") as c:
            assert "Too many" in c.receive_json()["error"]
    time.sleep(0.5)
    with client.websocket_connect("/api/live") as ws:
        ws.send_json({"world_id": "lift"})
        assert "spec" in ws.receive_json()


@pytest.mark.parametrize("x", [-0.05, 0.15])
def test_chair_does_not_stall_in_front_of_a_tight_door_it_fits_through(x):
    walls = [{"name": "w", "start": (-3, 3), "end": (3, 3), "doors": [{"name": "d", "at": 2.6, "width": 0.8}]}]
    session = live.LiveDrive(_world(walls=walls).model_copy(update={"start": wd.Start(x=x, y=0)}), seed=int(100 + 100 * x))
    assert _drive(session, 22, forward=1)[-1]["y"] > 3.8 and not session.touches
