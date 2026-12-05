import asyncio
from pathlib import Path

from aiogram.exceptions import TelegramAPIError

ASSETS = Path(__file__).with_name("assets")
ROSE_BANNER = ASSETS / "rose-spin.jpg"
ROSE_SPONSOR_BANNER = ASSETS / "rose-sponsor.jpg"
ROSE_INVITE_BANNER = ASSETS / "rose-invite.jpg"
ROSE_INVITE_POSTERS = {
    "bear": ASSETS / "rose-invite-bear.jpg",
    "rose": ASSETS / "rose-invite-rose.jpg",
}
ROSE_EMOJI_KEY = "rose:chat-emoji"

PACKS = ("gifts_emoji_by_gifts_changes_bot", "VerifiEmoji_by_fStikBot", "TgDuckX", "s_logo_by_solikgiftbot")
BUTTON_EMOJI = {
    "wheel": "🎡",
    "invite": "🤝",
    "sponsor": "🎁",
    "results": "🏆",
    "check": "✅",
}
MATCHES = {
    "🎡": ("🎡", "🎰", "🎯", "✨"),
    "🤝": ("🤝", "💌", "👥", "🎁"),
    "🏆": ("🏆", "🥇", "⭐"),
    "🌹": ("🌹", "🥀", "🌷"),
    "🎁": ("🎁",),
    "✨": ("✨", "⭐", "🌟"),
    "✅": ("✅", "✔", "☑"),
    "🐤": ("🐤", "🐥", "🦆"),
}


async def load_chat_emoji(bot, cache):
    async def read(pack):
        try:
            return (await bot.get_sticker_set(pack)).stickers
        except TelegramAPIError:
            return []

    packs = await asyncio.gather(*(read(pack) for pack in PACKS))
    by_emoji = {}
    for stickers in reversed(packs):
        for sticker in stickers:
            if sticker.emoji and sticker.custom_emoji_id:
                by_emoji[sticker.emoji.replace("\ufe0f", "")] = sticker.custom_emoji_id
    for icon, alternatives in MATCHES.items():
        emoji_id = next((by_emoji[item] for item in alternatives if item in by_emoji), None)
        if emoji_id:
            await cache.set(f"rose:pack-emoji:{icon}", emoji_id)
