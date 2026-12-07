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


def referral_banner(count):
    source_assets = ASSETS.parents[1] / "frontend" / "src" / "assets"
    font_path = ASSETS / "Manrope.ttf"
    if not font_path.is_file():
        font_path = source_assets / "Manrope.ttf"
    rose_path = ASSETS / "payout-gifts" / "standard_rose.webp"
    if not rose_path.is_file():
        rose_path = source_assets / "gifts" / "standard_rose.webp"

    def font(size, weight):
        face = ImageFont.truetype(str(font_path), size)
        face.set_variation_by_axes([weight])
        return face

    card = Image.new("RGB", (640, 360), "#1b092b")
    draw = ImageDraw.Draw(card)
    for radius in range(240, 14, -3):
        glow = 1 - radius / 240
        color = (int(27 + 54 * glow), int(9 + 12 * glow), int(43 + 77 * glow))
        draw.ellipse((477 - radius, 180 - radius, 477 + radius, 180 + radius), fill=color)
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((14, 14, 625, 345), radius=26, outline="#573a74", width=1)
    draw.ellipse((360, 57, 600, 303), outline="#73508d", width=1)
    with Image.open(rose_path) as source:
        rose = source.convert("RGBA")
        rose.thumbnail((223, 239), Image.Resampling.LANCZOS)
    card.paste(rose, (480 - rose.width // 2, 179 - rose.height // 2), rose)

    draw.text((43, 61), "ROSE DROP", font=font(23, 800), fill="#ddbbf8", anchor="lt")
    label = friend_count(count)
    count_font = font(57, 800)
    if count_font.getlength(label) > 324:
        size = int(57 * 324 / count_font.getlength(label))
        count_font = font(size, 800)
    draw.text((40, 135), label, font=count_font, fill="#fff3ff", anchor="lt")
    draw.text((43, 222), "Приглашение засчитано", font=font(20, 650), fill="#d9c3e6", anchor="lt")

    output = BytesIO()
    card.save(output, "JPEG", quality=91, optimize=True)
    return BufferedInputFile(output.getvalue(), filename="rose-drop-friends.jpg")
