from fastapi import Query


class PageParams:
    def __init__(self, limit: int = Query(50, ge=1, le=200), skip: int = Query(0, ge=0)):
        self.limit, self.skip = limit, skip


def envelope(items: list, total: int, p: PageParams) -> dict:
    return {"items": items, "total": total, "limit": p.limit, "skip": p.skip}
