"""Fetch helpers tests: text extraction, reddit parsing, session checks (all network mocked)."""
import pytest

from doorman import fetch as ft


class FakeResp:
    def __init__(self, status=200, payload=None, text="", headers=None):
        self.status_code = status
        self._payload = payload
        self.text = text
        self.headers = headers or {}
        self.url = "https://old.reddit.com/r/selfhosted/top.json"

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


LISTING = {"data": {"children": [
    {"data": {"id": "abc", "title": "Hello", "permalink": "/r/selfhosted/comments/abc/t/",
              "url": "https://example.com/a", "author": "bob", "created_utc": 1798000000,
              "score": 42, "num_comments": 7, "selftext": "body", "stickied": False,
              "is_self": False, "subreddit": "selfhosted", "link_flair_text": None}},
    {"data": {"id": "def", "title": ""}},
]}}


def test_extract_text_strips_markup():
    html = ("<html><head><title>T</title><style>p{}</style></head><body>"
            "<script>alert(1)</script><p>Hello &amp; <b>world</b></p></body></html>")
    out = ft.extract_text(html)
    assert "alert" not in out
    assert "Hello & world" in out
    assert "<" not in out


def test_extract_text_truncates():
    assert len(ft.extract_text("x" * 500, limit=10)) == 10


def test_normalize_reddit_post():
    p = {"id": "abc", "title": " Hi ", "permalink": "/r/x/comments/abc/t/", "url": "",
         "author": "bob", "created_utc": 1, "score": 3, "num_comments": 4,
         "selftext": "s" * 900, "stickied": 1, "is_self": True, "subreddit": "x",
         "link_flair_text": "flair"}
    out = ft.normalize_reddit_post(p)
    assert out["title"] == "Hi"
    assert out["permalink"] == "https://www.reddit.com/r/x/comments/abc/t/"
    assert out["url"] == out["permalink"]
    assert len(out["selftext"]) == 600
    assert out["stickied"] is True
    assert out["flair"] == "flair"


def test_fetch_reddit_validates_input():
    with pytest.raises(ValueError):
        ft.fetch_reddit("bad sub")
    with pytest.raises(ValueError):
        ft.fetch_reddit("selfhosted", t="century")


def test_fetch_reddit_happy_path(monkeypatch):
    calls = []

    def fake_get(url, session=None, headers=None, timeout=None):
        calls.append(url)
        return FakeResp(payload=LISTING)

    monkeypatch.setattr(ft, "http_get", fake_get)
    posts = ft.fetch_reddit("selfhosted", t="day", limit=5, session={"cookies": []})
    assert [p["id"] for p in posts] == ["abc"]
    assert calls[0].startswith("https://old.reddit.com/r/selfhosted/top.json")
    assert "limit=5" in calls[0] and "t=day" in calls[0]


def test_fetch_reddit_falls_back_to_www(monkeypatch):
    calls = []

    def fake_get(url, session=None, headers=None, timeout=None):
        calls.append(url)
        if "old.reddit.com" in url:
            raise OSError("connection reset")
        return FakeResp(payload=LISTING)

    monkeypatch.setattr(ft, "http_get", fake_get)
    posts = ft.fetch_reddit("selfhosted", session={"cookies": []})
    assert len(posts) == 1
    assert any("www.reddit.com" in c for c in calls)


def test_fetch_reddit_raises_upstream_error_when_all_hosts_fail(monkeypatch):
    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(status=403, text="blocked"))
    with pytest.raises(ft.UpstreamError) as ei:
        ft.fetch_reddit("selfhosted", session={"cookies": []})
    assert "HTTP 403" in ei.value.detail


def test_check_session_reddit_ok(monkeypatch):
    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(payload=LISTING))
    chk = ft.check_session("reddit", {"cookies": []})
    assert chk["ok"] is True and chk["detail"] == "reddit listing OK"


def test_check_session_reddit_failure_variants(monkeypatch):
    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(status=403))
    chk = ft.check_session("reddit", {"cookies": []})
    assert chk["ok"] is False and "403" in chk["detail"]

    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(text="<html>challenge</html>"))
    chk = ft.check_session("reddit", {"cookies": []})
    assert chk["ok"] is False and "non-JSON" in chk["detail"]

    def boom(*a, **k):
        raise OSError("dns")

    monkeypatch.setattr(ft, "http_get", boom)
    chk = ft.check_session("reddit", {"cookies": []})
    assert chk["ok"] is False and "OSError" in chk["detail"]


def test_check_session_no_session():
    chk = ft.check_session("reddit", None)
    assert chk["ok"] is False and chk["detail"] == "no session saved"


def test_check_session_generic_home(monkeypatch):
    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(text="<html>welcome</html>"))
    chk = ft.check_session("example", {"cookies": [], "home": "https://example.com/"})
    assert chk["ok"] is True and "HTTP 200" in chk["detail"]

    monkeypatch.setattr(ft, "http_get", lambda *a, **k: FakeResp(text="Access Denied"))
    chk = ft.check_session("example", {"cookies": [], "home": "https://example.com/"})
    assert chk["ok"] is False and "blocked" in chk["detail"]


def test_check_session_generic_without_home():
    chk = ft.check_session("example", {"cookies": []})
    assert chk["ok"] is True and "no home" in chk["detail"]
