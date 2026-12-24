"""CLI for doorman."""
import argparse
import sys

from . import config


def cmd_serve(args):
    import waitress

    from .server import create_app, start_checker
    app = create_app()
    start_checker()
    print(f"doorman listening on http://{config.HOST}:{config.PORT}")
    waitress.serve(app, host=config.HOST, port=config.PORT, threads=8)


def cmd_status(args):
    from . import store
    for s in store.list_sessions():
        lc = s.get("last_check") or {}
        print(f"{s['site']}: cookies={s['cookie_count']} updated={s['updated_at']} "
              f"last_check={'ok' if lc.get('ok') else 'FAIL'} ({lc.get('detail','')})")


def main(argv=None):
    p = argparse.ArgumentParser(prog="doorman", description="Doorman — logged-in fetch gateway")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve").set_defaults(fn=cmd_serve)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main(sys.argv[1:])
