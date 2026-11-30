"""Initialize user/admin roles and optionally an admin. Preview unless --apply."""

import argparse
import getpass
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from pydantic import ValidationError
from app.schemas.user import UserRegister
from app.services.bootstrap import bootstrap_access


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--admin-email")
    parser.add_argument("--admin-username")
    parser.add_argument("--admin-name")
    args = parser.parse_args()
    identity = (args.admin_email, args.admin_username, args.admin_name)
    if any(identity) and not all(identity):
        parser.error("Provide --admin-email, --admin-username and --admin-name together.")
    admin = None
    if all(identity):
        password = getpass.getpass("Admin password (8-128 characters): ")
        if password != getpass.getpass("Confirm admin password: "):
            parser.error("Passwords do not match.")
        try:
            admin = UserRegister(full_name=args.admin_name, username=args.admin_username,
                                 email=args.admin_email, password=password)
        except ValidationError as error:
            parser.error(json.dumps(error.errors(include_input=False, include_context=False)))
    with SessionLocal() as db:
        try:
            result = bootstrap_access(db, admin)
            if args.apply:
                db.commit()
            else:
                db.rollback()
        except Exception:
            db.rollback()
            raise
    print(json.dumps({"mode": "apply" if args.apply else "preview", **result}))


if __name__ == "__main__":
    main()
