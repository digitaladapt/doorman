"""Runtime configuration for doorman (all via environment / env file)."""
import os
import pathlib

BASE = pathlib.Path(__file__).resolve().parent.parent


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


DATA_DIR = pathlib.Path(os.environ.get("DOORMAN_DATA_DIR", str(BASE / "data")))
HOST = os.environ.get("DOORMAN_HOST", "0.0.0.0")
PORT = _int_env("DOORMAN_PORT", 9140)
TOKEN = os.environ.get("DOORMAN_TOKEN", "").strip()

# curl_cffi impersonation profile ("safari", "chrome", "chrome124", ...)
IMPERSONATE = os.environ.get("DOORMAN_IMPERSONATE", "safari").strip() or "safari"
REQUEST_TIMEOUT = _int_env("DOORMAN_TIMEOUT", 30)

# background session checker
CHECK_MINUTES = _int_env("DOORMAN_CHECK_MINUTES", 60)

# ntfy alerts when a session stops working (same conventions as news-brief)
NTFY_SERVER_URL = os.environ.get("NTFY_SERVER_URL", "").rstrip("/")
NTFY_PUBLISH_TOPIC = os.environ.get("NTFY_PUBLISH_TOPIC", "")
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "")
NTFY_TITLE = os.environ.get("NTFY_TITLE", "Doorman")
NTFY_PRIORITY = os.environ.get("NTFY_PRIORITY", "3")
NTFY_TAGS = os.environ.get("NTFY_TAGS", "hermes-agent")
