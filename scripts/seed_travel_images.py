"""Fill missing travel cover images; preview by default, use --apply to save."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((BACKEND_ROOT / "data/travel_images.json").read_text(encoding="utf-8"))

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            changes = []
            before = {}
            for table in ("categories", "destinations"):
                rows = connection.execute(text(f"SELECT * FROM {table} ORDER BY id")).mappings().all()
                before[table] = [dict(row) for row in rows]
                for row in rows:
                    photo_key = manifest[table].get(row["slug"])
                    if photo_key and not (row["image"] or "").strip():
                        changes.append({
                            "table": table,
                            "id": row["id"],
                            "slug": row["slug"],
                            "before": row["image"],
                            "after": manifest["photos"][photo_key]["image"],
                        })

            counts = {table: sum(change["table"] == table for change in changes)
                      for table in before}
            if not args.apply or not changes:
                transaction.rollback()
                print(json.dumps({"mode": "preview", "missing_images": counts}))
                return

            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            backup_dir = BACKEND_ROOT.parent / "database-audit" / f"images_{timestamp}"
            backup_dir.mkdir(parents=True, exist_ok=False)
            backup_path = backup_dir / "image_changes.json"
            backup = {"status": "planned", "changes": changes}
            backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")

            for change in changes:
                result = connection.execute(text(
                    f"UPDATE {change['table']} SET image = :after "
                    "WHERE id = :id AND image IS NOT DISTINCT FROM :before"
                ), change)
                if result.rowcount != 1:
                    raise RuntimeError("Image changed concurrently; rolling back the batch")

            # Ensure every other field and every row in these tables stays intact.
            expected = {table: [dict(row) for row in rows] for table, rows in before.items()}
            for change in changes:
                for row in expected[change["table"]]:
                    if row["id"] == change["id"]:
                        row["image"] = change["after"]
            for table in before:
                actual = [dict(row) for row in connection.execute(
                    text(f"SELECT * FROM {table} ORDER BY id")
                ).mappings()]
                if actual != expected[table]:
                    raise RuntimeError("Unexpected data difference; rolling back the batch")

            transaction.commit()
            backup["status"] = "committed"
            backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"updated": counts, "backup": str(backup_path)}))
        except Exception:
            if transaction.is_active:
                transaction.rollback()
            raise
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
