"""`home-budgeter` command: `home-budgeter serve`, `... serve --demo`, `... backup`."""

import argparse
import os

from . import settings


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="home-budgeter", description="Home Budgeter")
    sub = parser.add_subparsers(dest="cmd")

    serve = sub.add_parser("serve", help="run the web app (default)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="auto-reload on code changes")
    serve.add_argument(
        "--demo", action="store_true", help="use a throwaway database filled with sample data"
    )

    sub.add_parser("backup", help="copy the database into data/backups now")

    args = parser.parse_args(argv)
    cmd = args.cmd or "serve"

    if cmd == "backup":
        from .backup import daily_backup, sqlite_path

        path = sqlite_path(settings.db_url())
        target = daily_backup(path, overwrite=True) if path else None
        print(f"Backed up to {target}" if target else "Nothing to back up yet.")
        return

    import uvicorn

    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8000)
    if not _port_free(host, port):
        print(
            f"Port {port} is already in use - is `home-budgeter serve` still running?\n"
            f"  Stop it with Ctrl+C in its terminal, or run on another port: --port {port + 1}"
        )
        raise SystemExit(1)
    if getattr(args, "demo", False):
        from .seed import create_demo_db

        os.environ["BUDGET_DB_URL"] = create_demo_db(settings.DATA_DIR / "demo.db")
        os.environ["BUDGET_BACKUP"] = "0"
        print("Demo mode: using sample data in data/demo.db (your real data is untouched).")
    shown = "localhost" if host in ("0.0.0.0", "::") else host
    print(f"Open http://{shown}:{port}")
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=host,
        port=port,
        reload=getattr(args, "reload", False),
    )


def _port_free(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


if __name__ == "__main__":
    main()
