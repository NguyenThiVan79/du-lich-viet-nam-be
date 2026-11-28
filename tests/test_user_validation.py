import unittest

from pydantic import ValidationError

from app.schemas.user import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    UserLogin,
    UserRegister,
)


class UserValidationTests(unittest.TestCase):
    def setUp(self):
        self.valid_data = {
            "full_name": "Nguyễn Văn An",
            "username": "nguyenvanan",
            "email": "an@example.com",
            "password": "Example123",
        }

    def test_registration_trims_identity_but_preserves_password(self):
        data = self.valid_data | {
            "full_name": "  Nguyễn Văn An  ",
            "username": "  nguyenvanan  ",
            "email": "  an@example.com  ",
            "password": "  Example123  ",
        }
        user = UserRegister(**data)
        self.assertEqual(user.full_name, "Nguyễn Văn An")
        self.assertEqual(user.username, "nguyenvanan")
        self.assertEqual(user.email, "an@example.com")
        self.assertEqual(user.password, data["password"])

    def test_whitespace_only_identity_fields_are_rejected(self):
        for field in ("full_name", "username", "email"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                UserRegister(**(self.valid_data | {field: "   "}))

    def test_length_limits_are_checked_after_trimming(self):
        for field, minimum, maximum in (
            ("full_name", 2, 100), ("username", 3, 50), ("password", 8, 128),
        ):
            for length in (minimum, maximum):
                with self.subTest(field=field, valid_length=length):
                    UserRegister(**(self.valid_data | {field: "a" * length}))
            for length in (minimum - 1, maximum + 1):
                with self.subTest(field=field, invalid_length=length):
                    with self.assertRaises(ValidationError):
                        UserRegister(**(self.valid_data | {field: "a" * length}))
        with self.assertRaises(ValidationError):
            UserRegister(**(self.valid_data | {"full_name": " A "}))
        with self.assertRaises(ValidationError):
            UserRegister(**(self.valid_data | {"username": " ab "}))

    def test_non_string_identity_values_are_validation_errors(self):
        for field in ("full_name", "username", "email"):
            for value in (None, 1, [], {}):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValidationError):
                        UserRegister(**(self.valid_data | {field: value}))

    def test_email_limits_match_database_for_all_auth_requests(self):
        email_150 = "a" * 10 + "@" + "b" * 63 + "." + "c" * 63 + "." + "d" * 7 + ".com"
        email_151 = email_150.replace("ddddddd.com", "dddddddd.com")
        self.assertEqual(len(email_150), 150)
        self.assertEqual(len(email_151), 151)
        for schema in (UserRegister, UserLogin, ForgotPasswordRequest):
            with self.subTest(schema=schema.__name__):
                schema(**(self.valid_data | {"email": email_150}))
                with self.assertRaises(ValidationError):
                    schema(**(self.valid_data | {"email": email_151}))

    def test_login_and_forgot_password_normalize_email(self):
        login = UserLogin(email="  an@example.com  ", password="  password  ")
        forgot = ForgotPasswordRequest(email="  an@example.com  ")
        self.assertEqual(login.email, "an@example.com")
        self.assertEqual(forgot.email, "an@example.com")
        self.assertEqual(login.password, "  password  ")

    def test_invalid_email_is_rejected(self):
        for schema in (UserRegister, UserLogin, ForgotPasswordRequest):
            with self.subTest(schema=schema.__name__), self.assertRaises(ValidationError):
                schema(**(self.valid_data | {"email": "not-an-email"}))

    def test_reset_password_keeps_password_whitespace_and_checks_confirmation(self):
        password = "  Example123  "
        request = ResetPasswordRequest(
            token="t" * 32, new_password=password, confirm_password=password,
        )
        self.assertEqual(request.new_password, password)
        with self.assertRaises(ValidationError):
            ResetPasswordRequest(
                token="t" * 32, new_password=password, confirm_password=password.strip(),
            )


if __name__ == "__main__":
    unittest.main()
