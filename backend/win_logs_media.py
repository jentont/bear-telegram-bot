from io import BytesIO
from pathlib import Path

from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from PIL import Image, ImageDraw, ImageOps

ASSETS = Path(__file__).with_name("assets")
GIFT_ART = {
    "5168043875654172773": "cup",
    "5168103777563050263": "rose",
    "5170144170496491616": "cake",
    "5170145012310081615": "heart",
    "5170233102089322756": "bear",
    "5170250947678437525": "box",
    "5170314324215857265": "bouquet",
    "5170521118301225164": "diamond",
    "5170564780938756245": "rocket",
    "5170690322832818290": "ring",
    "6028601630662853006": "champagne",
}


def local_art(prize):
    asset = GIFT_ART.get(str(prize.get("gift")))
    if asset:
        filename = "standard_" + asset + ".webp"
        for folder in (
            ASSETS / "payout-gifts",
            ASSETS.parents[1] / "frontend" / "src" / "assets" / "gifts",
        ):
            path = folder / filename
            if path.is_file():
                return path
    return None


async def telegram_art(bot, prize):
    gift_id = prize.get("gift")
    if not gift_id or prize.get("delivery", "telegram") != "telegram":
        return None
    try:
        catalog = await bot.get_available_gifts()
        for gift in catalog.gifts:
            if gift.id == gift_id:
                sticker = gift.sticker
                if sticker.thumbnail:
                    image = await bot.download(sticker.thumbnail)
                elif not sticker.is_animated and not sticker.is_video:
                    image = await bot.download(sticker)
                else:
                    return None
                if image:
                    image.seek(0)
                return image
    except (TelegramAPIError, TimeoutError, OSError):
        return None
    return None


def outcome_card(kind, source=None):
    card = Image.new("RGB", (640, 360), "#180d20")
    draw = ImageDraw.Draw(card)
    accents = {
        "gift": ("#d56f9f", "#682447"),
        "bonus": ("#f0ba72", "#603550"),
        "empty": ("#b58abc", "#463052"),
    }
    accent, line = accents.get(kind, accents["gift"])
    for radius in (108, 126, 145):
        draw.ellipse((320-radius, 180-radius, 320+radius, 180+radius), outline=line, width=2)
    for x, y, radius in [(124, 101, 3), (448, 85, 4), (483, 251, 3), (203, 259, 4)]:
        draw.line((x-radius, y, x+radius, y), fill=accent, width=2)
        draw.line((x, y-radius, x, y+radius), fill=accent, width=2)

    if source is not None:
        with Image.open(source) as original:
            art = ImageOps.contain(original.convert("RGBA"), (186, 186), Image.Resampling.LANCZOS)
        card.paste(art, ((640-art.width)//2, (360-art.height)//2), art)
    elif kind == "empty":
        draw.ellipse((285, 145, 355, 215), outline=accent, width=6)
        draw.line((304, 180, 336, 180), fill=accent, width=6)
    elif kind == "bonus":
        draw.rounded_rectangle((273, 147, 367, 213), 12, outline=accent, width=6)
        draw.line((306, 180, 334, 180), fill=accent, width=6)
        draw.line((320, 166, 320, 194), fill=accent, width=6)
    else:
        draw.rectangle((281, 161, 359, 215), outline=accent, width=6)
        draw.line((320, 141, 320, 215), fill=accent, width=6)
        draw.rounded_rectangle((274, 145, 366, 169), 5, outline=accent, width=6)

    output = BytesIO()
    card.save(output, "JPEG", quality=88, optimize=True)
    return BufferedInputFile(output.getvalue(), filename=f"rose-{kind}.jpg")


async def publication_image(bot, prize):
    kind = prize["kind"]
    if kind == "gift":
        source = await telegram_art(bot, prize)
        if source is not None:
            try:
                return outcome_card(kind, source)
            except OSError:
                pass
    return outcome_card(kind, local_art(prize) if kind == "gift" else None)
