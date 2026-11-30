import asyncio
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
import app.models
from app.models.category import Category
from app.models.destination import Destination
from app.models.favorite import Favorite
from app.models.province import Province
from app.models.role import Role
from app.models.user import User
from app.routers import auth, favorite
from app.services import auth_service


class FavoriteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool,
                                    connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        for module in (auth, auth_service):
            patcher = patch.object(module, "SECRET_KEY", "favorites-isolated-test-secret-123456789")
            patcher.start()
            self.addCleanup(patcher.stop)
        self.category = Category(name="Biển", slug="bien", is_active=True)
        self.province = Province(name="Quảng Ninh", slug="quang-ninh")
        role = Role(name="user")
        self.db.add_all([self.category, self.province, role])
        self.db.flush()
        self.users = [User(full_name=f"User {i}", username=f"user{i}", email=f"user{i}@example.com",
                           hashed_password="fixture-password-hash", role_id=role.id, is_active=True)
                      for i in range(2)]
        self.db.add_all(self.users)
        self.place = self.add_place("ha-long")
        self.db.commit()
        self.tokens = [auth_service.create_access_token({
            "sub": str(u.id), "pwd": auth_service.password_fingerprint(u.hashed_password),
        }) for u in self.users]
        self.app = FastAPI()
        self.app.include_router(favorite.router, prefix="/api")
        self.app.dependency_overrides[get_db] = lambda: self.db

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_place(self, slug):
        place = Destination(name=slug, slug=slug, category_id=self.category.id,
                            province_id=self.province.id, is_active=True)
        self.db.add(place)
        self.db.flush()
        return place

    def request(self, path="/api/favorites", method="GET", account=0):
        async def run():
            messages = []
            parsed = urlsplit(path)
            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}
            async def send(message):
                messages.append(message)
            headers = [] if account is None else [(b"authorization", f"Bearer {self.tokens[account]}".encode())]
            await self.app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": method, "scheme": "http", "path": parsed.path, "raw_path": parsed.path.encode(),
                "query_string": parsed.query.encode(), "headers": headers, "server": ("test", 80),
                "client": ("test", 1234), "root_path": "",
            }, receive, send)
            status = next(m["status"] for m in messages if m["type"] == "http.response.start")
            body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
            return status, json.loads(body) if body else None
        return asyncio.run(run())

    def test_save_read_remove_roundtrip_is_persistent_and_idempotent(self):
        path = f"/api/favorites/{self.place.id}"
        self.assertEqual(self.request(path), (200, {"is_favorite": False}))
        for _ in range(2):
            self.assertEqual(self.request(path, "PUT"), (200, {"is_favorite": True}))
        self.db.expire_all()
        self.assertEqual(self.db.query(Favorite).count(), 1)
        self.assertEqual(self.request(path)[1], {"is_favorite": True})
        status, result = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["slug"], "ha-long")
        self.assertEqual(result["items"][0]["province"]["name"], "Quảng Ninh")
        for _ in range(2):
            self.assertEqual(self.request(path, "DELETE"), (204, None))
        self.assertEqual(self.request()[1]["total"], 0)

    def test_users_cannot_read_or_remove_each_others_favorites(self):
        path = f"/api/favorites/{self.place.id}"
        self.request(path, "PUT")
        self.assertEqual(self.request(account=1)[1]["total"], 0)
        self.assertFalse(self.request(path, account=1)[1]["is_favorite"])
        self.request(path, "DELETE", account=1)
        self.assertTrue(self.request(path)[1]["is_favorite"])
        self.request(path, "PUT", account=1)
        self.assertEqual(self.db.query(Favorite).count(), 2)

    def test_all_routes_require_login_and_reject_locked_accounts(self):
        for path, method in (("/api/favorites", "GET"), (f"/api/favorites/{self.place.id}", "GET"),
                             (f"/api/favorites/{self.place.id}", "PUT"), (f"/api/favorites/{self.place.id}", "DELETE")):
            self.assertEqual(self.request(path, method, account=None)[0], 401)
            self.users[0].is_active = False
            self.db.commit()
            self.assertEqual(self.request(path, method)[0], 401)

    def test_hidden_content_cannot_be_saved_or_read_and_returns_when_restored(self):
        path = f"/api/favorites/{self.place.id}"
        self.request(path, "PUT")
        for entity in (self.place, self.category):
            entity.is_active = False
            self.db.commit()
            self.assertEqual(self.request()[1]["total"], 0)
            for method in ("GET", "PUT"):
                self.assertEqual(self.request(path, method)[0], 404)
            entity.is_active = True
            self.db.commit()
            self.assertEqual(self.request()[1]["total"], 1)
        self.place.is_active = False
        self.db.commit()
        self.assertEqual(self.request(path, "DELETE")[0], 204)

    def test_pagination_latest_first_and_page_clamping_after_remove(self):
        places = [self.add_place(f"place-{i}") for i in range(10)]
        self.db.commit()
        for place in places:
            self.request(f"/api/favorites/{place.id}", "PUT")
        first = self.request("/api/favorites?page_size=3")[1]
        self.assertEqual((first["total"], first["total_pages"]), (10, 4))
        self.assertEqual([p["id"] for p in first["items"]], [p.id for p in places[-3:][::-1]])
        last = self.request("/api/favorites?page=99&page_size=3")[1]
        self.assertEqual(last["page"], 4)
        self.request(f"/api/favorites/{last['items'][0]['id']}", "DELETE")
        self.assertEqual(self.request("/api/favorites?page=4&page_size=3")[1]["page"], 3)

    def test_unknown_destinations_invalid_pages_and_empty_results(self):
        for method in ("GET", "PUT"):
            self.assertEqual(self.request("/api/favorites/99999", method)[0], 404)
        self.assertEqual(self.request("/api/favorites/99999", "DELETE")[0], 204)
        for query in ("page=0", "page_size=49", "page_size=-1"):
            self.assertEqual(self.request(f"/api/favorites?{query}")[0], 422)
        empty = self.request()[1]
        self.assertEqual((empty["items"], empty["total"], empty["page"], empty["total_pages"]), ([], 0, 1, 0))


if __name__ == "__main__":
    unittest.main()
