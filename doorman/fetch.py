"""Fetch helpers: cookie-carrying HTTP via curl_cffi, Reddit listing parsing."""
import html
import re
from urllib.parse import urlparse

from curl_cffi import requests as creq

from . import config, store


class UpstreamError(Exception):
    def __init__(self, status: int, detail: str = ""):
        super().__init__(detail or f"upstream HTTP {status}")
        self.status = status
        self.detail = detail


def http_get(url: str, session: dict | None = None, headers: dict | None = None,
             timeout: int | None = None):
    """GET with the session's cookies for the URL's host (impersonating a real browser)."""
    h = {"Accept": "*/*"}
    if headers:
        h.update(headers)
    if session:
        host = urlparse(url).hostname or ""
        cookie = store.cookie_header(session, host)
        if cookie:
            h["Cookie"] = cookie
    return creq.get(url, headers=h, impersonate=config.IMPERSONATE,
                    timeout=timeout or config.REQUEST_TIMEOUT, allow_redirects=True)


def extract_text(body: str, limit: int = 20000) -> str:
    t = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", body)
    t = re.sub(r"(?s)<!--.*?-->", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t).strip()
    return t[:limit]


def normalize_reddit_post(p: dict) -> dict:
    permalink = p.get("permalink") or ""
    discussion = f"https://www.reddit.com{permalink}" if permalink else ""
    url = p.get("url") or discussion
    return {
        "id": p.get("id"),
        "title": (p.get("title") or "").strip(),
        "url": url,
        "permalink": discussion or None,
        "author": p.get("author"),
        "created_utc": p.get("created_utc"),
        "score": p.get("score"),
        "num_comments": p.get("num_comments"),
        "selftext": (p.get("selftext") or "")[:600],
        "stickied": bool(p.get("stickied")),
        "is_self": bool(p.get("is_self")),
        "subreddit": p.get("subreddit"),
        "flair": p.get("link_flair_text"),
    }


def fetch_reddit(sub: str, t: str = "day", limit: int = 50,
                 session: dict | None = None) -> list[dict]:
    """Listing via old.reddit JSON in the signed-in session. Raises UpstreamError."""
    if not re.match(r"^[A-Za-z0-9_]{1,50}$", sub or ""):
        raise ValueError("bad subreddit name")
    if t not in ("hour", "day", "week", "month", "year", "all"):
        raise ValueError("bad t")
    limit = max(1, min(int(limit), 100))
    errors = []
    for host in ("old.reddit.com", "www.reddit.com"):
        url = f"https://{host}/r/{sub}/top.json?t={t}&limit={limit}&raw_json=1"
        try:
            r = http_get(url, session=session, headers={"Accept": "application/json"})
        except Exception as exc:  # network failure — try the other host
            errors.append(f"{host}: {type(exc).__name__}: {str(exc)[:80]}")
            continue
        if r.status_code != 200:
            errors.append(f"{host}: HTTP {r.status_code}")
            continue
        try:
            j = r.json()
            children = (j.get("data") or {}).get("children") or []
        except ValueError:
            errors.append(f"{host}: non-JSON response")
            continue
        posts = [normalize_reddit_post(c.get("data") or {}) for c in children
                 if isinstance(c, dict)]
        return [p for p in posts if p.get("title")]
    raise UpstreamError(403 if errors else 502, "; ".join(errors) or "reddit fetch failed")


def check_session(site: str, session: dict | None) -> dict:
    """Probe whether a session still works. Returns {ok, at, detail}."""
    at = store.utcnow()
    if session is None:
        return {"ok": False, "at": at, "detail": "no session saved"}
    if site == "reddit":
        try:
            r = http_get("https://old.reddit.com/r/selfhosted/top.json?t=day&limit=1&raw_json=1",
                         session=session, headers={"Accept": "application/json"})
            if r.status_code == 200:
                try:
                    if (r.json().get("data") or {}).get("children") is not None:
                        return {"ok": True, "at": at, "detail": "reddit listing OK"}
                except ValueError:
                    pass
                return {"ok": False, "at": at,
                        "detail": "reddit returned non-JSON (challenge page?)"}
            return {"ok": False, "at": at, "detail": f"reddit HTTP {r.status_code}"}
        except Exception as exc:
            return {"ok": False, "at": at, "detail": f"{type(exc).__name__}: {str(exc)[:100]}"}
    # generic site: fetch its home page with the cookies and see if it looks signed-in-ish
    home = (session.get("home") or "").strip()
    if not home:
        return {"ok": True, "at": at, "detail": "no check available (no home url); assumed OK"}
    try:
        r = http_get(home, session=session)
        blocked = re.search(r"blocked by network security|prove your humanity|access denied",
                            r.text or "", re.I)
        if r.status_code == 200 and not blocked:
            return {"ok": True, "at": at, "detail": f"home {home} HTTP 200"}
        detail = f"home {home} HTTP {r.status_code}" + (" (blocked)" if blocked else "")
        return {"ok": False, "at": at, "detail": detail}
    except Exception as exc:
        return {"ok": False, "at": at, "detail": f"{type(exc).__name__}: {str(exc)[:100]}"}
