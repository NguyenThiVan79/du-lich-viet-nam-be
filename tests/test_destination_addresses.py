import json
import unittest
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, text

from scripts.seed_destination_addresses import plan_changes, apply_changes


class DestinationAddressTests(unittest.TestCase):
    def setUp(self):
        self.before = [{"id": 1, "slug": "place-a", "address": "Old A", "name": "Place A"},
                       {"id": 2, "slug": "place-b", "address": None, "name": "Place B"}]
        self.entries = [{"slug": row["slug"], "address": f"Detailed address {row['id']}, Việt Nam",
                         "sources": ["https://example.com/address"]} for row in self.before]

    def test_manifest_covers_all_seed_destinations_and_sources_are_present(self):
        data = Path(__file__).resolve().parents[1] / "data"
        entries = json.loads((data / "destination_addresses.json").read_text(encoding="utf-8"))["destinations"]
        existing = json.loads((data / "destination_content.json").read_text(encoding="utf-8"))["destinations"]
        additional = json.loads((data / "additional_destinations.json").read_text(encoding="utf-8"))["destinations"]
        expected = {row["slug"] for row in existing + additional}
        before = [{"id": index, "slug": slug, "address": None} for index, slug in enumerate(sorted(expected))]
        self.assertEqual(len(plan_changes(before, entries)), len(expected))
        addresses = {entry["slug"]: entry["address"] for entry in entries}
        for entry in additional:
            self.assertEqual(entry["address"], addresses[entry["slug"]])

    def test_plan_is_idempotent_and_rejects_incomplete_duplicate_or_unknown_entries(self):
        changes = plan_changes(self.before, self.entries)
        after = [dict(row, address=entry["address"]) for row, entry in zip(self.before, self.entries)]
        self.assertEqual(len(changes), 2)
        self.assertEqual(plan_changes(after, self.entries), [])
        for entries in (self.entries[:1], self.entries + self.entries[:1],
                        self.entries + [{"slug": "unknown"}]):
            with self.assertRaises(ValueError):
                plan_changes(self.before, entries)
        for invalid in ({"address": " "}, {"sources": []}, {"sources": ["file:///bad"]}):
            with self.assertRaises(ValueError):
                plan_changes(self.before, [self.entries[0] | invalid, self.entries[1]])

    def test_apply_preserves_other_fields_and_concurrent_change_rolls_back_batch(self):
        engine = create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE destinations (id INTEGER PRIMARY KEY, slug TEXT, name TEXT, address TEXT, updated_at TIMESTAMP, is_active BOOLEAN)"))
                for row in self.before:
                    connection.execute(text("INSERT INTO destinations (id, slug, name, address, is_active) VALUES (:id, :slug, :name, :address, 0)"), row)
            changes = plan_changes(self.before, self.entries)
            with engine.begin() as connection:
                apply_changes(connection, changes, datetime.now())
                actual = [dict(row) for row in connection.execute(text("SELECT id, slug, name, address FROM destinations ORDER BY id")).mappings()]
                self.assertEqual(actual, [dict(row, address=entry["address"]) for row, entry in zip(self.before, self.entries)])
                self.assertEqual(connection.execute(text("SELECT SUM(is_active) FROM destinations")).scalar(), 0)
            with engine.begin() as connection:
                connection.execute(text("UPDATE destinations SET address = CASE id WHEN 1 THEN 'Old A' ELSE 'Concurrent edit' END"))
            with self.assertRaises(RuntimeError), engine.begin() as connection:
                apply_changes(connection, changes, datetime.now())
            with engine.connect() as connection:
                self.assertEqual(connection.execute(text("SELECT address FROM destinations WHERE id = 1")).scalar(), "Old A")
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
