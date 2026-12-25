"""Doorman HTTP API (Flask): session store + Reddit listing + generic fetch."""
import hmac
import re
import threading
import time
from functools import wraps

import requests as plain_requests
from flask import Flask, jsonify, render_template, request

from . import __version__, config, store
from . import fetch as ft


def _notify(message: str):
    if not (config.NTFY_SERVER_URL and config.NTFY_PUBLISH_TOPIC):
        return
    try:
        headers = {"Title": config.NTFY_TITLE, "Tags": config.NTFY_TAGS,
                   "Priority": config.NTFY_PRIORITY, "Markdown": "yes"}
        if config.NTFY_TOKEN:
            headers["Authorization"] = f"Bearer {config.NTFY_TOKEN}"
        plain_requests.post(f"{config.NTFY_SERVER_URL}/{config.NTFY_PUBLISH_TOPIC}",
                            data=message.encode(), headers=headers, timeout=15)
    except Exception:
        pass


def _auth_ok() -> bool:
    h = request.headers.get("Authorization", "")
    tok = h[7:].strip() if h.lower().startswith("bearer ") else ""
    tok = tok or request.headers.get("X-Doorman-Token", "")
    return bool(config.TOKEN) and hmac.compare_digest(tok, config.TOKEN)


def api_auth(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not _auth_ok():
            return jsonify({"error": "unauthorized"}), 401
        return fn(*a, **kw)
    return wrapper


def _run_check(site: str, session: dict | None) -> dict:
    chk = ft.check_session(site, session)
    if session is not None:
        prev = (session.get("last_check") or {})
        store.update_check(site, chk)
        changed_bad = (not chk.get("ok")) and (prev.get("ok") is not False)
        if changed_bad:
            _notify(f"**doorman**: session `{site}` needs attention — {chk.get('detail')}")
    return chk


def create_app() -> Flask:
    app = Flask(__name__)

    @app.route("/")
    def home():
        """Public status page: sessions + last checks (no cookie values)."""
        return render_template("home.html", sessions=store.list_sessions(), version=__version__)

    @app.route("/health")
    def health():
        return jsonify({"ok": True, "service": "doorman", "version": __version__,
                        "sessions": len(store.list_sessions())})

    @app.route("/api/status")
    @api_auth
    def api_status():
        return jsonify({"sessions": store.list_sessions()})

    @app.route("/api/sessions/<site>", methods=["GET"])
    @api_auth
    def api_session_get(site):
        s = store.load_session(site)
        if s is None:
            return jsonify({"error": "no such session"}), 404
        return jsonify({"site": site, "updated_at": s.get("updated_at"), "note": s.get("note", ""),
                        "home": s.get("home", ""),
                        "cookie_names": [c["name"] for c in s.get("cookies", [])],
                        "last_check": s.get("last_check")})

    @app.route("/api/sessions/<site>", methods=["PUT"])
    @api_auth
    def api_session_put(site):
        data = request.get_json(silent=True) or {}
        cookies = data.get("cookies")
        if not isinstance(cookies, list):
            return jsonify({"error": "cookies: list of {name, value, domain} required"}), 400
        try:
            saved = store.save_session(site, cookies, note=data.get("note", ""),
                                       home=data.get("home", ""))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        chk = _run_check(site, saved)
        return jsonify({"ok": True, "site": site, "cookies": len(saved["cookies"]), "check": chk})

    @app.route("/api/sessions/<site>", methods=["DELETE"])
    @api_auth
    def api_session_delete(site):
        ok = store.delete_session(site)
        return jsonify({"ok": ok})

    @app.route("/api/sessions/<site>/check", methods=["POST"])
    @api_auth
    def api_session_check(site):
        s = store.load_session(site)
        if s is None:
            return jsonify({"error": "no such session"}), 404
        return jsonify(_run_check(site, s))

    @app.route("/api/reddit/r/<sub>/top")
    @api_auth
    def api_reddit_top(sub):
        t = request.args.get("t", "day")
        try:
            limit = int(request.args.get("limit", 50))
        except ValueError:
            return jsonify({"error": "bad limit"}), 400
        session = store.load_session("reddit")
        if session is None:
            msg = "no reddit session saved — log in and PUT /api/sessions/reddit"
            return jsonify({"error": "no_session", "detail": msg}), 412
        try:
            posts = ft.fetch_reddit(sub, t=t, limit=limit, session=session)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ft.UpstreamError as exc:
            _run_check_if_needed("reddit", session, exc)
            return jsonify({"error": "upstream_blocked", "status": exc.status,
                            "detail": exc.detail}), 502
        return jsonify({"sub": sub, "t": t, "count": len(posts), "posts": posts})

    @app.route("/api/fetch", methods=["POST"])
    @api_auth
    def api_fetch():
        data = request.get_json(silent=True) or {}
        url = (data.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            return jsonify({"error": "url must be http(s)"}), 400
        site = (data.get("session") or "").strip() or None
        session = None
        if site:
            session = store.load_session(site)
            if session is None:
                return jsonify({"error": "no_session", "detail": f"no session for {site}"}), 412
        try:
            max_chars = max(500, min(int(data.get("max_chars", 20000)), 200000))
        except (TypeError, ValueError):
            max_chars = 20000
        try:
            r = ft.http_get(url, session=session)
        except Exception as exc:
            detail = f"{type(exc).__name__}: {str(exc)[:120]}"
            return jsonify({"error": "fetch_failed", "detail": detail}), 502
        ct = r.headers.get("content-type", "")
        body = r.text
        out = {"status": r.status_code, "url": str(r.url), "content_type": ct}
        if "html" in ct or "<html" in body[:500].lower():
            out["text"] = ft.extract_text(body, max_chars)
        else:
            out["text"] = body[:max_chars]
        return jsonify(out)

    return app


def _run_check_if_needed(site, session, exc):
    """On an upstream block during a fetch, refresh the session check so the status shows it."""
    chk = {"ok": False, "at": store.utcnow(), "detail": f"fetch failed: {exc.detail or exc.status}"}
    prev = (session.get("last_check") or {})
    store.update_check(site, chk)
    if prev.get("ok") is not False:
        _notify(f"**doorman**: session `{site}` looks blocked — {chk['detail']}")


def start_checker():
    """Background thread: re-check every saved session every CHECK_MINUTES."""
    if config.CHECK_MINUTES <= 0:
        return None

    def loop():
        time.sleep(5)
        while True:
            for meta in store.list_sessions():
                s = store.load_session(meta["site"])
                if s is not None:
                    try:
                        _run_check(meta["site"], s)
                    except Exception:
                        pass
            time.sleep(config.CHECK_MINUTES * 60)

    t = threading.Thread(target=loop, name="doorman-checker", daemon=True)
    t.start()
    return t
