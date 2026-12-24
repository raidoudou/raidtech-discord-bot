import asyncio
from types import SimpleNamespace

import aiohttp
from discord.ext import commands

from bot import run
from core.bot import RaidtechBot


def test_stopping_closes_the_modules_and_the_http_session():
    unloaded = []

    class Module(commands.Cog):
        def cog_unload(self):
            unloaded.append(True)

    async def scenario():
        bot = RaidtechBot(SimpleNamespace())
        started = asyncio.Event()

        async def start(token):
            bot.http_session = aiohttp.ClientSession()
            await bot.add_cog(Module())
            started.set()
            await asyncio.Event().wait()

        bot.start = start
        task = asyncio.create_task(run(bot, "token"))
        await started.wait()
        task.cancel()  # what asyncio.run does on SIGINT
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled() and bot.is_closed() and bot.http_session.closed

    asyncio.run(scenario())
    assert unloaded == [True]
