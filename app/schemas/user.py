
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, ConfigDict, AliasPath, BeforeValidator
from pydantic import model_validator, field_validator


def strip_identity_whitespace(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


TrimmedText = Annotated[str, BeforeValidator(strip_identity_whitespace)]
InputEmail = Annotated[EmailStr, BeforeValidator(strip_identity_whitespace)]


class UserRegister(BaseModel):
    full_name: TrimmedText = Field(min_length=2, max_length=100)
    username: TrimmedText = Field(min_length=3, max_length=50)
    email: InputEmail = Field(max_length=150)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: InputEmail = Field(max_length=150)
    password: str


class UserProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: TrimmedText | None = Field(default=None, min_length=2, max_length=100)
    username: TrimmedText | None = Field(default=None, min_length=3, max_length=50)

    @field_validator("full_name", "username")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Không được để trống")
        return value


class UserResponse(BaseModel):
    id: int
    full_name: str
    username: str
    email: EmailStr
    is_active: bool

    # Lấy tên quyền từ bảng roles thông qua role_info
    # Nhưng tên trường JSON trả về vẫn là "role"
    role: str = Field(
        validation_alias=AliasPath("role_info", "name")
    )

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse


class ForgotPasswordRequest(BaseModel):
    email: InputEmail = Field(max_length=150)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def check_passwords(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp")
        if self.new_password == self.current_password:
            raise ValueError("Mật khẩu mới phải khác mật khẩu hiện tại")
        return self


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def check_passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp")
        return self
