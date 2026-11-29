"""Preview additional destinations; --apply inserts missing slugs without editing existing rows."""

import argparse
import json
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import engine
from app.schemas.destination import DestinationCreate


def normalized_name(value):
    value = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    return " ".join("".join(char for char in value if not unicodedata.combining(char)).split())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((BACKEND_ROOT / "data/additional_destinations.json").read_text(encoding="utf-8"))
    images = json.loads((BACKEND_ROOT / "data/travel_images.json").read_text(encoding="utf-8"))
    minimum = manifest["minimum_per_active_category"]

    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                before = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                original_ids = [row["id"] for row in before]
                by_slug = {row["slug"]: row for row in before}
                names = {normalized_name(row["name"]): row["slug"] for row in before}
                categories = {row["slug"]: dict(row) for row in connection.execute(
                    text("SELECT id, name, slug, is_active FROM categories ORDER BY id")
                ).mappings()}
                provinces = dict(connection.execute(text("SELECT slug, id FROM provinces")).all())
                planned_counts = {row["id"]: sum(place["category_id"] == row["id"] and place["is_active"]
                                                 for place in before)
                                  for row in categories.values() if row["is_active"]}
                pending = []
                seen = set()
                for entry in manifest["destinations"]:
                    slug = entry["slug"]
                    if slug in seen:
                        raise ValueError(f"Duplicate slug in manifest: {slug}")
                    seen.add(slug)
                    if slug in by_slug:
                        if normalized_name(by_slug[slug]["name"]) != normalized_name(entry["name"]):
                            raise ValueError(f"Slug belongs to another destination: {slug}")
                        continue
                    name = normalized_name(entry["name"])
                    if name in names:
                        raise ValueError(f"Destination name already exists: {slug}")
                    names[name] = slug
                    category = categories.get(entry["category_slug"])
                    province_id = provinces.get(entry["province_slug"])
                    if not category or not category["is_active"] or not province_id:
                        raise ValueError(f"Missing or inactive category/province for: {slug}")
                    if len(entry["content"].split("\n\n")) < 4 or not entry["sources"]:
                        raise ValueError(f"Incomplete introduction or sources: {slug}")
                    photo = images["photos"][images["destinations"][slug]]
                    payload = DestinationCreate(
                        category_id=category["id"], province_id=province_id,
                        name=entry["name"], slug=slug, address=entry["address"],
                        description=entry["description"], content=entry["content"],
                        image=photo["image"], is_featured=False,
                    ).model_dump()
                    payload["is_active"] = True
                    pending.append(payload)
                    planned_counts[category["id"]] += 1

                summary = [{"slug": row["slug"], "name": row["name"],
                            "active_destinations": planned_counts[row["id"]]}
                           for row in categories.values() if row["is_active"]]
                if not args.apply or not pending:
                    transaction.rollback()
                    print(json.dumps({"mode": "preview", "pending": len(pending), "categories": summary},
                                     ensure_ascii=True))
                    return
                if any(count < minimum for count in planned_counts.values()):
                    raise ValueError("Not every active category reaches the requested minimum")

                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
                backup_dir = BACKEND_ROOT.parent / "database-audit" / f"destinations_{timestamp}"
                backup_dir.mkdir(parents=True, exist_ok=False)
                backup_path = backup_dir / "destination_changes.json"
                backup = {"status": "planned", "destinations_before": before,
                          "planned_inserts": pending, "inserted_ids": []}
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")

                inserted_ids = []
                for payload in pending:
                    columns = ", ".join(payload)
                    parameters = ", ".join(f":{column}" for column in payload)
                    inserted_ids.append(connection.execute(text(
                        f"INSERT INTO destinations ({columns}) VALUES ({parameters}) RETURNING id"
                    ), payload).scalar_one())

                after = [dict(row) for row in connection.execute(
                    text("SELECT * FROM destinations ORDER BY id")
                ).mappings()]
                if [row for row in after if row["id"] in original_ids] != before:
                    raise RuntimeError("Existing destinations changed; rolling back")
                if len(after) != len(before) + len(pending):
                    raise RuntimeError("Unexpected destination count; rolling back")
                for row in categories.values():
                    if row["is_active"] and sum(place["category_id"] == row["id"] and place["is_active"]
                                                for place in after) < minimum:
                        raise RuntimeError("A category does not meet the minimum; rolling back")

                transaction.commit()
                backup.update(status="committed", inserted_ids=inserted_ids, categories_after=summary)
                backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
                print(json.dumps({"inserted": len(inserted_ids), "total": len(after),
                                  "existing_rows_unchanged": True, "backup": str(backup_path),
                                  "categories": summary}, ensure_ascii=True))
            except Exception:
                if transaction.is_active:
                    transaction.rollback()
                raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
