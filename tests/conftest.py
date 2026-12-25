"""Shared pytest fixtures: every test gets an isolated data dir and a test token."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from doorman import config as cfg  # noqa: E402


@pytest.fixture(autouse=True)
def cfg_isolated(tmp_path, monkeypatch):
    """Point the config at a throwaway data dir and disable outbound alerts."""
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(cfg, "TOKEN", "test-token")
    monkeypatch.setattr(cfg, "NTFY_SERVER_URL", "")
    monkeypatch.setattr(cfg, "NTFY_PUBLISH_TOPIC", "")
    monkeypatch.setattr(cfg, "NTFY_TOKEN", "")
    monkeypatch.setattr(cfg, "CHECK_MINUTES", 0)
    return cfg


@pytest.fixture
def auth():
    return {"Authorization": "Bearer test-token"}


@pytest.fixture
def client(cfg_isolated):
    from doorman.server import create_app

    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture
def stub_check(monkeypatch):
    """Replace the network session check with a canned OK result; returns recorded sites."""
    from doorman import fetch as ft

    calls = []

    def fake_check(site, session):
        calls.append(site)
        return {"ok": True, "at": "2026-12-24T00:00:00Z", "detail": "stub ok"}

    monkeypatch.setattr(ft, "check_session", fake_check)
    return calls
