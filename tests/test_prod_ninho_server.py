"""scripts/prod/start-ninho.ps1 and register-ninho-task.ps1 (df-8x0m.23.66): the ninho server stays on.

Runs the real scripts in Windows PowerShell. The server is a fake: a `uvicorn` module in a throwaway
venv that writes down what it was started with and exits with the code a test names. The register
script runs with -WhatIf only, so no test registers a task. The smoke test of ninho-task.ps1
(df-8x0m.23.67) asks a fake HTTP server on a free port.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from scripts import finance_workspace

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the prod scripts run in Windows PowerShell")

PROD = Path(__file__).resolve().parents[1] / "scripts" / "prod"

# One JSON line per run: the NINHO_ values it saw and its arguments.
FAKE_UVICORN = """
import json, os, sys
with open(os.environ["FAKE_SERVER_RUNS"], "a", encoding="utf-8") as runs:
    seen = {k: v for k, v in os.environ.items() if k.startswith("NINHO_")}
    runs.write(json.dumps({"env": seen, "argv": sys.argv[1:]}) + "\\n")
    runs.write(json.dumps({"pid": os.getpid()}) + "\\n")
print("the server said: não definida")
print("the server said this on stderr", file=sys.stderr)
if os.environ["FAKE_SERVER_EXIT"] == "stay":
    import time
    time.sleep(120)
sys.exit(int(os.environ["FAKE_SERVER_EXIT"]))
"""

GOOD_CONFIG = """
# the owner's file

