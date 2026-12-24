# doorman

Logged-in fetch gateway: holds per-site browser session cookies (captured from a
real browser login) and fetches pages/posts on behalf of other services (first
consumer: **news-brief**'s Reddit provider).

Why: since Reddit's Nov 2026 lockdown, anonymous RSS/.json/old.reddit are gone
and new API apps are closed — a signed-in session is the only way in. The same
pattern works for any login-walled source (Imgur, Facebook, paywalled sites…).

## How it works

- **Sessions** live in `<data>/sessions/<site>.json` — a list of browser cookies
  (name/value/domain/...) plus metadata (`note`, `home`, `last_check`).
- **Fetches** go out with `curl_cffi` impersonating a real browser
  (`DOORMAN_IMPERSONATE`, default `safari`) and the session's cookies for the
  target host only (domain-matched).
- **Health**: sessions are checked on save, on fetch failures, and by a
  background loop every `DOORMAN_CHECK_MINUTES` (default 60). If a site flips to
  unhealthy, an **ntfy** alert goes out (same NTFY_* env as news-brief).
- The browser is only needed to *obtain* a session (done via the Hermes browser
  + credential vault, or any desktop browser) — nothing here drives a browser.

## API (Bearer token, `Authorization: Bearer $DOORMAN_TOKEN`)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | status page: sessions + last checks (no cookie values; auto-refreshes) |
| GET | `/health` | liveness (no auth) |
| GET | `/api/status` | list sessions + last_check |
| GET | `/api/sessions/<site>` | session metadata (cookie *names* only) |
| PUT | `/api/sessions/<site>` | save cookies: `{"cookies":[{name,value,domain,…}], "note":"", "home":"https://…"}` → runs a check |
| DELETE | `/api/sessions/<site>` | remove a session |
| POST | `/api/sessions/<site>/check` | re-run the check now |
| GET | `/api/reddit/r/<sub>/top?t=day&limit=50` | normalized post list using the `reddit` session |
| POST | `/api/fetch` | `{"url", "session"?, "max_chars"?}` → `{status,url,content_type,text}` |

`412` = no session saved; `502 {"error":"upstream_blocked"}` = the site answered
with a block/challenge (session probably needs refreshing).

## Configuration (env)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DOORMAN_TOKEN` | — (required) | bearer token for every `/api/*` call |
| `DOORMAN_DATA_DIR` | `./data` | session store root (`sessions/<site>.json`) |
| `DOORMAN_HOST` / `DOORMAN_PORT` | `0.0.0.0` / `9140` | listen address |
| `DOORMAN_IMPERSONATE` | `safari` | `curl_cffi` browser profile for fetches |
| `DOORMAN_TIMEOUT` | `30` | upstream request timeout (s) |
| `DOORMAN_CHECK_MINUTES` | `60` | background session re-check interval (`0` = off) |
| `NTFY_SERVER_URL` `NTFY_PUBLISH_TOPIC` `NTFY_TOKEN` | — | ntfy alerts (`NTFY_TITLE`, `NTFY_TAGS`, `NTFY_PRIORITY` optional) |

## Run

Host (current): systemd user unit `doorman.service` on port 9140, env file
`/opt/apps/doorman/doorman.env`, data `/opt/apps/doorman/data`, behind Caddy at
https://doorman.devgnome.com.

```bash
.venv/bin/python -m doorman.cli serve     # (bin/doorman serve)
bin/doorman status                        # list sessions + checks from the store
```

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q      # all network calls are mocked; no live requests
.venv/bin/ruff check .
```

The repo root holds the CI workflow templates (`tests.yaml`, `develop.yaml`,
`docker.yaml`) — they are meant to be copied into `.gitea/workflows/` by a
maintainer (the agent account can't write there). `tests.yaml` runs ruff +
pytest on push/PR; `develop.yaml` builds the rolling `develop` image and
`docker.yaml` builds a release image from `v*.*.*` tags (both via
`private/ci/.gitea/workflows/docker-publish.yaml@v1`; needs repo variable
`DOCKERHUB_TARGET=digitaladapt/doorman`).
