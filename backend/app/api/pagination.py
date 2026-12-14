from typing import Any


def paginated_payload(items: list[Any], *, page: int, page_size: int) -> dict[str, Any]:
    """Slice an ordered result list into a uniform page envelope."""
    total = len(items)
    total_pages = max(1, (total + page_size - 1) // page_size)
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }
