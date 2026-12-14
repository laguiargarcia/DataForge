import pytest
from dataforge.compat import resolve_workspace


def test_resolve_with_env(tmp_path, monkeypatch):
    """DATAFORGE_HOME set → workspace name resolves to DATAFORGE_HOME/workspaces/<name>."""
    monkeypatch.setenv("DATAFORGE_HOME", str(tmp_path))
    ws_dir = tmp_path / "workspaces" / "foo"
    ws_dir.mkdir(parents=True)
    (ws_dir / "workspace.yaml").write_text("name: foo\n")
    result = resolve_workspace("foo")
    assert result == ws_dir


def test_resolve_none_cwd_fallback(tmp_path, monkeypatch):
    """No name, workspace.yaml in CWD → returns CWD."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "workspace.yaml").touch()
    result = resolve_workspace(None)
    assert result == tmp_path


def test_resolve_none_no_yaml_raises(tmp_path, monkeypatch):
    """No name, no workspace.yaml in CWD → raises ValueError."""
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        resolve_workspace(None)