NINHO_WORKSPACE=C:\\casa de teste\\workspaces\\GetFinance
NINHO_BANCO = "C:\\casa de teste\\ninho-dados\\ninho.db"
NINHO_DATAFORGE=C:\\casa de teste\\dataforge.exe
"""


def _powershell(script: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    # errors="replace": PowerShell's own messages come in the machine's language and code page.
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *args],
        env=env, capture_output=True, text=True, errors="replace", check=False)


@pytest.fixture
def casa(tmp_path):
    venv = tmp_path / ".venv-prod"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    (venv / "Lib" / "site-packages" / "uvicorn.py").write_text(FAKE_UVICORN, encoding="utf-8")
    return {"venv": venv, "config": tmp_path / "ninho-servidor.env",
            "log": tmp_path / "logs" / "ninho-servidor.log", "runs": tmp_path / "runs.jsonl"}


def _env(casa, server_exit: int | str) -> dict:
    return {**os.environ, "FAKE_SERVER_RUNS": str(casa["runs"]), "FAKE_SERVER_EXIT": str(server_exit),
            "NINHO_SOBRA": "set by whoever started the script"}


def _start_args(casa, max_starts: int) -> list[str]:
    return ["-VenvPath", str(casa["venv"]), "-Config", str(casa["config"]), "-LogFile", str(casa["log"]),
            "-RestartSeconds", "0", "-MaxStarts", str(max_starts)]


def _start(casa, server_exit: int, max_starts: int = 1) -> subprocess.CompletedProcess:
    return _powershell(PROD / "start-ninho.ps1", *_start_args(casa, max_starts), env=_env(casa, server_exit))


def _lines(casa) -> list[dict]:
    if not casa["runs"].exists():
        return []
    return [json.loads(line) for line in casa["runs"].read_text(encoding="utf-8").splitlines()]


def _runs(casa) -> list[dict]:
    return [line for line in _lines(casa) if "env" in line]


def _alive(pid: int) -> bool:
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                            capture_output=True, text=True, errors="replace", check=True)
    return f'"{pid}"' in listed.stdout


def _wait(what, seconds: float = 30):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        found = what()
        if found:
            return found
        time.sleep(0.2)
    raise AssertionError("waited too long")


def _rewrite(casa, text: str) -> None:
    """Rewrites the config while the script may be reading it. After a REFUSED read the script reads
    the file again at once (-RestartSeconds 0), and ReadAllLines opens it sharing only reading, so
    Windows refuses a writer for the instant the script holds it (df-tj26c). A refused open wrote
    nothing; the next try finds the file free."""
    def written() -> bool:
        try:
            casa["config"].write_text(text, encoding="utf-8")
        except PermissionError:
            return False
        return True
    _wait(written)


def test_the_server_runs_with_the_values_of_the_file_and_its_output_goes_to_the_log(casa):
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    r = _start(casa, server_exit=0)
    assert r.returncode == 0, r.stdout + r.stderr
    [run] = _runs(casa)
    assert run["env"] == {"NINHO_WORKSPACE": r"C:\casa de teste\workspaces\GetFinance",
                          "NINHO_BANCO": r"C:\casa de teste\ninho-dados\ninho.db",
                          "NINHO_DATAFORGE": r"C:\casa de teste\dataforge.exe"}
    assert run["argv"] == ["ninho.servidor.app:app", "--host", "127.0.0.1", "--port", "8100"]
    log = casa["log"].read_text(encoding="utf-8")
    assert "the server said: não definida" in log
    assert "the server said this on stderr" in log


def test_a_server_that_ends_is_started_again_and_the_last_exit_code_is_the_scripts(casa):
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    r = _start(casa, server_exit=7, max_starts=3)
    assert r.returncode == 7, r.stdout + r.stderr
    assert len(_runs(casa)) == 3
    assert casa["log"].read_text(encoding="utf-8").count("the server ended (exit 7); starting it again") == 2


def test_ending_the_script_ends_the_server(casa):
    """Stop-ScheduledTask ends only the script's process; a server left behind would hold the port
    and the venv."""
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    script = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PROD / "start-ninho.ps1"),
         *_start_args(casa, 1)], env=_env(casa, "stay"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        [server] = _wait(lambda: [line["pid"] for line in _lines(casa) if "pid" in line])
        assert _alive(server)
        script.kill()
        _wait(lambda: not _alive(server))
    finally:
        script.kill()
        script.wait()
    assert "WARNING" not in casa["log"].read_text(encoding="utf-8")


@pytest.mark.parametrize("vez", range(15))
def test_a_file_that_goes_wrong_later_is_read_again_instead_of_ending_the_script(casa, vez):
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    script = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PROD / "start-ninho.ps1"),
         *_start_args(casa, 2)], env=_env(casa, "stay"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        [first] = _wait(lambda: [line["pid"] for line in _lines(casa) if "pid" in line])
        casa["config"].write_text("NINHO_WORKSPACE=C:\\x\n", encoding="utf-8")
        subprocess.run(["taskkill", "/F", "/PID", str(first)], capture_output=True, check=True)
        _wait(lambda: "REFUSED" in casa["log"].read_text(encoding="utf-8"))
        assert script.poll() is None
        _rewrite(casa, GOOD_CONFIG)
        _wait(lambda: len(_runs(casa)) == 2)
    finally:
        script.kill()
        script.wait()


@pytest.mark.parametrize(("config", "said"), [
    (None, "does not exist"),
    ("NINHO_WORKSPACE=C:\\x\n", "does not set NINHO_BANCO"),
    ("NINHO_WORKSPACE=C:\\x\nNINHO_BANCO=\n", "does not set NINHO_BANCO"),
    (GOOD_CONFIG + "PATH=C:\\x\n", "PATH, which is not a NINHO_ name"),
    (GOOD_CONFIG + "a line with no value\n", "not NAME=value"),
])
def test_a_missing_or_wrong_file_starts_no_server(casa, config, said):
    if config is not None:
        casa["config"].write_text(config, encoding="utf-8")
    r = _start(casa, server_exit=0)
    assert r.returncode == 2, r.stdout + r.stderr
    assert _runs(casa) == []
    assert said in r.stdout
    assert said in casa["log"].read_text(encoding="utf-8")


def test_a_venv_with_no_python_is_a_failed_run_not_a_crash_of_the_script(casa):
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    shutil.rmtree(casa["venv"])
    r = _start(casa, server_exit=0, max_starts=2)
    assert r.returncode == 1, r.stdout + r.stderr
    assert casa["log"].read_text(encoding="utf-8").count("python.exe does not exist") == 2


@pytest.fixture
def instalado(tmp_path):
    """The two scripts where update-prod.ps1 puts them: <home>/ninho-servidor."""
    pasta = tmp_path / "home" / "ninho-servidor"
    pasta.mkdir(parents=True)
    for nome in ("start-ninho.ps1", "register-ninho-task.ps1"):
        shutil.copy(PROD / nome, pasta / nome)
    return pasta


def _definition(r: subprocess.CompletedProcess) -> dict:
    [line] = [text for text in r.stdout.splitlines() if text.startswith("{")]
    return json.loads(line)


def test_the_task_starts_with_the_machine_with_nobody_logged_on_and_never_times_out(instalado):
    r = _powershell(instalado / "register-ninho-task.ps1", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    task = _definition(r)
    home = instalado.parent
    assert task["task"] == "\\ninho\\servidor"
    assert task["trigger"] == "MSFT_TaskBootTrigger"
    assert task["logonType"] == "S4U"
    assert task["runLevel"] == "Limited"
    assert task["executionTimeLimit"] == "PT0S"
    assert task["multipleInstances"] == "IgnoreNew"
    assert task["priority"] == 5
    assert task["startWhenAvailable"] is True
    assert task["stopIfGoingOnBatteries"] is False
    assert task["disallowStartIfOnBatteries"] is False
    assert task["execute"] == "powershell.exe"
    assert task["arguments"] == (
        f'-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{instalado / "start-ninho.ps1"}" '
        f'-VenvPath "{home / ".venv-prod"}" -Config "{home / "ninho-servidor.env"}" '
        f'-LogFile "{home / "logs" / "ninho-servidor.log"}"')


def test_a_venv_path_that_ends_in_a_backslash_does_not_break_the_arguments(instalado):
    r = _powershell(instalado / "register-ninho-task.ps1", "-VenvPath", "C:\\casa\\.venv-prod\\", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    assert '-VenvPath "C:\\casa\\.venv-prod" -Config' in _definition(r)["arguments"]


def test_the_configuration_the_register_script_writes_starts_the_server(instalado, casa):
    """The first registration on prod wrote each NAME= and its value on separate lines, and the
    start script refused the file."""
    r = _powershell(instalado / "register-ninho-task.ps1", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    home = instalado.parent
    casa["config"].write_text("\n".join(_definition(r)["newConfig"]) + "\n", encoding="utf-8")
    started = _start(casa, server_exit=0)
    assert started.returncode == 0, started.stdout + started.stderr
    [run] = _runs(casa)
    assert run["env"] == {"NINHO_WORKSPACE": str(finance_workspace.in_home(home)),
                          "NINHO_BANCO": str(home / "ninho-dados" / "ninho.db")}


def test_whatif_writes_no_configuration_file(instalado):
    r = _powershell(instalado / "register-ninho-task.ps1", "-WhatIf")
    assert r.returncode == 0, r.stdout + r.stderr
    assert [p.name for p in instalado.parent.iterdir()] == ["ninho-servidor"]


def test_the_register_script_refuses_without_the_start_script_beside_it(instalado):
    (instalado / "start-ninho.ps1").unlink()
    r = _powershell(instalado / "register-ninho-task.ps1", "-WhatIf")
    assert r.returncode != 0
    assert "start-ninho.ps1 is missing" in r.stdout + r.stderr


class _FakeServer(BaseHTTPRequestHandler):
    """/ answers 200, every other route 401, except those in the class's `answers`."""
    answers: ClassVar[dict[str, int]] = {}

    def do_GET(self):
        code = self.answers.get(self.path, 200 if self.path == "/" else 401)
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args):
        """Quiet: the test reads ninho-task's output, not the server's."""


