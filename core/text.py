"""Helpers for text and mentions that come from outside (Seerr, TMDB, Jellyfin)."""
from __future__ import annotations

import discord


def plain(text) -> str:
    """Outside text on one line, shown as is: no Markdown, masked link or mention."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(" ".join(str(text or "").split())))


def only_users(mentions, roles=False) -> discord.AllowedMentions:
    """Allow pinging exactly the people computed in `mentions` [(discord_id, reasons)] (Discord allows 100)."""
    return discord.AllowedMentions(
        users=[discord.Object(int(discord_id)) for discord_id, _ in mentions[:100]], roles=roles, everyone=False,
        replied_user=False)
