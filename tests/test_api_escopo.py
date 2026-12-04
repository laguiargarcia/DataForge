"""The DataForge API serves only administration (docs/architecture-v2/engine-scope.md, "Check";
df-8x0m.23.63): every route is under one of the admin paths, so a product route cannot come back
unnoticed."""
from fastapi.routing import APIRoute, iter_route_contexts

from dataforge.api import app

# The admin paths; a route is the path itself or under it.
ADMIN = ("/health", "/api/workspaces", "/api/executions", "/api/instance", "/api/triggers/notify")
# FastAPI's own pages (/docs also serves /docs/oauth2-redirect).
FASTAPI = ("/openapi.json", "/docs", "/redoc")


def _under(path, prefixes):
    return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)


def _routes():
    """Every route of the app, each included router flattened into its routes with the full path."""
    return list(iter_route_contexts(app.routes))


def _paths():
    return sorted({route.path for route in _routes()})


def test_every_route_is_administration():
    assert [path for path in _paths() if not _under(path, ADMIN + FASTAPI)] == []


def test_no_route_serves_a_table():
    assert [path for path in _paths() if "/tables" in path] == []


def test_each_admin_path_has_a_route():
    """The list is not stale: each admin path still has an API route of its own."""
    paths = [route.path for route in _routes() if isinstance(route.original_route, APIRoute)]
    assert [prefix for prefix in ADMIN if not any(_under(path, (prefix,)) for path in paths)] == []
