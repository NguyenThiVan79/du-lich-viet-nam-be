"""Preview curated destination introductions; use --apply to back up and save."""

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
    manifest = json.loads((BACKEND_ROOT / "data/destination_content.json").read_text(encoding="utf-8"))

    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                before = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                by_slug = {row["slug"]: row for row in before}
                expected = {row["id"]: dict(row) for row in before}
                changes = []
                seen = set()
                for entry in manifest["destinations"]:
                    slug = entry["slug"]
                    if slug in seen:
                        raise ValueError(f"Duplicate destination: {slug}")
                    seen.add(slug)
                    if slug not in by_slug:
                        raise ValueError(f"Destination does not exist: {slug}")
                    if len(entry["content"].split("\n\n")) < 4 or not entry["sources"]:
                        raise ValueError(f"Incomplete introduction or missing sources: {slug}")
                    row = by_slug[slug]
                    fields = {field: entry[field] for field in ("content", "description")
                              if field in entry and entry[field] != row[field]}
                    if fields:
                        changes.append({
                            "id": row["id"], "slug": slug,
                            "before": {field: row[field] for field in fields},
                            "after": fields,
                        })
                        expected[row["id"]].update(fields)

                summary = {
                    "destinations": len(changes),
                    "content": sum("content" in change["after"] for change in changes),
                    "description": sum("description" in change["after"] for change in changes),
                }
                if not args.apply or not changes:
                    transaction.rollback()
                    print(json.dumps({"mode": "preview", "pending": summary}))
                    return

                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
                backup_dir = BACKEND_ROOT.parent / "database-audit" / f"content_{timestamp}"
                backup_dir.mkdir(parents=True, exist_ok=False)
                backup_path = backup_dir / "content_changes.json"
                backup = {"status": "planned", "changes": changes}
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")

                for change in changes:
                    fields = tuple(change["after"])
                    assignments = ", ".join(f"{field} = :new_{field}" for field in fields)
                    conditions = " AND ".join(
                        f"{field} IS NOT DISTINCT FROM :old_{field}" for field in fields
                    )
                    params = {"id": change["id"]}
                    params.update({f"new_{field}": value for field, value in change["after"].items()})
                    params.update({f"old_{field}": value for field, value in change["before"].items()})
                    result = connection.execute(text(
                        f"UPDATE destinations SET {assignments} WHERE id = :id AND {conditions}"
                    ), params)
                    if result.rowcount != 1:
                        raise RuntimeError("Content changed concurrently; rolling back the batch")

                actual = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                if actual != list(expected.values()):
                    raise RuntimeError("Unexpected data difference; rolling back the batch")

                transaction.commit()
                backup["status"] = "committed"
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps({"updated": summary, "backup": str(backup_path)}))
            except Exception:
                if transaction.is_active:
                    transaction.rollback()
                raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
