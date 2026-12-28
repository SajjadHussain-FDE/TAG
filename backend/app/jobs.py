"""Background work (parsing and ranking resumes) inside the API process.

shortcut: tasks in this one process, with their state kept in Mongo. Move to a separate worker before running more than one
backend process, or both would pick up the same unfinished rows at startup."""
import asyncio
from collections.abc import Awaitable, Callable

from . import repo

_slots = asyncio.Semaphore(6)  # resumes worked on at once
_tasks: set[asyncio.Task] = set()


def spawn(tenant_id: str, job: Callable[..., Awaitable], *args) -> None:
    """Run `job(*args)` later, as the given tenant. The job records its own failures."""
    async def run():
        async with _slots:
            with repo.tenant_context(tenant_id):
                await job(*args)
    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def drain() -> None:
    """Wait for everything queued, including what those jobs queue (tests)."""
    while _tasks:
        await asyncio.gather(*list(_tasks))
