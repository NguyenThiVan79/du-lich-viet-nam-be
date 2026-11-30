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
from app.models.province import Province
from app.models.review import Review
from app.models.role import Role
from app.models.user import User
from app.routers import auth, review, user, category, destination
from app.services import auth_service


class ReviewProfileTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool,
                                    connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        for module in (auth, auth_service):
            patcher = patch.object(module, "SECRET_KEY", "reviews-profile-test-secret-1234567890")
            patcher.start()
            self.addCleanup(patcher.stop)
        role = Role(name="user")
        admin_role = Role(name="admin")
        self.category = Category(name="Biển", slug="bien", is_active=True)
        province = Province(name="Quảng Ninh", slug="quang-ninh")
        self.db.add_all([role, admin_role, self.category, province])
        self.db.flush()
        self.users = [User(full_name=f"User {i}", username=f"user{i}", email=f"user{i}@example.com",
                           hashed_password="fixture-password-hash", role_id=assigned.id, is_active=True)
                      for i, assigned in enumerate((role, role, admin_role))]
        self.place = Destination(name="Hạ Long", slug="ha-long", category_id=self.category.id,
                                 province_id=province.id, is_active=True)
        self.db.add_all([*self.users, self.place])
        self.db.commit()
        self.tokens = [auth_service.create_access_token({
            "sub": str(u.id), "pwd": auth_service.password_fingerprint(u.hashed_password),
        }) for u in self.users]
        self.path = f"/api/destinations/{self.place.id}/reviews"
        self.app = FastAPI()
        for router in (auth.router, review.router, user.router, category.router, destination.router):
            self.app.include_router(router, prefix="/api/auth" if router is auth.router else "/api")
        self.app.dependency_overrides[get_db] = lambda: self.db

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def request(self, path, method="GET", payload=None, account=0):
        async def run():
            messages = []
            parsed = urlsplit(path)
            body = json.dumps(payload).encode() if payload is not None else b""
            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}
            async def send(message):
                messages.append(message)
            headers = [(b"content-type", b"application/json")]
            if account is not None:
                headers.append((b"authorization", f"Bearer {self.tokens[account]}".encode()))
            await self.app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": method, "scheme": "http", "path": parsed.path, "raw_path": parsed.path.encode(),
                "query_string": parsed.query.encode(), "headers": headers, "server": ("test", 80),
                "client": ("test", 1234), "root_path": "",
            }, receive, send)
            status = next(m["status"] for m in messages if m["type"] == "http.response.start")
            content = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
            return status, json.loads(content) if content else None
        return asyncio.run(run())

    def save(self, rating=5, comment=" Rất đẹp! ", account=0):
        status, result = self.request(self.path + "/me", "PUT", {"rating": rating, "comment": comment}, account)
        self.assertEqual(status, 200, result)
        return result

    def test_public_reviews_create_update_and_delete_roundtrip(self):
        self.assertEqual(self.request(self.path + "/me"), (200, None))
        empty = self.request(self.path, account=None)[1]
        self.assertEqual((empty["total"], empty["average_rating"]), (0, None))
        first = self.save()
        self.assertEqual(first["comment"], "Rất đẹp!")
        second = self.save(3, "Đã cập nhật")
        self.assertEqual(first["id"], second["id"])
        self.db.expire_all()
        self.assertEqual(self.db.query(Review).count(), 1)
        result = self.request(self.path, account=None)[1]
        self.assertEqual((result["total"], result["average_rating"]), (1, 3))
        self.assertEqual(result["items"][0]["author_name"], "User 0")
        for private in ("email", "user_id", "hashed_password", "is_active"):
            self.assertNotIn(private, result["items"][0])
        for _ in range(2):
            self.assertEqual(self.request(self.path + "/me", "DELETE"), (204, None))
        self.assertEqual(self.request(self.path)[1]["total"], 0)

    def test_each_account_can_only_update_or_delete_its_own_review(self):
        first = self.save(5)
        self.assertEqual(self.request(self.path + "/me", account=1), (200, None))
        self.request(self.path + "/me", "DELETE", account=1)
        self.assertEqual(self.request(self.path + "/me")[1]["id"], first["id"])
        self.save(1, account=1)
        self.save(3, account=2)
        result = self.request(self.path)[1]
        self.assertEqual((result["total"], result["average_rating"]), (3, 3))
        self.assertEqual(self.request(self.path + "/me")[1]["rating"], 5)

    def test_moderation_excludes_hidden_review_from_average_and_edit_preserves_hidden_state(self):
        first = self.save(5)
        self.save(1, account=1)
        path = f"/api/admin/reviews/{first['id']}/status"
        self.assertEqual(self.request(path, "PATCH", {"is_active": False})[0], 403)
        self.assertEqual(self.request(path, "PATCH", {"is_active": False}, account=2)[0], 200)
        result = self.request(self.path, account=None)[1]
        self.assertEqual((result["total"], result["average_rating"]), (1, 1))
        self.assertFalse(self.request(self.path + "/me")[1]["is_active"])
        self.assertFalse(self.save(4)["is_active"])
        self.assertEqual(self.request(self.path)[1]["total"], 1)
        hidden = self.request("/api/admin/reviews?is_active=false", account=2)[1]
        self.assertEqual(hidden["total"], 1)
        self.assertEqual(hidden["items"][0]["destination_name"], "Hạ Long")
        self.request(path, "PATCH", {"is_active": True}, account=2)
        self.assertEqual(self.request(self.path)[1]["average_rating"], 2.5)
        self.assertEqual(self.request("/api/admin/reviews/99999/status", "PATCH", {"is_active": False}, account=2)[0], 404)

    def test_rating_comment_validation_and_mass_assignment(self):
        for value in (0, 6, 2.5, True, "5", None):
            self.assertEqual(self.request(self.path + "/me", "PUT", {"rating": value})[0], 422)
        for payload in ({"rating": 5, "comment": "x" * 2001}, {"rating": 5, "user_id": self.users[1].id},
                        {"rating": 5, "is_active": True}, {"comment": "missing rating"}):
            self.assertEqual(self.request(self.path + "/me", "PUT", payload)[0], 422)
        self.assertIsNone(self.save(comment="  ")["comment"])
        self.assertEqual(self.save(comment="<script>alert(1)</script>")["comment"], "<script>alert(1)</script>")

    def test_authentication_locked_accounts_and_admin_authorization(self):
        for method in ("GET", "PUT", "DELETE"):
            self.assertEqual(self.request(self.path + "/me", method, {"rating": 5} if method == "PUT" else None, account=None)[0], 401)
        self.assertEqual(self.request("/api/admin/reviews", account=None)[0], 401)
        self.assertEqual(self.request("/api/admin/reviews")[0], 403)
        self.users[0].is_active = False
        self.db.commit()
        self.assertEqual(self.request(self.path + "/me", "PUT", {"rating": 5})[0], 401)
        self.assertEqual(self.request("/api/users/me", "PATCH", {"full_name": "Changed"})[0], 401)

    def test_hidden_or_missing_destinations_are_not_readable_or_reviewable(self):
        self.save()
        for entity in (self.place, self.category):
            entity.is_active = False
            self.db.commit()
            self.assertEqual(self.request(self.path)[0], 404)
            self.assertEqual(self.request(self.path + "/me")[0], 404)
            self.assertEqual(self.request(self.path + "/me", "PUT", {"rating": 3})[0], 404)
            entity.is_active = True
            self.db.commit()
        self.assertEqual(self.request("/api/destinations/99999/reviews")[0], 404)
        self.place.is_active = False
        self.db.commit()
        self.assertEqual(self.request(self.path + "/me", "DELETE")[0], 204)

    def test_public_and_admin_pagination_and_validation(self):
        for account in range(3):
            self.save(account=account)
        for path, account in ((self.path, None), ("/api/admin/reviews", 2)):
            result = self.request(path + "?page=99&page_size=2", account=account)[1]
            self.assertEqual((result["total"], result["page"], result["total_pages"], len(result["items"])), (3, 2, 2, 1))
            for query in ("page=0", "page_size=49"):
                self.assertEqual(self.request(path + "?" + query, account=account)[0], 422)

    def test_profile_partial_update_normalizes_and_persists_and_token_still_works(self):
        self.save()
        status, changed = self.request("/api/users/me", "PATCH", {"full_name": "  Nguyễn An  ", "username": "  traveler  "})
        self.assertEqual(status, 200)
        self.assertEqual((changed["full_name"], changed["username"], changed["email"], changed["role"]),
                         ("Nguyễn An", "traveler", "user0@example.com", "user"))
        self.db.expire_all()
        self.assertEqual(self.request("/api/auth/me")[1]["full_name"], "Nguyễn An")
        self.assertEqual(self.request(self.path)[1]["items"][0]["author_name"], "Nguyễn An")
        self.assertEqual(self.request("/api/users/me", "PATCH", {"full_name": "Another Name"})[1]["username"], "traveler")
        self.assertEqual(self.request("/api/users/me", "PATCH", {"username": "traveler"})[0], 200)
        self.assertEqual(self.users[1].full_name, "User 1")
        self.assertNotIn("hashed_password", changed)

    def test_profile_conflict_does_not_partially_update(self):
        status, result = self.request("/api/users/me", "PATCH", {"full_name": "Changed Name", "username": "user1"})
        self.assertEqual(status, 409)
        self.assertEqual(self.users[0].full_name, "User 0")
        self.assertEqual(self.request("/api/auth/me")[1]["username"], "user0")

    def test_profile_validation_forbids_privilege_email_password_or_identity_changes(self):
        for payload in ({"full_name": " "}, {"username": "ab"}, {"username": None}, {"full_name": None},
                        {"full_name": "x" * 101}, {"username": "x" * 51}, {"role_id": 2}, {"role": "admin"},
                        {"email": "new@example.com"}, {"password": "new-password"}, {"id": self.users[1].id}):
            self.assertEqual(self.request("/api/users/me", "PATCH", payload)[0], 422, payload)
        self.assertEqual(self.request("/api/users/me", "PATCH", {"full_name": "Someone"}, account=None)[0], 401)
        self.assertEqual(self.request("/api/users/me", "PATCH", {"full_name": "Admin Name"}, account=2)[1]["role"], "admin")

    def test_admin_lists_paginate_with_global_totals_stable_order_and_clamped_pages(self):
        for index in range(12):
            self.db.add(Category(name=f"Category {index}", slug=f"category-{index}", is_active=True))
            self.db.add(Destination(name=f"Place {index}", slug=f"place-{index}",
                                    category_id=self.category.id, province_id=self.place.province_id, is_active=True))
            self.db.add(User(full_name=f"Guest {index}", username=f"guest{index}", email=f"guest{index}@example.com",
                             hashed_password="fixture-hash", role_id=self.users[0].role_id, is_active=True))
        self.db.commit()
        for path, total in (("/api/admin/categories", 13), ("/api/admin/destinations", 13), ("/api/admin/users", 15)):
            status, first = self.request(path + "?page_size=5", account=2)
            self.assertEqual(status, 200)
            self.assertEqual((first["total"], first["page"], first["page_size"], first["total_pages"]), (total, 1, 5, 3))
            self.assertEqual(len(first["items"]), 5)
            second = self.request(path + "?page=2&page_size=5", account=2)[1]
            ids = [row["id"] for row in first["items"] + second["items"]]
            self.assertEqual(ids, sorted(ids, reverse=True))
            self.assertEqual(len(set(ids)), 10)
            last = self.request(path + "?page=99&page_size=5", account=2)[1]
            self.assertEqual(last["page"], 3)
            self.assertEqual(len(last["items"]), total - 10)
            if path.endswith("users"):
                for item in first["items"]:
                    self.assertNotIn("hashed_password", item)
                    self.assertEqual(item["role"], "user")

    def test_admin_search_and_filters_apply_before_pagination_and_keep_hidden_content_manageable(self):
        self.category.is_active = False
        self.place.is_active = False
        self.place.is_featured = True
        self.users[0].is_active = False
        self.db.commit()
        for path, query in (("/api/admin/categories", "search=bien&is_active=false"),
                            ("/api/admin/destinations", f"search=ha-long&is_active=false&is_featured=true&category_id={self.category.id}&province_id={self.place.province_id}"),
                            ("/api/admin/users", "search=USER0&is_active=false&role=user")):
            status, result = self.request(path + "?page=9&page_size=1&" + query, account=2)
            self.assertEqual(status, 200)
            self.assertEqual((result["total"], result["page"], len(result["items"])), (1, 1, 1))
            self.assertFalse(result["items"][0]["is_active"])
        admins = self.request("/api/admin/users?role=admin", account=2)[1]
        self.assertEqual(admins["total"], 1)
        self.assertEqual(admins["items"][0]["id"], self.users[2].id)

    def test_admin_empty_results_wildcards_and_pagination_validation(self):
        for path in ("/api/admin/categories", "/api/admin/destinations", "/api/admin/users"):
            for keyword in ("missing-record", "%25", "_"):
                status, empty = self.request(path + "?page=99&search=" + keyword, account=2)
                self.assertEqual(status, 200)
                self.assertEqual((empty["items"], empty["total"], empty["page"], empty["total_pages"]), ([], 0, 1, 0))
            for query in ("page=0", "page=-1", "page=1000001", "page_size=0", "page_size=101", "page=no", "is_active=unknown", "search=" + "x" * 201):
                self.assertEqual(self.request(path + "?" + query, account=2)[0], 422, query)
        self.assertEqual(self.request("/api/admin/users?role=owner", account=2)[0], 422)
        self.assertEqual(self.request("/api/admin/destinations?category_id=0", account=2)[0], 422)

    def test_admin_list_and_category_options_require_admin_and_options_are_not_paginated(self):
        self.db.add_all([Category(name=f"Option {index}", slug=f"option-{index}", is_active=False) for index in range(15)])
        self.db.commit()
        for path in ("/api/admin/categories", "/api/admin/destinations", "/api/admin/users", "/api/admin/category-options"):
            self.assertEqual(self.request(path, account=None)[0], 401)
            self.assertEqual(self.request(path)[0], 403)
        page = self.request("/api/admin/categories", account=2)[1]
        options = self.request("/api/admin/category-options", account=2)[1]
        self.assertEqual(len(page["items"]), 10)
        self.assertEqual(page["total"], 16)
        self.assertEqual(len(options), 16)
        self.assertTrue(any(not option["is_active"] for option in options))
        self.assertEqual(set(options[0]), {"id", "name", "is_active"})

    def test_admin_filtered_last_page_clamps_after_restoring_category(self):
        rows = [Category(name=f"Hidden {index}", slug=f"hidden-{index}", is_active=False) for index in range(3)]
        self.db.add_all(rows)
        self.db.commit()
        path = "/api/admin/categories?is_active=false&page=3&page_size=1"
        last = self.request(path, account=2)[1]
        self.assertEqual(last["page"], 3)
        status, _ = self.request(f"/api/admin/categories/{last['items'][0]['id']}", "PUT", {"is_active": True}, account=2)
        self.assertEqual(status, 200)
        result = self.request(path, account=2)[1]
        self.assertEqual((result["total"], result["page"], result["total_pages"]), (2, 2, 2))


if __name__ == "__main__":
    unittest.main()
