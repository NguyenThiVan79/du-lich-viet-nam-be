import asyncio
import json
import unittest
from unittest.mock import Mock, patch

import jwt
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
import app.models
from app.models.category import Category
from app.models.destination import Destination
from app.models.province import Province
from app.routers import auth
from app.routers import category as category_router, destination as destination_router
from app.routers.category import create_category, delete_category, update_category, get_category_detail
from app.routers.destination import create_destination, get_destinations, get_destination_detail, update_destination
from app.schemas.category import CategoryCreate, CategoryUpdate, CategoryDetailResponse
from app.schemas.destination import DestinationCreate, DestinationUpdate


class ContentManagementTests(unittest.TestCase):
    def setUp(self):
        # All writes in this suite are isolated in an in-memory SQLite database.
        self.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.admin = Mock()
        self.category = create_category(
            CategoryCreate(name=" Biển ", slug=" bien "), self.db, self.admin,
        )
        self.province = Province(name="Quảng Ninh", slug="quang-ninh")
        self.db.add(self.province)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_destination(self, slug="ha-long"):
        return create_destination(DestinationCreate(
            category_id=self.category.id, province_id=self.province.id,
            name=" Hạ Long ", slug=slug,
        ), self.db, self.admin)

    def test_normalized_content_is_persisted(self):
        destination = self.add_destination()
        self.assertEqual(self.category.name, "Biển")
        self.assertEqual(destination.name, "Hạ Long")
        self.assertEqual(get_destinations(self.db)[0]["slug"], "ha-long")

    def test_category_detail_returns_metadata_and_destination_links(self):
        self.add_destination()
        detail = CategoryDetailResponse.model_validate(get_category_detail("bien", self.db))
        self.assertEqual(detail.name, "Biển")
        self.assertEqual(detail.slug, "bien")
        self.assertEqual(len(detail.destinations), 1)
        self.assertEqual(detail.destinations[0].slug, "ha-long")
        self.assertEqual(detail.destinations[0].category.slug, "bien")
        self.assertEqual(detail.destinations[0].province.slug, "quang-ninh")
        self.assertNotIn("is_active", detail.model_dump())

    def test_category_detail_excludes_hidden_and_other_category_destinations(self):
        visible = self.add_destination()
        hidden = self.add_destination("hidden-place")
        update_destination(hidden.id, DestinationUpdate(is_active=False), self.db, self.admin)
        other = create_category(CategoryCreate(name="Núi", slug="nui"), self.db, self.admin)
        create_destination(DestinationCreate(
            category_id=other.id, province_id=self.province.id,
            name="Núi khác", slug="other-mountain",
        ), self.db, self.admin)
        detail = get_category_detail("bien", self.db)
        self.assertEqual([place.id for place in detail["destinations"]], [visible.id])

    def test_category_detail_allows_empty_active_category(self):
        detail = get_category_detail("bien", self.db)
        self.assertEqual(detail["destinations"], [])
        self.assertEqual(detail["name"], "Biển")

    def test_category_detail_prioritizes_featured_places(self):
        self.add_destination("normal-place")
        featured = self.add_destination("featured-place")
        update_destination(featured.id, DestinationUpdate(is_featured=True), self.db, self.admin)
        self.assertEqual(get_category_detail("bien", self.db)["destinations"][0].id, featured.id)

    def test_hidden_and_unknown_categories_return_404(self):
        self.add_destination()
        delete_category(self.category.id, self.db, self.admin)
        for slug in ("bien", "unknown-category"):
            with self.subTest(slug=slug), self.assertRaises(HTTPException) as error:
                get_category_detail(slug, self.db)
            self.assertEqual(error.exception.status_code, 404)

    def test_hiding_category_hides_public_destinations_without_changing_their_state(self):
        destination = self.add_destination()
        delete_category(self.category.id, self.db, self.admin)
        self.assertEqual(get_destinations(self.db), [])
        self.assertTrue(destination.is_active)
        update_category(self.category.id, CategoryUpdate(is_active=True), self.db, self.admin)
        self.assertEqual(len(get_destinations(self.db)), 1)

    def test_detail_returns_existing_fields_and_rejects_hidden_or_missing_places(self):
        destination = self.add_destination()
        destination.content = "Nội dung chi tiết\nDòng thứ hai"
        self.db.commit()
        detail = get_destination_detail("ha-long", self.db)
        self.assertEqual(detail.content, destination.content)
        for slug in ("missing",):
            with self.assertRaises(HTTPException) as error:
                get_destination_detail(slug, self.db)
            self.assertEqual(error.exception.status_code, 404)
        delete_category(self.category.id, self.db, self.admin)
        with self.assertRaises(HTTPException) as error:
            get_destination_detail("ha-long", self.db)
        self.assertEqual(error.exception.status_code, 404)
        update_category(self.category.id, CategoryUpdate(is_active=True), self.db, self.admin)
        update_destination(destination.id, DestinationUpdate(is_active=False), self.db, self.admin)
        with self.assertRaises(HTTPException) as error:
            get_destination_detail("ha-long", self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_public_http_response_and_validation_without_starting_main(self):
        self.add_destination()
        app = FastAPI()
        app.include_router(destination_router.router, prefix="/api")
        app.include_router(category_router.router, prefix="/api")
        app.include_router(auth.router, prefix="/api/auth")
        app.dependency_overrides[get_db] = lambda: self.db

        async def request(path, method="GET", payload=None):
            messages = []
            body = json.dumps(payload).encode() if payload is not None else b""
            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}
            async def send(message):
                messages.append(message)
            await app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
                "query_string": b"", "headers": [(b"content-type", b"application/json")],
                "server": ("test", 80), "client": ("test", 1234), "root_path": "",
            }, receive, send)
            status = next(m["status"] for m in messages if m["type"] == "http.response.start")
            content = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
            return status, json.loads(content)

        status, detail = asyncio.run(request("/api/destinations/ha-long"))
        self.assertEqual(status, 200)
        self.assertEqual(detail["category"]["name"], "Biển")
        self.assertEqual(detail["province"]["name"], "Quảng Ninh")
        self.assertNotIn("is_active", detail)
        self.assertEqual(detail["category"]["slug"], "bien")
        status, category = asyncio.run(request("/api/categories/bien"))
        self.assertEqual(status, 200)
        self.assertEqual(category["name"], "Biển")
        self.assertEqual(category["destinations"][0]["slug"], "ha-long")
        self.assertNotIn("is_active", category)
        self.assertEqual(asyncio.run(request("/api/categories/missing"))[0], 404)
        self.assertEqual(asyncio.run(request("/api/destinations/missing"))[0], 404)
        self.assertEqual(asyncio.run(request("/api/admin/destinations"))[0], 401)
        invalid = {"full_name": " ", "username": "abc", "email": "bad", "password": "short"}
        status, response = asyncio.run(request("/api/auth/register", "POST", invalid))
        self.assertEqual(status, 422)
        self.assertIsInstance(response["detail"], list)
        delete_category(self.category.id, self.db, self.admin)
        self.assertEqual(asyncio.run(request("/api/categories/bien"))[0], 404)

    def test_restoring_category_does_not_restore_individually_hidden_destinations(self):
        destination = self.add_destination()
        update_destination(destination.id, DestinationUpdate(is_active=False), self.db, self.admin)
        delete_category(self.category.id, self.db, self.admin)
        update_category(self.category.id, CategoryUpdate(is_active=True), self.db, self.admin)
        self.assertEqual(get_destinations(self.db), [])

    def test_duplicate_slugs_are_rejected(self):
        self.add_destination()
        with self.assertRaises(HTTPException) as error:
            self.add_destination()
        self.assertEqual(error.exception.status_code, 400)
        with self.assertRaises(HTTPException):
            create_category(CategoryCreate(name="Other", slug="bien"), self.db, self.admin)
        self.assertEqual(self.db.query(Destination).count(), 1)
        self.assertEqual(self.db.query(Category).count(), 1)

    def test_invalid_relationship_does_not_update_destination(self):
        destination = self.add_destination()
        with self.assertRaises(HTTPException) as error:
            update_destination(destination.id, DestinationUpdate(category_id=999), self.db, self.admin)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(destination.category_id, self.category.id)

    def test_partial_updates_allow_omission_but_reject_explicit_null(self):
        self.assertEqual(CategoryUpdate().model_dump(exclude_unset=True), {})
        self.assertEqual(DestinationUpdate().model_dump(exclude_unset=True), {})
        for schema, fields in (
            (CategoryUpdate, ("name", "slug", "is_active")),
            (DestinationUpdate, ("name", "slug", "category_id", "province_id", "is_active", "is_featured")),
        ):
            for field in fields:
                with self.subTest(schema=schema.__name__, field=field), self.assertRaises(ValidationError):
                    schema(**{field: None})

    def test_blank_names_and_invalid_slugs_are_rejected(self):
        for payload in (
            {"name": "   ", "slug": "valid"},
            {"name": "Valid", "slug": "   "},
            {"name": "Valid", "slug": "Bad Slug"},
            {"name": "Valid", "slug": "../path"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                CategoryCreate(**payload)

    def test_image_validation_allows_clear_and_http_urls(self):
        self.assertIsNone(CategoryUpdate(image="   ").image)
        self.assertIsNone(CategoryUpdate(image=None).image)
        self.assertEqual(CategoryUpdate(image=" https://example.com/a.jpg ").image, "https://example.com/a.jpg")
        for image in ("javascript:alert(1)", "file:///private", "https://", "not-a-url"):
            with self.subTest(image=image), self.assertRaises(ValidationError):
                CategoryUpdate(image=image)

    def test_malformed_signed_subject_returns_401_without_querying_database(self):
        secret = "test-secret-for-validation-only-123456789"
        db = Mock()
        with patch.object(auth, "SECRET_KEY", secret), patch.object(auth, "ALGORITHM", "HS256"):
            for subject in ("not-a-number", "0", "-1"):
                token = jwt.encode({"sub": subject}, secret, algorithm="HS256")
                credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
                with self.subTest(subject=subject), self.assertRaises(HTTPException) as error:
                    auth.get_current_user(credentials, db)
                self.assertEqual(error.exception.status_code, 401)
        db.query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
