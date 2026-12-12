"""DataForge: a local DAG orchestrator. Importing it loads nothing heavy (df-8x0m.23.18).

Its one import works around PySide6 6.12 on Python 3.15: once Qt swaps in its own
builtins.__import__, a later `from concurrent.futures import ThreadPoolExecutor` binds the stdlib's
lazy proxy instead of the class, and every job the API runs inside the admin window or the
background process fails with "'lazy_import' object is not callable" (asyncio's executor too).
Resolving the name here, before any Qt import of any process, costs ~2 ms.
"""
from concurrent.futures import ThreadPoolExecutor  # noqa: F401 -- resolves the lazy name before Qt loads
