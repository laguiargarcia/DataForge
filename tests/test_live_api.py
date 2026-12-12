"""tests/live_api.py says where a server that never answered /health was stuck (df-8tp4)."""
import threading

import uvicorn

from tests.live_api import _not_up_report


def _stuck_in_startup(release: threading.Event) -> None:
    release.wait(10)


def test_the_report_of_a_server_that_never_answered_names_its_state_and_its_stack():
    release = threading.Event()
    thread = threading.Thread(target=_stuck_in_startup, args=(release,), daemon=True)
    thread.start()
    try:
        report = _not_up_report(uvicorn.Server(uvicorn.Config("dataforge.api:app")), thread,
                                ConnectionRefusedError("refused"))
    finally:
        release.set()
        thread.join()

    assert "uvicorn started: False" in report
    assert "ConnectionRefusedError('refused')" in report
    assert "_stuck_in_startup" in report
