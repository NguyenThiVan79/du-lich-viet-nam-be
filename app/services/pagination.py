from typing import Annotated

from fastapi import Query
from sqlalchemy import func, or_

PageNumber = Annotated[int, Query(ge=1, le=1000000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Search = Annotated[str, Query(max_length=200)]


def search_query(query, search, *columns):
    keyword = search.strip().lower()
    if keyword:
        query = query.filter(or_(*(
            func.lower(func.coalesce(column, "")).contains(keyword, autoescape=True)
            for column in columns
        )))
    return query


def paginate(query, page, page_size):
    total = query.order_by(None).count()
    total_pages = (total + page_size - 1) // page_size
    page = min(page, max(total_pages, 1))
    return {"items": query.offset((page - 1) * page_size).limit(page_size).all(),
            "total": total, "page": page, "page_size": page_size, "total_pages": total_pages}
