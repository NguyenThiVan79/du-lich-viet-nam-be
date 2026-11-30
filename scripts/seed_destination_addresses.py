"""Preview verified addresses; --apply backs up and updates existing destinations."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import engine


def plan_changes(before, entries):
    by_slug = {row["slug"]: row for row in before}
    seen = set()
    changes = []
    for entry in entries:
        slug = entry["slug"]
        if slug in seen or slug not in by_slug:
            raise ValueError(f"Duplicate or unknown destination: {slug}")
        seen.add(slug)
        address = entry["address"]
        if not isinstance(address, str) or len(address.strip()) < 10 or address != address.strip():
            raise ValueError(f"Invalid address: {slug}")
        if not entry.get("sources") or any(
            urlsplit(source).scheme not in ("http", "https") or not urlsplit(source).netloc
            for source in entry["sources"]
        ):
            raise ValueError(f"Missing or invalid sources: {slug}")
        row = by_slug[slug]
        if row["address"] != address:
            changes.append({"id": row["id"], "slug": slug, "before": row["address"],
                            "after": address, "sources": entry["sources"]})
    if seen != set(by_slug):
        raise ValueError(f"Manifest does not cover destinations: {sorted(set(by_slug) - seen)}")
    return changes


def apply_changes(connection, changes, updated_at):
    for change in changes:
        result = connection.execute(text(
            "UPDATE destinations SET address = :address, updated_at = :updated_at "
            "WHERE id = :id AND slug = :slug AND address IS NOT DISTINCT FROM :old_address"
        ), {"address": change["after"], "updated_at": updated_at, "id": change["id"],
            "slug": change["slug"], "old_address": change["before"]})
        if result.rowcount != 1:
            raise RuntimeError("Destination changed concurrently; rolling back the batch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    manifest_path = BACKEND_ROOT / "data/destination_addresses.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                if args.apply:
                    connection.execute(text("LOCK TABLE destinations IN SHARE ROW EXCLUSIVE MODE"))
                before = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                changes = plan_changes(before, manifest["destinations"])
                if not args.apply or not changes:
                    transaction.rollback()
                    print(json.dumps({"mode": "preview", "checked": len(before), "pending": len(changes)}))
                    return

                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
                backup_path = BACKEND_ROOT.parent / "database-audit" / f"addresses_{timestamp}" / "address_changes.json"
                backup_path.parent.mkdir(parents=True, exist_ok=False)
                backup = {"status": "planned", "manifest": str(manifest_path),
                          "reviewed_on": manifest["reviewed_on"], "before": before, "changes": changes}
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

                updated_at = datetime.now()
                apply_changes(connection, changes, updated_at)
                expected = {row["id"]: dict(row) for row in before}
                for change in changes:
                    expected[change["id"]].update(address=change["after"], updated_at=updated_at)
                actual = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                if actual != list(expected.values()):
                    raise RuntimeError("Unexpected data difference; rolling back the batch")
                transaction.commit()
                backup["status"] = "committed"
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
                print(json.dumps({"checked": len(before), "updated": len(changes), "backup": str(backup_path)}))
            except Exception:
                if transaction.is_active:
                    transaction.rollback()
                raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
