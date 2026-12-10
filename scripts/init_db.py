"""Initialize the bundled SQLite schema and optionally provision an administrator."""

import argparse
import getpass
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from backend.app.db import DEFAULT_DB, ROOT, audit, connect, initialize
from backend.app.schemas import Register
from backend.app.security import HASHER


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.getenv("NOVA_DB_PATH") or DEFAULT_DB)
    accounts = parser.add_mutually_exclusive_group()
    accounts.add_argument("--admin-email", help="Create a new administrator")
    accounts.add_argument("--promote-email", help="Promote a registered user and invalidate their sessions")
    parser.add_argument("--admin-name", default="Nova Administrator")
    args = parser.parse_args()
    path = args.db if args.db.is_absolute() else ROOT / args.db
    initialize(path)
    if args.admin_email:
        password = os.getenv("NOVA_ADMIN_PASSWORD") or getpass.getpass("New administrator password: ")
        try:
            account = Register(name=args.admin_name, email=args.admin_email, password=password)
        except ValidationError:
            parser.error("Use a valid email and a password of 10 to 128 characters.")
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            email = account.email.casefold()
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                parser.error("This account already exists. Use --promote-email to grant admin access.")
            admin_id = db.execute(
                "INSERT INTO users (name,email,password_hash,role) VALUES (?,?,?,'admin')",
                (account.name, email, HASHER.hash(account.password)),
            ).lastrowid
            audit(db, admin_id, "administrator_provisioned", admin_id)
    elif args.promote_email:
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT id, role FROM users WHERE email = ?", (args.promote_email.casefold(),)).fetchone()
            if not user:
                parser.error("Register the user before promotion.")
            if user["role"] != "admin":
                db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (user["id"],))
                db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
                audit(db, user["id"], "administrator_promoted", user["id"])
    with connect(path) as db:
        records = db.execute("SELECT count(*) FROM knowledge_records").fetchone()[0]
        foreign_key_issues = db.execute("PRAGMA foreign_key_check").fetchall()
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok" or foreign_key_issues:
        parser.exit(1, "Database integrity check failed.\n")
    print(f"Initialized {path} with {records} records. Database integrity OK.")


if __name__ == "__main__":
    main()
