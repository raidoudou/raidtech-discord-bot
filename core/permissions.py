"""Startup check: can the bot really write in the channels it is configured for?"""
from __future__ import annotations

import logging

import discord

log = logging.getLogger("raidtech.permissions")

NEEDED = {
    "view_channel": "Voir le salon",
    "send_messages": "Envoyer des messages",
    "embed_links": "Intégrer des liens",
    "read_message_history": "Voir les anciens messages",
}
# settings attribute -> label
MODULES = {
    "kuma": "Uptime Kuma",
    "roadmap": "Roadmap",
    "media_releases": "Media Releases",
    "jellyfin_library": "Jellyfin Library",
    "seerr_requests": "Seerr Requests",
}


def missing_permissions(permissions) -> list[str]:
    return [label for name, label in NEEDED.items() if not getattr(permissions, name)]


async def check_channels(bot) -> list[str]:
    """Log one clear error per unusable channel. Never raises: the bot starts anyway."""
    problems = []
    for attribute, module in MODULES.items():
        channel_id = getattr(getattr(bot.settings, attribute, None), "channel_id", None)
        if not channel_id:
            continue
        try:
            channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
        except discord.HTTPException as exc:
            problems.append(f"{module} : salon {channel_id} introuvable ou invisible pour le bot ({exc})")
            continue
        guild = getattr(channel, "guild", None)
        if guild is None or guild.me is None:
            continue
        missing = missing_permissions(channel.permissions_for(guild.me))
        if missing:
            problems.append(f"{module} : permissions manquantes dans #{channel.name} : {', '.join(missing)}")
    for problem in problems:
        log.error(problem)
    if not problems:
        log.info("Permissions vérifiées : tous les salons configurés sont utilisables.")
    return problems
