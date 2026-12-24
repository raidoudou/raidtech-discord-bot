import asyncio
import logging

from dotenv import load_dotenv

from config import Settings
from core.bot import RaidtechBot


async def run(bot, token):
    # Leaving the block closes the bot: modules unloaded, databases, HTTP session and gateway closed.
    async with bot:
        await bot.start(token)


def main():
    load_dotenv()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    )

    settings = Settings.from_env()
    bot = RaidtechBot(settings)

    try:
        asyncio.run(run(bot, settings.discord_token))
    except KeyboardInterrupt:
        logging.info("Arrêt demandé.")


if __name__ == "__main__":
    main()
