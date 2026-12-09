import asyncio
import pytest
from mcadmin.libraries.mc_server.runner import McServerRunner, McServerRunnerEvent, McServerRunnerError


def test_start_without_active_instance(tmp_path):
    runner = McServerRunner(str(tmp_path / "current"), {})

    with pytest.raises(McServerRunnerError, match="No active instance"):
        asyncio.run(runner._start_server())


def test_late_and_stale_events_keep_the_loop_running(tmp_path):
    async def run():
        runner = McServerRunner(str(tmp_path / "current"), {})
        slow = McServerRunnerEvent("start")
        stale = McServerRunnerEvent("stop")
        last = McServerRunnerEvent("stop")

        async def start_while_caller_times_out(**kwargs):
            slow.reply.cancel()

        runner._start_server = start_while_caller_times_out
        stale.reply.cancel()
        loop_task = asyncio.create_task(runner._listen_for_events())

        for event in (slow, stale, last):
            await runner._tasks_queue.put(event)

        with pytest.raises(McServerRunnerError, match="not running"):
            await asyncio.wait_for(last.reply, 5)

        assert not loop_task.done()
        loop_task.cancel()

    asyncio.run(run())
