"""The launcher: it sets things up once, notices changes, and explains problems instead of showing a traceback."""
import http.server
import threading

import pytest

import launch


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An empty copy of the project layout, in which every command is recorded instead of run."""
    (tmp_path / "web" / "src").mkdir(parents=True)
    (tmp_path / "web" / "src" / "a.ts").write_bytes(b"one\ntwo\n")
    (tmp_path / "requirements.txt").write_text("a")
    (tmp_path / "requirements-sim.txt").write_text("b")
    monkeypatch.setattr(launch, "ROOT", tmp_path)
    monkeypatch.setattr(launch, "VENV", tmp_path / ".venv")
    monkeypatch.setattr(launch, "WEB", tmp_path / "web")
    commands = []

    def run(command, **_):
        text = " ".join(str(c) for c in command)
        commands.append(text)
        if "venv" in text and "--clear" in text:
            launch.venv_python().parent.mkdir(parents=True, exist_ok=True)
            launch.venv_python().write_text("")
        if text.endswith(" ci --no-audit --no-fund"):
            (tmp_path / "web" / "node_modules").mkdir()
        if text.endswith("run build"):
            (tmp_path / "web" / "dist").mkdir(exist_ok=True)
            (tmp_path / "web" / "dist" / "index.html").write_text("")
        return run.works(text)
    run.works = lambda text: True
    monkeypatch.setattr(launch, "run", run)
    monkeypatch.setattr(launch.shutil, "which", lambda name: name)
    return tmp_path, commands, run


def test_second_start_does_nothing_until_something_changes(folder):
    path, commands, _ = folder
    launch.set_up_python(), launch.set_up_web()
    assert len(commands) == 4                        # create .venv, pip, npm ci, build
    launch.set_up_python(), launch.set_up_web()
    assert len(commands) == 4
    (path / "web" / "src" / "a.ts").write_text("three")
    launch.set_up_web()
    assert len(commands) == 5 and commands[-1].endswith("run build")
    (path / "requirements-sim.txt").write_text("c")
    launch.set_up_python()
    assert len(commands) == 7


def test_line_endings_do_not_count_as_a_change(folder):
    path, _, _ = folder
    before = launch.web_fingerprint()
    (path / "web" / "src" / "a.ts").write_bytes(b"one\r\ntwo\r\n")
    assert launch.web_fingerprint() == before


def test_without_the_physics_the_rest_is_installed_and_physics_is_tried_again(folder, capsys):
    _, commands, run = folder
    run.works = lambda text: not text.endswith("requirements-sim.txt")
    launch.set_up_python()
    assert commands[-1].endswith("requirements.txt") and "3D simulator will not work" in capsys.readouterr().out
    count = len(commands)
    launch.set_up_python()
    assert len(commands) > count


def test_without_node_an_existing_build_is_used(folder, monkeypatch):
    path, commands, _ = folder
    monkeypatch.setattr(launch.shutil, "which", lambda name: None)
    with pytest.raises(launch.SetupError, match="Node.js"):
        launch.set_up_web()
    (path / "web" / "dist").mkdir()
    (path / "web" / "dist" / "index.html").write_text("")
    launch.set_up_web()
    assert commands == []


def test_a_port_used_by_another_program_is_explained():
    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *_):
            pass
    with http.server.HTTPServer(("127.0.0.1", 0), Other) as other:
        threading.Thread(target=other.serve_forever, daemon=True).start()
        assert not launch.is_running(other.server_port)
        with pytest.raises(launch.SetupError, match="Another program"):
            launch.start(other.server_port, browser=False)
        other.shutdown()


def test_old_python_gets_a_plain_message(monkeypatch, capsys):
    monkeypatch.setattr(launch, "MIN_PYTHON", (99, 0))
    assert launch.main(["--setup-only"]) == 1
    assert "needs Python 99.0" in capsys.readouterr().err
