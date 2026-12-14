"""Operational CLI.   python -m app.cli create-admin --username admin
Password comes from a hidden prompt or PULSE_ADMIN_PASSWORD - never from argv or defaults."""
import argparse
import getpass
import os
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password, validate_password_strength
from app.db.models import Role, User
from app.db.session import make_app_engine, make_session_factory


def create_admin(username: str) -> int:
    s = get_settings()
    password = os.environ.get("PULSE_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    validate_password_strength(password, s.password_min_length)
    db = make_session_factory(make_app_engine(s.app_database_url))()
    if db.scalar(select(User).where(User.username == username)):
        print("User already exists", file=sys.stderr)
        return 1
    db.add(User(username=username, password_hash=hash_password(password), role=Role.ADMIN))
    db.commit()
    print(f"Admin '{username}' created")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("--username", required=True)
    sub.add_parser("check-config")
    args = p.parse_args(argv)
    if args.cmd == "check-config":
        s = get_settings()  # raises on unsafe production config
        print(f"Config OK (env={s.app_env}, data_source={s.data_source})")
        return 0
    return create_admin(args.username)


if __name__ == "__main__":
    sys.exit(main())
