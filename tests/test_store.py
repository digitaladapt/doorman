"""Session store tests: validation, round-trip, metadata, cookie domain matching."""
import pytest

from doorman import store

COOKIES = [
    {"name": "reddit_session", "value": "s3cret", "domain": ".reddit.com", "httpOnly": True},
    {"name": "loid", "value": "abc", "domain": ".reddit.com"},
]


def test_site_name_is_validated():
    with pytest.raises(ValueError):
        store.session_path("../etc")
    with pytest.raises(ValueError):
        store.session_path("Bad Name")
    with pytest.raises(ValueError):
        store.session_path("")


def test_save_and_load_roundtrip():
    saved = store.save_session("reddit", COOKIES, note="n", home="https://www.reddit.com")
    assert saved["site"] == "reddit"
    assert len(saved["cookies"]) == 2
    loaded = store.load_session("reddit")
    assert loaded["note"] == "n"
    assert loaded["home"] == "https://www.reddit.com"
    assert loaded["cookies"][0]["name"] == "reddit_session"
    assert loaded["cookies"][0]["httpOnly"] is True
    assert loaded["cookies"][0]["value"] == "s3cret"


def test_save_normalises_defaults_and_drops_junk():
    cookies = [{"name": "a", "value": "1"}, {"name": "no-value"}, {"nope": 1}]
    saved = store.save_session("x", cookies)
    assert [c["name"] for c in saved["cookies"]] == ["a"]
    c = saved["cookies"][0]
    assert c["path"] == "/"
    assert c["secure"] is False
    assert c["domain"] == ""


def test_save_requires_at_least_one_cookie():
    with pytest.raises(ValueError):
        store.save_session("x", [])
    with pytest.raises(ValueError):
        store.save_session("x", [{"name": "a"}])


def test_save_keeps_note_and_home_when_omitted():
    store.save_session("reddit", COOKIES, note="first", home="https://www.reddit.com")
    again = store.save_session("reddit", COOKIES, note="", home="")
    assert again["note"] == "first"
    assert again["home"] == "https://www.reddit.com"


def test_list_sessions_reports_meta_only():
    store.save_session("reddit", COOKIES, note="n")
    metas = store.list_sessions()
    assert [m["site"] for m in metas] == ["reddit"]
    assert metas[0]["cookie_count"] == 2
    assert "cookies" not in metas[0]


def test_update_check_and_delete():
    store.save_session("reddit", COOKIES)
    chk = {"ok": False, "at": "2026-12-24T00:00:00Z", "detail": "HTTP 403"}
    store.update_check("reddit", chk)
    assert store.load_session("reddit")["last_check"] == chk
    assert store.update_check("ghost", chk) is None
    assert store.delete_session("reddit") is True
    assert store.delete_session("reddit") is False
    assert store.list_sessions() == []


def test_cookie_header_is_domain_matched():
    session = {"cookies": [
        {"name": "a", "value": "1", "domain": ".reddit.com"},
        {"name": "b", "value": "2", "domain": "old.reddit.com"},
        {"name": "c", "value": "3", "domain": "example.com"},
        {"name": "d", "value": "4", "domain": ""},
    ]}
    assert store.cookie_header(session, "old.reddit.com") == "a=1; b=2; d=4"
    assert store.cookie_header(session, "www.reddit.com") == "a=1; d=4"
    assert store.cookie_header(session, "notreddit.com") == "d=4"
    assert store.cookie_header(session, "") == "d=4"
