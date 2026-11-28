import unicodedata

from sqlalchemy import func, or_

from app.models.category import Category
from app.models.destination import Destination
from app.models.province import Province


VIETNAMESE_LETTERS = (
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩị"
    "òóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
)


def normalize_search_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.replace("đ", "d").replace("Đ", "D"))
    return "".join(char for char in value if not unicodedata.combining(char)).lower()


# Extra combining marks are removed by PostgreSQL translate(). No extension is needed.
SEARCH_FROM = VIETNAMESE_LETTERS + VIETNAMESE_LETTERS.upper() + "\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b"
SEARCH_TO = normalize_search_text(VIETNAMESE_LETTERS) + normalize_search_text(VIETNAMESE_LETTERS.upper())


def filter_destination_query(query, search="", category_id=None, province_id=None, is_featured=None):
    if category_id is not None:
        query = query.filter(Destination.category_id == category_id)
    if province_id is not None:
        query = query.filter(Destination.province_id == province_id)
    if is_featured is not None:
        query = query.filter(Destination.is_featured == is_featured)

    phrase = " ".join(normalize_search_text(search).split())
    if phrase:
        query = query.join(Province, Destination.province_id == Province.id)
        columns = (Destination.name, Destination.address, Destination.description, Province.name, Category.name)
        expressions = [func.lower(func.translate(func.coalesce(column, ""), SEARCH_FROM, SEARCH_TO)) for column in columns]
        query = query.filter(or_(*(expression.contains(phrase, autoescape=True) for expression in expressions)))
    return query
