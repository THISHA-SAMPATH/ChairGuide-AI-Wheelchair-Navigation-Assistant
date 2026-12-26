"""The numbers and versions in the documents must be the ones in the saved results and settings."""
import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def saved(name):
    return json.loads((ROOT / "data" / name / "results.json").read_text(encoding="utf-8"))


def pct(share, runs):
    return f"{int(100 * share['count'] / runs + 0.5)}%"


def row(label, number=0):
    """Cells of a table row in the README, found by its first cell."""
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in README.splitlines() if line.startswith(f"| {label} |")]
    return rows[number][1:]


@pytest.mark.parametrize("label,mode", [("Driver alone", "driver"), ("Earlier hand-tuned controller", "hand_tuned"),
                                        ("Copilot, front sensors only", "assisted_front_only"), ("Copilot with side scanners", "assisted")])
def test_driving_results(label, mode):
    group = saved("assist_benchmark")["modes"][mode]["overall_without_glass"]
    assert row(label) == [pct(group[k], group["runs"]) for k in ("arrived", "stopped", "hit", "walked_into")]


def test_headline_results():
    groups = [saved("assist_benchmark")["modes"][m]["overall_without_glass"] for m in ("driver", "hand_tuned", "assisted")]
    assert f"In {groups[0]['runs']} simulated drives" in README
    assert row("Reached the destination") == [pct(g["arrived"], g["runs"]) for g in groups]
    assert row("Hit something while moving") == [pct(g["hit"], g["runs"]) for g in groups]


@pytest.mark.parametrize("label,kind", [("Doorways", "doorway"), ("Built-in worlds", "built_in"), ("People who stop for the chair", "people"),
                                        ("People who never stop", "unaware_people"), ("Glass panel in the way", "glass")])
def test_hits_by_scenario(label, kind):
    groups = [saved("assist_benchmark")["modes"][m][kind] for m in ("driver", "hand_tuned", "assisted_front_only", "assisted")]
    assert row(label) == [str(groups[0]["runs"]), *(pct(g["hit"], g["runs"]) for g in groups)]


@pytest.mark.parametrize("label,name", [("No fault (180)", "no fault"), ("With a fault (180)", "with a fault")])
def test_stress_results(label, name):
    group = saved("stress_test")["groups"][name]
    assert group["runs"] == 180
    assert row(label) == [pct(group[k], group["runs"]) for k in ("arrived", "stopped", "hit", "walked_into")]


def test_stress_results_with_and_without_the_side_scanners():
    files = [json.loads((ROOT / "data/stress_test" / f).read_text(encoding="utf-8")) for f in ("front_only.json", "results.json")]
    assert files[0]["seed"] == files[1]["seed"] and [r["index"] for r in files[0]["runs"]] == [r["index"] for r in files[1]["runs"]]
    count = lambda f, *keys: str(sum(r["result"] in keys for r in f["runs"]))
    assert row("Hit something while moving", 1) == [count(f, "hit") for f in files]
    assert row("Any contact, including people who walked into the still chair") == [count(f, "hit", "walked_into") for f in files]


@pytest.mark.parametrize("label,way", [("Earlier hand-tuned controller", "hand_tuned"), ("Copilot, never guesses", "never"),
                                       ("Copilot, goes where the joystick points", "rule"), ("Copilot, trained model", "learned"),
                                       ("Copilot, destination known", "known")])
def test_intent_results(label, way):
    g = saved("intent_model")["drives"][way]["unseen"]
    cells = [pct(g["arrived"], g["runs"]), pct(g["stopped"], g["runs"]), f"{g['hit']['count']} of {g['runs']}", f"{g['against_driver_pct']:.0f}%"]
    assert row(label, -1) == cells
    assert f"| {label} | {' | '.join(cells)} |" in (ROOT / "docs/INTENT_MODEL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("label,name", [("LiDAR", "lidar"), ("Depth camera", "camera")])
def test_sensor_results(label, name):
    result = saved("sensor_benchmark")["sensors"][name]["overall"]
    cm = [f"{int(result[k] * 10 + 0.5) / 10:.1f} cm" for k in ("width_error_median_cm", "width_error_p95_cm", "width_error_max_cm")]
    assert row(label) == [f"{int(100 * result['door_found_rate'] + 0.5)}%", *cm]


def test_first_prototype_results():
    overall = json.loads((ROOT / "data/monte_carlo/summary.json").read_text(encoding="utf-8"))["overall"]["waylo"]
    low, high = (f"{100 * v:.1f}%" for v in overall["pass_ci_95"])
    assert f"{100 * overall['pass_rate']:.1f}% [{low}, {high}]" in README
    depth = json.loads((ROOT / "data/depth_benchmark/benchmark_results.json").read_text(encoding="utf-8"))
    assert f"mean {depth['overall_mean_abs_width_error_m']:.2f} m, worst {depth['overall_max_abs_width_error_m']:.2f} m" in README


def test_home_check_results():
    home = saved("home_check")
    assert row("Chair positions replayed / touching something") == [f"{home['poses']:,} / {home['poses_touching']}"]
    assert row("Blocked places opened by the suggested changes") == [f"{home['opened_by_changes']} of {home['blocked']}"]


def test_one_version_everywhere():
    from backend.main import app
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    web = json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))["version"]
    lock = json.loads((ROOT / "web/package-lock.json").read_text(encoding="utf-8"))["version"]
    assert version == app.version == web == lock


@pytest.mark.parametrize("name", ["README.md", "docs/USER_GUIDE.md", "docs/AUDIT.md", "docs/DEMO_VIDEO_SCRIPT.md", "VERCEL_DEPLOY.md",
                                  "IMPLEMENTATION_PLAN.md"])
def test_links_and_commands_point_to_real_files(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    links = [target.split("#")[0] for target in re.findall(r"\]\((?!https?:|mailto:)([^)\s]+)\)", text)]
    missing = [t for t in links if t and not ((ROOT / name).parent / t).exists()]
    missing += [s for s in re.findall(r"python (scripts/\w+\.py)", text) if not (ROOT / s).exists()]
    assert not missing
