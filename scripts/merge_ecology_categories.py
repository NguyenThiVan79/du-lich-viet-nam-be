"""Preview the ecology category merge; --apply backs up affected tables and commits."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import engine

TARGET_SLUG = "sinh-thai"
SOURCE_SLUG = "danh-muc-sinh-thai"
TARGET_NAME = "Sinh thái"


def merge_categories(connection):
    target = connection.execute(text("SELECT * FROM categories WHERE slug = :slug"),
                                {"slug": TARGET_SLUG}).mappings().first()
    source = connection.execute(text("SELECT * FROM categories WHERE slug = :slug"),
                                {"slug": SOURCE_SLUG}).mappings().first()
    if target is None or not target["is_active"]:
        raise ValueError("The active canonical ecology category is required")
    if target["name"] != TARGET_NAME:
        connection.execute(text("UPDATE categories SET name = :name WHERE id = :id"),
                           {"name": TARGET_NAME, "id": target["id"]})
    moved = 0
    if source is not None:
        moved = connection.execute(text(
            "UPDATE destinations SET category_id = :target WHERE category_id = :source"
        ), {"target": target["id"], "source": source["id"]}).rowcount
        connection.execute(text("DELETE FROM categories WHERE id = :id"), {"id": source["id"]})
    return {"target_id": target["id"], "source_id": source["id"] if source else None,
            "moved": moved, "removed": int(source is not None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                if args.apply:
                    connection.execute(text("LOCK TABLE categories, destinations IN SHARE ROW EXCLUSIVE MODE"))
                before = {table: [dict(row) for row in connection.execute(
                    text(f"SELECT * FROM {table} ORDER BY id")
                ).mappings()] for table in ("categories", "destinations")}
                target = next((row for row in before["categories"] if row["slug"] == TARGET_SLUG), None)
                source = next((row for row in before["categories"] if row["slug"] == SOURCE_SLUG), None)
                if target is None or not target["is_active"]:
                    raise ValueError("The active canonical ecology category is required")
                moved_ids = [row["id"] for row in before["destinations"]
                             if source and row["category_id"] == source["id"]]
                if not args.apply or (source is None and target["name"] == TARGET_NAME):
                    transaction.rollback()
                    print(json.dumps({"mode": "preview", "move_destinations": len(moved_ids),
                                      "remove_categories": int(source is not None)}))
                    return

                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
                backup_dir = BACKEND_ROOT.parent / "database-audit" / f"ecology_merge_{timestamp}"
                backup_dir.mkdir(parents=True, exist_ok=False)
                backup_path = backup_dir / "category_merge.json"
                backup = {"status": "planned", "before": before, "moved_destination_ids": moved_ids}
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
                result = merge_categories(connection)

                expected_categories = [dict(row) for row in before["categories"]
                                       if not source or row["id"] != source["id"]]
                for row in expected_categories:
                    if row["id"] == target["id"]:
                        row["name"] = TARGET_NAME
                expected_destinations = [dict(row) for row in before["destinations"]]
                for row in expected_destinations:
                    if row["id"] in moved_ids:
                        row["category_id"] = target["id"]
                for table, expected in (("categories", expected_categories),
                                        ("destinations", expected_destinations)):
                    actual = [dict(row) for row in connection.execute(
                        text(f"SELECT * FROM {table} ORDER BY id")
                    ).mappings()]
                    if actual != expected:
                        raise RuntimeError("Unexpected data difference; rolling back the merge")
                transaction.commit()
                backup.update(status="committed", result=result)
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
                print(json.dumps({**result, "backup": str(backup_path),
                                  "total_destinations": len(expected_destinations)}))
            except Exception:
                if transaction.is_active:
                    transaction.rollback()
                raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
