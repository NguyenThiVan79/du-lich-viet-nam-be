from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, field_validator


class ContentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator(
        "name", "slug", "category_id", "province_id", "is_active", "is_featured",
        mode="before", check_fields=False,
    )
    @classmethod
    def reject_null_required_fields(cls, value):
        if value is None:
            raise ValueError("Trường này không được để trống")
        return value

    @field_validator("image", mode="before", check_fields=False)
    @classmethod
    def normalize_image(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("image", check_fields=False)
    @classmethod
    def validate_image(cls, value):
        if value is not None:
            try:
                url = urlsplit(value)
                if url.scheme not in {"http", "https"} or not url.hostname:
                    raise ValueError()
            except ValueError:
                raise ValueError("Đường dẫn hình ảnh phải là URL HTTP hoặc HTTPS hợp lệ")
        return value
