import asyncio
import pytest
from mcadmin.libraries.cleanup_queue import CleanupQueue


def test_first_job_is_found():
    queue = CleanupQueue()
    queue.push("first", print)

    with pytest.raises(ValueError):
        queue.push("first", print)

    asyncio.run(queue.consume_all())

    assert not queue.has_jobs
