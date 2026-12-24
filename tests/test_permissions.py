import asyncio
from types import SimpleNamespace

import discord

from core.permissions import check_channels


def channel(name, **denied):
    permissions = discord.Permissions(view_channel=True, send_messages=True, embed_links=True,
                                      read_message_history=True)
    permissions.update(**denied)
    return SimpleNamespace(name=name, guild=SimpleNamespace(me=object()), permissions_for=lambda _me: permissions)


def make_bot(channels, **modules):
    async def fetch_channel(_id):
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Channel")

    settings = SimpleNamespace(**{name: SimpleNamespace(channel_id=i) for name, i in modules.items()})
    return SimpleNamespace(settings=settings, get_channel=channels.get, fetch_channel=fetch_channel)


def test_missing_permissions_and_unknown_channels_are_reported():
    bot = make_bot({1: channel("new-releases", send_messages=False), 2: channel("recently-added")},
                   media_releases=1, jellyfin_library=2, seerr_requests=3)
    problems = asyncio.run(check_channels(bot))
    assert problems[0] == "Media Releases : permissions manquantes dans #new-releases : Envoyer des messages"
    assert problems[1].startswith("Seerr Requests : salon 3 introuvable") and len(problems) == 2


def test_nothing_reported_when_all_is_fine():
    assert asyncio.run(check_channels(make_bot({1: channel("ok")}, media_releases=1))) == []
