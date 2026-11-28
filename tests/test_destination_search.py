import asyncio
import json
import unittest
import unicodedata
from urllib.parse import urlencode

from fastapi import FastAPI
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
import app.models
from app.models.category import Category
from app.models.destination import Destination
from app.models.province import Province
from app.routers.destination import router, search_destinations
from app.schemas.destination import DestinationSearchResponse


class DestinationSearchTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

        @event.listens_for(self.engine, "connect")
        def translate(connection, _record):
            # SQLite equivalent of PostgreSQL translate(), including deletion of extra marks.
            connection.create_function("translate", 3, lambda value, source, target: value.translate({
                ord(char): target[index] if index < len(target) else None
                for index, char in enumerate(source)
            }))

        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.beach = Category(name="Biển đảo", slug="bien-dao")
        self.culture = Category(name="Văn hóa", slug="van-hoa")
        self.hidden = Category(name="Danh mục bí mật", slug="bi-mat", is_active=False)
        self.qn = Province(name="Quảng Ninh", slug="quang-ninh")
        self.dn = Province(name="Đà Nẵng", slug="da-nang")
        self.hue = Province(name="Huế", slug="hue")
        self.db.add_all([self.beach, self.culture, self.hidden, self.qn, self.dn, self.hue])
        self.db.flush()

        def place(name, slug, category, province, **values):
            return Destination(name=name, slug=slug, category_id=category.id, province_id=province.id, **values)

        self.ha_long = place("Vịnh Hạ Long", "ha-long", self.beach, self.qn, address="Bãi Cháy", is_featured=True)
        self.my_khe = place("Bãi biển Mỹ Khê", "my-khe", self.beach, self.dn, description="100% tự nhiên")
        self.public = [self.ha_long, self.my_khe, place("Chùa Thiên Mụ", "thien-mu", self.culture, self.hue)]
        self.public += [place(f"Điểm số {i}", f"diem-{i}", self.culture, self.dn) for i in range(9)]
        self.db.add_all(self.public + [
            place("Bí mật trong danh mục ẩn", "hidden-category", self.hidden, self.qn),
            place("Bí mật địa điểm ẩn", "hidden-place", self.beach, self.qn, is_active=False),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_search_supports_accents_case_and_whitespace(self):
        for keyword in ("ha long", "HẠ LONG", "  Hạ   Long  ", unicodedata.normalize("NFD", "Hạ Long")):
            with self.subTest(keyword=keyword):
                result = search_destinations(self.db, search=keyword)
                self.assertEqual([place.id for place in result["items"]], [self.ha_long.id])

    def test_search_matches_address_province_category_and_description(self):
        for keyword in ("bai chay", "quang ninh", "vinh ha long"):
            with self.subTest(keyword=keyword):
                self.assertEqual(search_destinations(self.db, search=keyword)["total"], 1)
        self.assertEqual(search_destinations(self.db, search="bien dao")["total"], 2)
        self.assertEqual(search_destinations(self.db, search="tu nhien")["items"][0].id, self.my_khe.id)
        self.assertEqual(search_destinations(self.db, search="ha quang")["total"], 0)

    def test_decomposed_stored_text_is_searchable(self):
        self.ha_long.name = unicodedata.normalize("NFD", self.ha_long.name)
        self.db.commit()
        self.assertEqual(search_destinations(self.db, search="vinh ha long")["total"], 1)

    def test_filters_combine_and_never_expose_hidden_content(self):
        result = search_destinations(self.db, search="ha", category_id=self.beach.id,
                                     province_id=self.qn.id, is_featured=True)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0].id, self.ha_long.id)
        self.assertEqual(search_destinations(self.db, is_featured=False)["total"], 11)
        self.assertEqual(search_destinations(self.db, category_id=self.hidden.id)["total"], 0)
        self.assertEqual(search_destinations(self.db, search="bi mat")["total"], 0)
        self.assertEqual(search_destinations(self.db, category_id=99999)["total"], 0)

    def test_like_wildcards_are_literal(self):
        self.assertEqual(search_destinations(self.db, search="%")["total"], 1)
        self.assertEqual(search_destinations(self.db, search="_")["total"], 0)
        self.assertEqual(search_destinations(self.db, search="%' OR 1=1 --")["total"], 0)

    def test_pagination_totals_order_and_out_of_range_page(self):
        pages = [search_destinations(self.db, page=number, page_size=5) for number in (1, 2, 3)]
        self.assertEqual([len(page["items"]) for page in pages], [5, 5, 2])
        self.assertTrue(all(page["total"] == 12 and page["total_pages"] == 3 for page in pages))
        ids = [place.id for page in pages for place in page["items"]]
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual(ids[0], self.ha_long.id)
        result = search_destinations(self.db, page=999, page_size=5)
        self.assertEqual(result["page"], 3)
        self.assertEqual([place.id for place in result["items"]], ids[-2:])
        DestinationSearchResponse.model_validate(result)

    def test_empty_search_result_has_consistent_pagination(self):
        result = search_destinations(self.db, search="no-results-here", page=99)
        self.assertEqual(result, {"items": [], "total": 0, "page": 1, "page_size": 8, "total_pages": 0})

    def test_http_validation_and_serialized_pagination(self):
        app = FastAPI()
        app.include_router(router, prefix="/api")
        app.dependency_overrides[get_db] = lambda: self.db

        async def request(params):
            messages = []
            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}
            async def send(message):
                messages.append(message)
            path = "/api/search/destinations"
            await app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
                "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": urlencode(params).encode(),
                "headers": [], "server": ("test", 80), "client": ("test", 1), "root_path": "",
            }, receive, send)
            status = next(m["status"] for m in messages if m["type"] == "http.response.start")
            body = json.loads(b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body"))
            return status, body

        status, body = asyncio.run(request({"search": "ha long", "page_size": 2}))
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["items"][0]["province"]["slug"], "quang-ninh")
        for params in (
            {"page": 0}, {"page": "bad"}, {"page_size": 0}, {"page_size": 49},
            {"category_id": -1}, {"province_id": 0}, {"is_featured": "maybe"}, {"search": "a" * 201},
        ):
            with self.subTest(params=params):
                self.assertEqual(asyncio.run(request(params))[0], 422)


if __name__ == "__main__":
    unittest.main()
