"""HTTP API tests: auth, session CRUD, reddit listing proxy, generic fetch, home page."""
from doorman import fetch as ft
from doorman import store


def _session(site="reddit"):
    store.save_session(site, [{"name": "a", "value": "1", "domain": ".reddit.com"}])


# --- auth & health -----------------------------------------------------------

def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] is True and j["service"] == "doorman" and j["sessions"] == 0


def test_api_requires_token(client):
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer nope"}).status_code == 401
    ok_hdr = {"Authorization": "Bearer test-token"}
    assert client.get("/api/status", headers=ok_hdr).status_code == 200
    assert client.get("/api/status", headers={"X-Doorman-Token": "test-token"}).status_code == 200


# --- home page ---------------------------------------------------------------

def test_home_page_shows_sessions_without_cookie_values(client):
    store.save_session("reddit", [{"name": "reddit_session", "value": "SUPER-SECRET-VALUE",
                                   "domain": ".reddit.com"}], note="test note")
    store.update_check("reddit", {"ok": True, "at": "2026-12-24T00:00:00Z",
                                  "detail": "reddit listing OK"})
    r = client.get("/")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "reddit" in html and "reddit listing OK" in html and "healthy" in html
    assert "SUPER-SECRET-VALUE" not in html
    assert "test note" in html


def test_home_page_empty_state(client):
    html = client.get("/").get_data(as_text=True)
    assert "No sessions saved yet" in html


def test_home_page_marks_failing_session(client):
    _session()
    store.update_check("reddit", {"ok": False, "at": "2026-12-24T00:00:00Z",
                                  "detail": "reddit HTTP 403"})
    html = client.get("/").get_data(as_text=True)
    assert "attention" in html and "reddit HTTP 403" in html


# --- sessions ----------------------------------------------------------------

def test_put_session_saves_and_checks(client, stub_check, auth):
    r = client.put("/api/sessions/reddit", headers=auth, json={
        "cookies": [{"name": "reddit_session", "value": "v", "domain": ".reddit.com"}],
        "note": "n"})
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] is True and j["cookies"] == 1 and j["check"]["ok"] is True
    assert stub_check == ["reddit"]
    assert store.load_session("reddit")["last_check"]["detail"] == "stub ok"


def test_put_session_rejects_bad_payload(client, auth):
    assert client.put("/api/sessions/reddit", json={}, headers=auth).status_code == 400
    assert client.put("/api/sessions/reddit", json={"cookies": []}, headers=auth).status_code == 400
    bad = client.put("/api/sessions/Bad%20Name", json={"cookies": [{"name": "a", "value": "1"}]},
                     headers=auth)
    assert bad.status_code == 400


def test_get_session_returns_names_not_values(client, auth):
    store.save_session("reddit", [{"name": "reddit_session", "value": "secret",
                                   "domain": ".reddit.com"}], note="n")
    r = client.get("/api/sessions/reddit", headers=auth)
    j = r.get_json()
    assert j["cookie_names"] == ["reddit_session"]
    assert "secret" not in r.get_data(as_text=True)
    assert client.get("/api/sessions/ghost", headers=auth).status_code == 404


def test_status_lists_sessions(client, auth):
    _session()
    j = client.get("/api/status", headers=auth).get_json()
    assert [s["site"] for s in j["sessions"]] == ["reddit"]


def test_delete_session(client, auth):
    _session()
    assert client.delete("/api/sessions/reddit", headers=auth).get_json()["ok"] is True
    assert store.load_session("reddit") is None
    assert client.delete("/api/sessions/reddit", headers=auth).get_json()["ok"] is False


def test_check_endpoint(client, stub_check, auth):
    assert client.post("/api/sessions/reddit/check", headers=auth).status_code == 404
    _session()
    r = client.post("/api/sessions/reddit/check", headers=auth)
    assert r.get_json()["ok"] is True
    assert stub_check == ["reddit"]


# --- reddit listing proxy ----------------------------------------------------

def test_reddit_top_no_session(client, auth):
    r = client.get("/api/reddit/r/selfhosted/top", headers=auth)
    assert r.status_code == 412 and r.get_json()["error"] == "no_session"


def test_reddit_top_ok(client, monkeypatch, auth):
    _session()
    seen = {}

    def fake_fetch(sub, t="day", limit=50, session=None):
        seen.update(sub=sub, t=t, limit=limit, have=session is not None)
        return [{"id": "abc", "title": "Hi"}]

    monkeypatch.setattr(ft, "fetch_reddit", fake_fetch)
    r = client.get("/api/reddit/r/selfhosted/top?t=week&limit=3", headers=auth)
    assert r.status_code == 200
    assert r.get_json()["count"] == 1
    assert seen == {"sub": "selfhosted", "t": "week", "limit": 3, "have": True}


def test_reddit_top_bad_input(client, monkeypatch, auth):
    _session()

    def boom(*a, **k):
        raise ValueError("bad subreddit name")

    monkeypatch.setattr(ft, "fetch_reddit", boom)
    assert client.get("/api/reddit/r/selfhosted/top?limit=abc", headers=auth).status_code == 400
    assert client.get("/api/reddit/r/bad%20sub/top", headers=auth).status_code == 400


def test_reddit_top_upstream_error_marks_session_failed(client, monkeypatch, auth):
    _session()

    def boom(*a, **k):
        raise ft.UpstreamError(403, "old.reddit.com: HTTP 403")

    monkeypatch.setattr(ft, "fetch_reddit", boom)
    r = client.get("/api/reddit/r/selfhosted/top", headers=auth)
    assert r.status_code == 502
    assert r.get_json()["error"] == "upstream_blocked"
    lc = store.load_session("reddit")["last_check"]
    assert lc["ok"] is False and "403" in lc["detail"]


# --- generic fetch -----------------------------------------------------------

class FakeHttpResp:
    def __init__(self, status=200, text="<html><body><p>Hello</p></body></html>", ct="text/html"):
        self.status_code = status
        self.text = text
        self.headers = {"content-type": ct}
        self.url = "https://example.com/page"


def test_fetch_validates_url(client, auth):
    assert client.post("/api/fetch", json={}, headers=auth).status_code == 400
    assert client.post("/api/fetch", json={"url": "ftp://x"}, headers=auth).status_code == 400


def test_fetch_requires_existing_session(client, auth):
    r = client.post("/api/fetch", json={"url": "https://example.com/", "session": "ghost"},
                    headers=auth)
    assert r.status_code == 412


def test_fetch_html_returns_text(client, monkeypatch, auth):
    _session("example")
    monkeypatch.setattr(ft, "http_get", lambda url, session=None: FakeHttpResp())
    r = client.post("/api/fetch", json={"url": "https://example.com/page", "session": "example"},
                    headers=auth)
    j = r.get_json()
    assert r.status_code == 200 and j["status"] == 200 and "Hello" in j["text"]


def test_fetch_json_pass_through(client, monkeypatch, auth):
    monkeypatch.setattr(ft, "http_get", lambda url, session=None: FakeHttpResp(
        text='{"a": 1}', ct="application/json"))
    r = client.post("/api/fetch", json={"url": "https://example.com/api"}, headers=auth)
    assert r.get_json()["text"] == '{"a": 1}'


def test_fetch_upstream_exception(client, monkeypatch, auth):
    def boom(url, session=None):
        raise OSError("nope")

    monkeypatch.setattr(ft, "http_get", boom)
    r = client.post("/api/fetch", json={"url": "https://example.com/"}, headers=auth)
    assert r.status_code == 502 and r.get_json()["error"] == "fetch_failed"
