"""Session store: one JSON file per site under <data>/sessions/<site>.json."""
import json
import re
import pathlib
import time
from datetime import datetime, timezone

from . import config

SITE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dir() -> pathlib.Path:
    d = config.DATA_DIR / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_path(site: str) -> pathlib.Path:
    if not SITE_RE.match(site or ""):
        raise ValueError("bad site name")
    return _dir() / f"{site}.json"


def _meta(site: str, data: dict) -> dict:
    return {
        "site": site,
        "updated_at": data.get("updated_at"),
        "cookie_count": len(data.get("cookies") or []),
        "note": data.get("note") or "",
        "home": data.get("home") or "",
        "last_check": data.get("last_check"),
    }


def load_session(site: str) -> dict | None:
    p = session_path(site)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def save_session(site: str, cookies: list, note: str = "", home: str = "",
                 last_check: dict | None = None) -> dict:
    """Normalise cookies (dicts with at least name+value) and persist."""
    clean = []
    for c in cookies:
        if not isinstance(c, dict) or not c.get("name") or c.get("value") is None:
            continue
        clean.append({
            "name": str(c["name"]),
            "value": str(c["value"]),
            "domain": str(c.get("domain") or ""),
            "path": str(c.get("path") or "/"),
            "secure": bool(c.get("secure", False)),
            "httpOnly": bool(c.get("httpOnly", False)),
            "sameSite": c.get("sameSite") or "",
            "expires": c.get("expires"),
        })
    if not clean:
        raise ValueError("no usable cookies in payload (need a list of {name, value, domain})")
    prev = load_session(site) or {}
    data = {
        "site": site,
        "updated_at": utcnow(),
        "note": note or prev.get("note") or "",
        "home": home or prev.get("home") or "",
        "cookies": clean,
        "last_check": last_check if last_check is not None else prev.get("last_check"),
    }
    session_path(site).write_text(json.dumps(data, indent=1))
    return data


def update_check(site: str, check: dict) -> dict | None:
    s = load_session(site)
    if s is None:
        return None
    s["last_check"] = check
    session_path(site).write_text(json.dumps(s, indent=1))
    return s


def delete_session(site: str) -> bool:
    p = session_path(site)
    if p.exists():
        p.unlink()
        return True
    return False


def list_sessions() -> list[dict]:
    out = []
    for p in sorted(_dir().glob("*.json")):
        site = p.stem
        s = load_session(site)
        if s is not None:
            out.append(_meta(site, s))
    return out


def cookie_header(session: dict, host: str) -> str:
    """Cookie header value for this host (domain-matched cookies only)."""
    host = (host or "").lower()
    parts = []
    for c in session.get("cookies") or []:
        dom = (c.get("domain") or "").lower().lstrip(".")
        if dom and not (host == dom or host.endswith("." + dom)):
            continue
        parts.append(f"{c['name']}={c['value']}")
    return "; ".join(parts)
