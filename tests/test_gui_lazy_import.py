"""A process that loads Qt still runs jobs (df-8x0m.23.18).

PySide6 6.12 on Python 3.15: once Qt swaps in its own builtins.__import__, a later
`from concurrent.futures import ThreadPoolExecutor` binds the stdlib's lazy proxy, and the engine
and asyncio's default executor fail with "'lazy_import' object is not callable". The admin window
and the background process import dataforge first, then Qt, then the API and the engine: this test
runs that order in a fresh process, since the pytest process has long resolved the name.
"""
import os
import subprocess
import sys

_QT_THEN_ENGINE = """
import asyncio
import dataforge
from PySide6.QtWidgets import QApplication
app = QApplication([])
import dataforge.engine
dataforge.engine.ThreadPoolExecutor(max_workers=1).shutdown()
asyncio.run(asyncio.to_thread(int))
print("ok")
"""


def test_engine_and_asyncio_get_the_real_thread_pool_after_qt_loads():
    done = subprocess.run(
        [sys.executable, "-c", _QT_THEN_ENGINE], capture_output=True, text=True, timeout=60, check=False,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert done.stdout.strip() == "ok", done.stderr[-2000:]
