from io import BytesIO
from pathlib import Path

from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from PIL import Image, ImageDraw, ImageFont, ImageOps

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


RESULTS = ASSETS / "results"
SPECIAL_ART = {
    "RoseSignedBear": "signed-bear",
    "RoseNft": "nft",
    "RosePremium3": "premium",
    "RoseMystery": "mystery",
}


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


def card(source=None):
    with Image.open(RESULTS / "template.jpg") as background:
        result = background.convert("RGB")
    draw = ImageDraw.Draw(result)
    draw.text((40, 160), "ПОДАРОК", fill="#ffffff", font=ImageFont.load_default(size=48))
    if source is not None:
        with Image.open(source) as image:
            art = ImageOps.contain(image.convert("RGBA"), (215, 215))
            result.paste(art, (478 - art.width // 2, 180 - art.height // 2), art)
    else:
        draw.text((454, 117), "✦", fill="#f3cfff", font=ImageFont.load_default(size=95))
    output = BytesIO()
    result.save(output, "JPEG", quality=90, optimize=True)
    return BufferedInputFile(output.getvalue(), filename="rose-result.jpg")


def result_asset(prize):
    kind = prize["kind"]
    if kind == "gift":
        asset = str(prize.get("gift"))
        filename = SPECIAL_ART.get(asset) or GIFT_ART.get(asset)
    else:
        filename = kind if kind in {"empty", "bonus"} else None
    if filename:
        path = RESULTS / (filename + ".jpg")
        if path.is_file():
            return path
    return None


async def publication_image(bot, prize):
    if path := result_asset(prize):
        return BufferedInputFile.from_file(path)
    source = await telegram_art(bot, prize) if prize["kind"] == "gift" else None
    if source:
        try:
            return card(source)
        except OSError:
            pass
    return card()