@pytest.fixture
def servidor():
    """A fake ninho server on a free port; yields a function that sets what a route answers."""
    handler = type("Handler", (_FakeServer,), {"answers": {}})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {"url": f"http://127.0.0.1:{server.server_address[1]}", "answers": handler.answers}
    server.shutdown()
    server.server_close()


def _smoke(servidor, *extra: str) -> subprocess.CompletedProcess:
    return _powershell(PROD / "ninho-task.ps1", "-Smoke", "-BaseUrl", servidor["url"], *extra)


def test_the_smoke_test_passes_when_the_root_is_open_and_the_rest_asks_for_a_login(servidor):
    """df-8x0m.23.67: what deploy.sh checks after it starts the server."""
    r = _smoke(servidor)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.splitlines()
    assert "/ 200" in lines
    for route in ("/api/eu", "/api/pessoas", "/api/financas/meses", "/api/lista/itens", "/api/desejos"):
        assert f"{route} 401" in lines
    assert "SMOKE OK" in r.stdout


@pytest.mark.parametrize(("route", "code"), [("/", 503), ("/api/eu", 200), ("/api/lista/itens", 500)])
def test_the_smoke_test_fails_on_any_other_answer(servidor, route, code):
    servidor["answers"][route] = code
    r = _smoke(servidor, "-TimeoutSeconds", "2")
    assert r.returncode == 1, r.stdout + r.stderr
    assert f"{route} {code}" in r.stdout.splitlines()
    assert "SMOKE FAILED" in r.stdout


def test_the_smoke_test_fails_when_nothing_answers(servidor):
    url = servidor["url"]
    r = _powershell(PROD / "ninho-task.ps1", "-Smoke", "-BaseUrl", url.rsplit(":", 1)[0] + ":1", "-TimeoutSeconds", "2")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "/ 0" in r.stdout.splitlines()


def test_temp_probe_df_tj26c_plain_write_collides(casa):
    casa["config"].write_text(GOOD_CONFIG, encoding="utf-8")
    script = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PROD / "start-ninho.ps1"),
         *_start_args(casa, 2)], env=_env(casa, "stay"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    refused = 0
    try:
        [first] = _wait(lambda: [line["pid"] for line in _lines(casa) if "pid" in line])
        casa["config"].write_text("NINHO_WORKSPACE=C:\\x\n", encoding="utf-8")
        subprocess.run(["taskkill", "/F", "/PID", str(first)], capture_output=True, check=True)
        _wait(lambda: "REFUSED" in casa["log"].read_text(encoding="utf-8"))
        for _ in range(300):
            try:
                casa["config"].write_text("NINHO_WORKSPACE=C:\\x\n", encoding="utf-8")
            except PermissionError:
                refused += 1
    finally:
        script.kill()
        script.wait()
    print(f"PROBE df-tj26c: {refused}/300 writes refused")
    assert refused > 0
