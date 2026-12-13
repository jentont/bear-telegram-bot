import asyncio
from io import BytesIO
from pathlib import Path

from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from PIL import Image, ImageDraw, ImageFont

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


def friend_count(count):
    last_two = count % 100
    last = count % 10
    noun = "друзей"
    if last_two not in range(11, 15):
        if last == 1:
            noun = "друг"
        elif last in range(2, 5):
            noun = "друга"
    return f"{count} {noun}"


def gift_card(title, subtitle, art="standard_rose"):
    """Shared 16:9 Telegram layout for the lobby, invites and wins."""
    source = ASSETS.parents[1] / "frontend" / "src" / "assets"
    def asset(name):
        path = ASSETS / name
        return path if path.is_file() else source / name.replace("payout-gifts/", "gifts/")

    def font(size, weight):
        face = ImageFont.truetype(str(asset("Manrope.ttf")), size)
        face.set_variation_by_axes([weight])
        return face

    canvas = Image.new("RGB", (960,540), "#090f20")
    draw = ImageDraw.Draw(canvas)
    for radius in range(590,0,-3):
        t=(1-radius/590)**2
        draw.ellipse((730-radius,300-radius,730+radius,300+radius),
                     fill=(9+int(32*t),15+int(104*t),32+int(195*t)))
    draw.text((55,178),title,font=font(min(80,int(510*80/font(80,800).getlength(title))),800),
              fill="white",anchor="lt")
    draw.text((58,291),subtitle,font=font(30,550),fill="#b9c9e2",anchor="lt")
    draw.text((58,449),"Rose Spin",font=font(24,750),fill="#7bb9ff",anchor="lt")
    with Image.open(asset("payout-gifts/"+art+".webp")) as image:
        sticker = image.convert("RGBA").resize((300,300),Image.Resampling.LANCZOS)
    canvas.paste(sticker,(600,132),sticker)
    return canvas


def referral_banner(count):
    card = gift_card(friend_count(count), "Приглашение засчитано", "standard_heart")
    output = BytesIO()
    card.save(output, "JPEG", quality=91, optimize=True)
    return BufferedInputFile(output.getvalue(), filename="rose-drop-friends.jpg")
