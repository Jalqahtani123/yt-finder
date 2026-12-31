"""Command line entry point: serve, backup, generate-key, reset-password."""

from __future__ import annotations

import argparse
import getpass
import sys

import uvicorn
from cryptography.fernet import Fernet
from sqlalchemy import select

from .config import get_settings
from .context import AppContext
from .core.security import hash_password
from .db.migrate import upgrade
from .db.models import User
from .db.session import Database
from .ops.backup import create_backup


def serve(reload: bool = False) -> None:
    settings = get_settings()
    uvicorn.run(
        "scoutos.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        reload=reload,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=5,  # open event streams must not block SIGTERM
    )


def reset_password(username: str) -> int:
    db = Database(get_settings().database_path)
    upgrade(db)
    password = getpass.getpass("New password (10 characters or more): ")
    if len(password) < 10:
        print("Use at least 10 characters.", file=sys.stderr)
        return 1
    with db.session() as s:
        user = s.scalar(select(User).where(User.username == username))
        if not user:
            print(f"No user named {username}.", file=sys.stderr)
            return 1
        user.password_hash = hash_password(password)
        user.session_version += 1
        user.is_active = True
    print("Password updated. Existing sessions are signed out.")
    return 0


def backup() -> int:
    ctx = AppContext.build(get_settings())
    try:
        result = create_backup(ctx)
    finally:
        ctx.close()
    print(f"{ctx.settings.backup_dir / result['name']} ({result['size'] / 2**20:.1f} MB)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="scoutos")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("serve", help="run the server (default)")
    run.add_argument("--reload", action="store_true")
    commands.add_parser("backup", help="write a database backup, also while the server runs")
    commands.add_parser("generate-key", help="print a new ENCRYPTION_KEY")
    reset = commands.add_parser("reset-password", help="set a user's password")
    reset.add_argument("username")
    args = parser.parse_args()
    if args.command == "generate-key":
        print(Fernet.generate_key().decode())
        return 0
    if args.command == "backup":
        return backup()
    if args.command == "reset-password":
        return reset_password(args.username)
    serve(getattr(args, "reload", False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
