"""Shared limit/offset paging for list endpoints.

Every list endpoint used to take a bare `limit: int`, so a client could ask
for limit=10_000_000 (or a negative number) and the API would pass it
straight to SQL. This dependency bounds both values in one place and lets
FastAPI reject bad input with a 422 before any query runs.
"""

from dataclasses import dataclass

from fastapi import Query
from sqlalchemy import Select

MAX_LIMIT = 1000


@dataclass(frozen=True)
class Page:
    """A limit and offset taken from the query string."""
    limit: int
    offset: int

    def apply(self, query: Select) -> Select:
        """Add this page's LIMIT and OFFSET to a select."""
        return query.limit(self.limit).offset(self.offset)


def paginate(default_limit: int = 100, max_limit: int = MAX_LIMIT):
    """Dependency factory: `page: Page = Depends(paginate(20))`."""

    def dependency(
        limit: int = Query(default_limit, ge=1, le=max_limit,
                           description=f"Page size (1-{max_limit})"),
        offset: int = Query(0, ge=0, description="Rows to skip"),
    ) -> Page:
        """Read limit and offset from the query string, validated against the bounds."""
        return Page(limit=limit, offset=offset)

    return dependency
