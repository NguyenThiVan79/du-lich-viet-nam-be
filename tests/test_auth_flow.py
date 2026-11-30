import asyncio
import hashlib
import json
import unittest
import jwt
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
import app.models
from app.models.password_reset_token import PasswordResetToken
from app.models.role import Role
from app.models.user import User
from app.routers import auth, user, statistics
from app.schemas.user import UserRegister
from app.services import auth_service
from app.services.bootstrap import bootstrap_access


class AuthFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool,
                                    connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        secret = "isolated-auth-flow-test-secret-1234567890"
        for module in (auth, auth_service):
            for key, value in (("SECRET_KEY", secret), ("ALGORITHM", "HS256")):
                patcher = patch.object(module, key, value)
                patcher.start()
                self.addCleanup(patcher.stop)
        self.mail = patch.object(auth, "send_password_reset_email").start()
        self.addCleanup(patch.stopall)
        self.admin = UserRegister(full_name="Test Admin", username="admin",
                                  email="admin@example.com", password="AdminPassword123!")
        bootstrap_access(self.db, self.admin)
        self.db.commit()
        self.app = FastAPI()
        self.app.include_router(auth.router, prefix="/api/auth")
        self.app.include_router(user.router, prefix="/api")
        self.app.include_router(statistics.router, prefix="/api")
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.identity = {"full_name": "Test User", "username": "traveler",
                         "email": "traveler@example.com", "password": "OldPassword123!"}

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def request(self, path, method="GET", payload=None, token=None):
        async def run():
            messages = []
            body = json.dumps(payload).encode() if payload is not None else b""
            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}
            async def send(message):
                messages.append(message)
            headers = [(b"content-type", b"application/json")]
            if token:
                headers.append((b"authorization", f"Bearer {token}".encode()))
            await self.app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
                "query_string": b"", "headers": headers, "server": ("test", 80),
                "client": ("test", 1234), "root_path": "",
            }, receive, send)
            status = next(m["status"] for m in messages if m["type"] == "http.response.start")
            content = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
            return status, json.loads(content)
        return asyncio.run(run())

    def register(self):
        status, result = self.request("/api/auth/register", "POST", self.identity)
        self.assertEqual(status, 201, result)
        return result

    def login(self, email=None, password=None):
        status, result = self.request("/api/auth/login", "POST", {
            "email": email or self.identity["email"],
            "password": password or self.identity["password"],
        })
        self.assertEqual(status, 200, result)
        return result["access_token"]

    def forgot(self, email=None):
        return self.request("/api/auth/forgot-password", "POST",
                            {"email": email or self.identity["email"]})

    def reset_token(self):
        return parse_qs(urlparse(self.mail.call_args.args[1]).query)["token"][0]

    def reset(self, token):
        return self.request("/api/auth/reset-password", "POST", {
            "token": token, "new_password": "NewPassword123!", "confirm_password": "NewPassword123!",
        })

    def test_bootstrap_is_idempotent_and_never_resets_existing_admin_password(self):
        existing = self.db.query(User).filter(User.email == self.admin.email).one()
        original_hash = existing.hashed_password
        changed = self.admin.model_copy(update={"password": "DifferentPassword123!"})
        self.assertEqual(bootstrap_access(self.db, changed),
                         {"created_roles": [], "created_admin": False})
        self.db.commit()
        self.assertEqual(self.db.query(Role).count(), 2)
        self.assertEqual(self.db.query(User).count(), 1)
        self.assertEqual(existing.hashed_password, original_hash)

    def test_bootstrap_refuses_promoting_existing_user_and_rolls_back(self):
        self.register()
        with self.assertRaises(ValueError):
            bootstrap_access(self.db, UserRegister(**self.identity))
        self.db.rollback()
        self.assertEqual(self.db.query(User).filter(User.email == self.identity["email"]).one().role_info.name, "user")

    def test_bootstrap_preview_rollback_leaves_no_new_account(self):
        candidate = UserRegister(full_name="Another Admin", username="another",
                                 email="another@example.com", password="AnotherPassword123!")
        self.assertTrue(bootstrap_access(self.db, candidate)["created_admin"])
        self.db.rollback()
        self.assertIsNone(self.db.query(User).filter(User.email == candidate.email).first())

    def test_registration_login_and_permissions(self):
        result = self.register()
        self.assertEqual(result["role"], "user")
        self.assertNotIn("hashed_password", result)
        stored = self.db.query(User).filter(User.id == result["id"]).one()
        self.assertNotEqual(stored.hashed_password, self.identity["password"])
        self.assertEqual(self.request("/api/auth/register", "POST", self.identity)[0], 400)
        token = self.login()
        self.assertEqual(self.request("/api/auth/me", token=token)[1]["id"], result["id"])
        for path in ("/api/admin/users", "/api/admin/statistics"):
            self.assertEqual(self.request(path)[0], 401)
            self.assertEqual(self.request(path, token=token)[0], 403)
            admin_token = self.login(self.admin.email, self.admin.password)
            self.assertEqual(self.request(path, token=admin_token)[0], 200)
        self.assertEqual(self.request("/api/auth/login", "POST", {
            "email": self.identity["email"], "password": "WrongPassword!"})[0], 401)

    def test_password_recovery_roundtrip_revokes_old_sessions_and_single_use_link(self):
        self.register()
        old_session = self.login()
        self.assertEqual(self.forgot()[0], 200)
        raw = self.reset_token()
        record = self.db.query(PasswordResetToken).one()
        self.assertEqual(record.token_hash, hashlib.sha256(raw.encode()).hexdigest())
        self.assertNotEqual(record.token_hash, raw)
        self.assertEqual(self.reset(raw)[0], 200)
        self.assertEqual(self.reset(raw)[0], 400)
        self.assertEqual(self.request("/api/auth/me", token=old_session)[0], 401)
        self.assertEqual(self.request("/api/auth/login", "POST", {
            "email": self.identity["email"], "password": self.identity["password"]})[0], 401)
        new_session = self.login(password="NewPassword123!")
        self.assertEqual(self.request("/api/auth/me", token=new_session)[0], 200)

    def test_recovery_unknown_email_expired_replaced_and_invalid_tokens(self):
        self.register()
        self.assertEqual(self.forgot("unknown@example.com")[0], 200)
        self.mail.assert_not_called()
        first_response = self.forgot()
        old = self.reset_token()
        self.assertEqual(first_response, self.forgot("unknown@example.com"))
        self.forgot()
        current = self.reset_token()
        self.assertEqual(self.reset(old)[0], 400)
        self.assertEqual(self.reset("invalid-token-01234567890123456789")[0], 400)
        record = self.db.query(PasswordResetToken).filter(
            PasswordResetToken.token_hash == hashlib.sha256(current.encode()).hexdigest()).one()
        record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.db.commit()
        self.assertEqual(self.reset(current)[0], 400)

    def test_locked_account_cannot_login_use_session_or_reset_password(self):
        account = self.register()
        token = self.login()
        self.forgot()
        raw = self.reset_token()
        admin_token = self.login(self.admin.email, self.admin.password)
        self.assertEqual(self.request(f"/api/admin/users/{account['id']}/status", "PATCH",
                                      {"is_active": False}, admin_token)[0], 200)
        self.assertEqual(self.request("/api/auth/me", token=token)[0], 401)
        self.assertEqual(self.request("/api/auth/login", "POST", {
            "email": self.identity["email"], "password": self.identity["password"]})[0], 403)
        self.assertEqual(self.reset(raw)[0], 400)
        self.mail.reset_mock()
        self.assertEqual(self.forgot()[0], 200)
        self.mail.assert_not_called()

    def test_expired_session_and_admin_self_lock_are_rejected(self):
        self.register()
        expired = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
                             auth_service.SECRET_KEY, algorithm="HS256")
        self.assertEqual(self.request("/api/auth/me", token=expired)[0], 401)
        admin_token = self.login(self.admin.email, self.admin.password)
        admin_id = self.request("/api/auth/me", token=admin_token)[1]["id"]
        self.assertEqual(self.request(f"/api/admin/users/{admin_id}/status", "PATCH",
                                      {"is_active": False}, admin_token)[0], 400)

    def test_reset_confirmation_and_email_failure(self):
        self.register()
        with patch.object(auth.traceback, "print_exc"):
            self.mail.side_effect = RuntimeError("Simulated SMTP failure")
            self.assertEqual(self.forgot(), self.forgot("unknown@example.com"))
        self.mail.side_effect = None
        self.forgot()
        raw = self.reset_token()
        self.assertEqual(self.request("/api/auth/reset-password", "POST", {
            "token": raw, "new_password": "NewPassword123!", "confirm_password": "MismatchPassword!",
        })[0], 422)
        self.assertEqual(self.reset(raw)[0], 200)

    def test_change_password_without_email_revokes_all_sessions_and_reset_links(self):
        self.register()
        first = self.login()
        second = self.login()
        reset = PasswordResetToken(user_id=self.db.query(User).filter(User.email == self.identity["email"]).one().id,
                                   token_hash=hashlib.sha256(b"pending-reset-token-1234567890").hexdigest(),
                                   expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
        self.db.add(reset)
        self.db.commit()
        status, result = self.request("/api/auth/change-password", "POST", {
            "current_password": self.identity["password"],
            "new_password": "ChangedPassword123!", "confirm_password": "ChangedPassword123!",
        }, first)
        self.assertEqual(status, 200, result)
        self.assertEqual(set(result), {"message"})
        self.mail.assert_not_called()
        for token in (first, second):
            self.assertEqual(self.request("/api/auth/me", token=token)[0], 401)
        self.assertEqual(self.request("/api/auth/login", "POST", {
            "email": self.identity["email"], "password": self.identity["password"],
        })[0], 401)
        new_token = self.login(password="ChangedPassword123!")
        self.assertEqual(self.request("/api/auth/me", token=new_token)[0], 200)
        self.db.refresh(reset)
        self.assertIsNotNone(reset.used_at)
        self.assertEqual(self.reset("pending-reset-token-1234567890")[0], 400)

    def test_change_password_wrong_current_password_keeps_session_and_password(self):
        self.register()
        token = self.login()
        status, result = self.request("/api/auth/change-password", "POST", {
            "current_password": "IncorrectPassword!", "new_password": "ChangedPassword123!",
            "confirm_password": "ChangedPassword123!",
        }, token)
        self.assertEqual(status, 400)
        self.assertIn("hiện tại", result["detail"])
        self.assertEqual(self.request("/api/auth/me", token=token)[0], 200)
        self.login()
        self.mail.assert_not_called()

    def test_change_password_validation_forbids_short_mismatch_reuse_and_other_account(self):
        self.register()
        token = self.login()
        valid = {"current_password": self.identity["password"], "new_password": "ChangedPassword123!",
                 "confirm_password": "ChangedPassword123!"}
        for changes in ({"new_password": "short", "confirm_password": "short"},
                        {"new_password": "x" * 129, "confirm_password": "x" * 129},
                        {"confirm_password": "Mismatch123!"}, {"current_password": ""},
                        {"new_password": self.identity["password"], "confirm_password": self.identity["password"]},
                        {"user_id": 1}, {"email": self.admin.email}):
            self.assertEqual(self.request("/api/auth/change-password", "POST", valid | changes, token)[0], 422)
        self.assertEqual(self.request("/api/auth/me", token=token)[0], 200)
        self.mail.assert_not_called()

    def test_change_password_requires_active_login_and_supports_admin(self):
        payload = {"current_password": self.admin.password, "new_password": "ChangedAdmin123!",
                   "confirm_password": "ChangedAdmin123!"}
        self.assertEqual(self.request("/api/auth/change-password", "POST", payload)[0], 401)
        admin_token = self.login(self.admin.email, self.admin.password)
        self.assertEqual(self.request("/api/auth/change-password", "POST", payload, admin_token)[0], 200)
        new_token = self.login(self.admin.email, "ChangedAdmin123!")
        self.assertEqual(self.request("/api/auth/me", token=new_token)[1]["role"], "admin")
        self.register()
        user_token = self.login()
        account = self.db.query(User).filter(User.email == self.identity["email"]).one()
        account.is_active = False
        self.db.commit()
        self.assertEqual(self.request("/api/auth/change-password", "POST", payload, user_token)[0], 401)
        self.mail.assert_not_called()

    def test_change_password_preserves_password_whitespace(self):
        self.identity["password"] = "  OldPassword123!  "
        self.register()
        token = self.login()
        password = "  ChangedPassword123!  "
        self.assertEqual(self.request("/api/auth/change-password", "POST", {
            "current_password": self.identity["password"], "new_password": password,
            "confirm_password": password,
        }, token)[0], 200)
        self.login(password=password)
        self.assertEqual(self.request("/api/auth/login", "POST", {
            "email": self.identity["email"], "password": password.strip(),
        })[0], 401)

    def test_change_password_database_failure_rolls_back_password_and_reset_links(self):
        from sqlalchemy.exc import SQLAlchemyError
        self.register()
        token = self.login()
        account = self.db.query(User).filter(User.email == self.identity["email"]).one()
        record = PasswordResetToken(user_id=account.id, token_hash="pending-hash",
                                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=30))
        self.db.add(record)
        self.db.commit()
        with patch.object(self.db, "commit", side_effect=SQLAlchemyError("Simulated commit failure")):
            status, _ = self.request("/api/auth/change-password", "POST", {
                "current_password": self.identity["password"], "new_password": "ChangedPassword123!",
                "confirm_password": "ChangedPassword123!",
            }, token)
        self.assertEqual(status, 500)
        self.db.refresh(record)
        self.assertIsNone(record.used_at)
        self.assertEqual(self.request("/api/auth/me", token=token)[0], 200)
        self.login()


if __name__ == "__main__":
    unittest.main()
