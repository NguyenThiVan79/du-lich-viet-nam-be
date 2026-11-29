import unittest

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.database import Base
import app.models
from app.models.category import Category
from app.models.destination import Destination
from app.models.province import Province
from app.routers.category import get_category_detail
from scripts.merge_ecology_categories import merge_categories


class CategoryMergeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        # Disposable in-memory fixtures only; production schema uses Alembic.
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add(Province(id=1, name="Tỉnh", slug="tinh"))
            db.add_all([
                Category(id=1, name="Sinh thái", slug="sinh-thai"),
                Category(id=2, name="Danh mục sinh thái", slug="danh-muc-sinh-thai"),
                Category(id=3, name="Khác", slug="khac"),
            ])
            db.flush()
            for ident, category_id, active in ((1, 1, True), (2, 2, True),
                                                (3, 2, False), (4, 3, True)):
                db.add(Destination(id=ident, category_id=category_id, province_id=1,
                                   name=f"Điểm {ident}", slug=f"diem-{ident}",
                                   content="Nội dung", image="https://example.org/image.jpg",
                                   is_active=active))
            db.commit()

    def tearDown(self):
        self.engine.dispose()

    def test_merge_preserves_all_destination_fields_and_hidden_state(self):
        with self.engine.begin() as connection:
            before = [dict(row) for row in connection.execute(
                text("SELECT * FROM destinations ORDER BY id")
            ).mappings()]
            result = merge_categories(connection)
            self.assertEqual(result["moved"], 2)
            self.assertEqual(result["removed"], 1)
            for row in before:
                if row["category_id"] == 2:
                    row["category_id"] = 1
            after = [dict(row) for row in connection.execute(
                text("SELECT * FROM destinations ORDER BY id")
            ).mappings()]
            self.assertEqual(after, before)
            self.assertIsNone(connection.execute(
                text("SELECT id FROM categories WHERE id = 2")
            ).first())

    def test_running_merge_twice_is_safe(self):
        with self.engine.begin() as connection:
            merge_categories(connection)
            second = merge_categories(connection)
            self.assertEqual((second["moved"], second["removed"]), (0, 0))

    def test_missing_target_does_not_move_or_delete_source(self):
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE categories SET slug = 'other' WHERE id = 1"))
            with self.assertRaises(ValueError):
                merge_categories(connection)
            self.assertEqual(connection.execute(
                text("SELECT count(*) FROM destinations WHERE category_id = 2")
            ).scalar_one(), 2)
            self.assertIsNotNone(connection.execute(
                text("SELECT id FROM categories WHERE id = 2")
            ).first())

    def test_old_category_link_resolves_to_canonical_visible_destinations(self):
        with self.engine.begin() as connection:
            merge_categories(connection)
        with Session(self.engine) as db:
            detail = get_category_detail("danh-muc-sinh-thai", db)
            self.assertEqual(detail["slug"], "sinh-thai")
            self.assertEqual({place.id for place in detail["destinations"]}, {1, 2})


if __name__ == "__main__":
    unittest.main()
