import asyncio
import io
import os
import secrets
from html import escape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from aiogram import Bot, Dispatcher, F
from fastapi import HTTPException
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    FSInputFile,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
    LabeledPrice,
)
from PIL import Image, ImageDraw, ImageFont
from .chances import format_chance
from .db import cache, engine, one, rows
from .chat_admin import chat_copy, register_chat_admin
from .chat_data import register_chat_data
from .chat_mail import register_chat_mail
from .game import credit
from .sponsors import ROSE_NEWS_URL, missing_subscriptions, required_channels
from .paid_spins import register_paid_spin_handlers
from .rose_media import BUTTON_EMOJI, MATCHES, ROSE_BANNER, ROSE_EMOJI_KEY, load_chat_emoji
from .referral_attribution import record_start, referral_progress

bot = Bot(os.environ["BOT_TOKEN"])
dp = Dispatcher()
dp.message.filter(F.chat.type == "private")


def keyboard(buttons):
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(**b)] for b in buttons]
    )


async def chat_emoji_id(icon, *, button=False):
    key = f"rose:button-emoji:{icon}" if button else ROSE_EMOJI_KEY if icon == "🌹" else None
    override = await cache.get(key) if key else None
    emoji_id = override or await cache.get(f"rose:pack-emoji:{icon}")
    if not emoji_id and button and icon in BUTTON_EMOJI.values():
        fallback = "🎁" if icon in {"🤝", "🏆"} else "🌹"
        emoji_id = await cache.get(f"rose:pack-emoji:{fallback}")
    if isinstance(emoji_id, str) and emoji_id.isascii() and emoji_id.isdigit():
        return emoji_id
    return None


async def rose_message(message, body, markup, *, banner=None, icon="🌹", formatted=False):
    captions = await chat_emoji_id(icon)
    plain_markup = markup
    has_button_icons = False
    if markup:
        markup = markup.model_copy(deep=True)
        for group in markup.inline_keyboard:
            for button in group:
                prefix, _, label = button.text.partition(" ")
                if prefix in MATCHES and label:
                    emoji_id = await chat_emoji_id(prefix, button=True)
                    if emoji_id:
                        button.icon_custom_emoji_id = emoji_id
                        button.text = label
                        has_button_icons = True

    async def send(text, reply_markup):
        if banner:
            image = banner if isinstance(banner, BufferedInputFile) else FSInputFile(
                ROSE_BANNER if banner is True else banner
            )
            return await message.answer_photo(
                image, caption=text, reply_markup=reply_markup, parse_mode="HTML",
            )
        return await message.answer(text, reply_markup=reply_markup, parse_mode="HTML")

    content = body if formatted else escape(body)
    if captions or has_button_icons:
        prefix = f'<tg-emoji emoji-id="{captions}">{icon}</tg-emoji>' if captions else icon
        try:
            return await send(f"{prefix} {content}", markup)
        except TelegramBadRequest as exc:
            if not any(term in exc.message.lower() for term in ("emoji", "premium", "entity")):
                raise
    return await send(f"{icon} {content}", plain_markup)


def mini_app(section=None):
    url = urlsplit(os.environ["WEBAPP_URL"])
    if section is not None:
        query = dict(parse_qsl(url.query))
        query["section"] = section
        url = url._replace(query=urlencode(query))
    return WebAppInfo(url=urlunsplit(url))


async def has_subscriptions(message, uid, channels=None):
    try:
        missing = await missing_subscriptions(uid, member, channels)
    except HTTPException as error:
        await message.answer(error.detail)
        return False
    if missing:
        await menu(message, uid, missing)
        return False
    return True


async def home(message, uid):
    from .config import current
    from .game import rose_wheel
    from .sponsors import available

    async with engine.begin() as c:
        profile = await one(
            c, "SELECT balance,streak FROM users WHERE id=:u AND active AND NOT blocked", u=uid,
        )
        if profile is None:
            return
        progress = await referral_progress(c, uid)
        settings = await current(c)
        wheel = await one(c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
        logs = await one(c, "SELECT config FROM win_logs_settings WHERE id=1")

    sectors = rose_wheel(wheel["sectors"])
    total = sum(p["weight"] for p in sectors)
    chance = 100 * sum(p["weight"] for p in sectors if p["kind"] == "gift") / total if total else 0
    display = format_chance(chance)
    intro = (
        "Забери ежедневный бонус и крути колесо. Собери лепестки, чтобы получить розу.\n\n"
        "Друг засчитывается после подписки на каналы и первого прокрута. "
        f"За каждые {settings.referral_target} подтверждённых приглашений "
        f"начисляем +{settings.referral_reward} к балансу."
    )
    caption = (
        "<b>Rose Spin</b>\n\n"
        + escape(await chat_copy("home", intro)) + "\n\n"
        f"<blockquote>Прокруты: {profile['balance']}\n"
        f"Друзья: {progress['friends']} · в ожидании: {progress['friends_pending']}\n"
        f"Шанс на подарок: {display}%\n"
        f"Серия дней: {profile['streak']}</blockquote>"
    )
    buttons = [
        dict(text="🌹 Открыть Rose Spin", style="primary", web_app=mini_app()),
        dict(text="🎡 Крутить колесо", web_app=mini_app("wheel")),
        dict(text="🤝 Пригласить друга", web_app=mini_app("friends")),
    ]
    if await available(uid):
        buttons.append(dict(text="🎁 Бонусы от спонсоров", callback_data="rose:sponsors"))
    buttons.append(dict(text="❄️ Rose News", url="https://t.me/rose_new"))
    channel = logs["config"].get("channel", "")
    if channel.startswith("@"):
        buttons.append(dict(text="🏆 Выигрыши в реальном времени", url="https://t.me/" + channel[1:]))
    await rose_message(message, caption, keyboard(buttons), banner=ROSE_BANNER, formatted=True)


@dp.callback_query(F.data == "rose:home", F.message.chat.type == "private")
async def home_callback(query):
    await query.answer()
    if await has_subscriptions(query.message, query.from_user.id):
        await home(query.message, query.from_user.id)


@dp.message(Command("roseemoji"))
async def rose_emoji(message):
    if message.from_user.id != int(os.environ["OWNER_ID"]):
        return
    emoji = next(
        (entry.custom_emoji_id for entry in message.entities or [] if entry.type == "custom_emoji"),
        None,
    )
    args = message.text.split()
    slot = args[1].lower() if len(args) > 1 else ""
    if slot in BUTTON_EMOJI:
        icon = BUTTON_EMOJI[slot]
        key = f"rose:button-emoji:{icon}"
        if emoji:
            await cache.set(key, emoji)
        elif len(args) == 3 and args[2].lower() == "auto":
            await cache.delete(key)
        else:
            await message.answer(f"Отправь /roseemoji {slot} и премиум-эмодзи или добавь auto для сброса.")
            return
        await home(message, message.from_user.id)
    elif emoji:
        await cache.set(ROSE_EMOJI_KEY, emoji)
        await rose_message(message, "Так будет выглядеть значок в сообщениях Rose Spin.", None)
    elif message.text.split(maxsplit=1)[-1] == "off":
        await cache.set(ROSE_EMOJI_KEY, "off")
        await message.answer("Установлена обычная роза 🌹.")
    else:
        await refresh_chat_emoji(message.bot)
        sent = await rose_message(message, "Образец значка в личном чате Rose Spin.", None)
        confirmed = any(e.type == "custom_emoji" for e in sent.entities or [])
        status = "Telegram подтвердил премиум-эмодзи." if confirmed else "Telegram вернул обычный эмодзи."
        await message.answer(status + "\n\n"
            "Добавь премиум-эмодзи после команды для нужной кнопки:\n"
            "/roseemoji wheel — открыть колесо\n"
            "/roseemoji invite — пригласить друга\n"
            "/roseemoji sponsor — бонусы спонсоров\n"
            "/roseemoji results — лента результатов\n"
            "/roseemoji check — проверка подписки\n\n"
            "Команда /roseemoji с эмодзи без названия кнопки меняет значок в тексте.")


async def challenge(m, uid, accessible=False):
    if await cache.exists(f"cap-lock:{uid}"):
        return await m.answer("Проверка временно закрыта. Попробуй через десять минут.")
    if not await cache.set(f"cap-rate:{uid}", 1, nx=True, ex=4):
        return
    if accessible:
        a, b = secrets.randbelow(19) + 1, secrets.randbelow(19) + 1
        await cache.setex(f"cap:{uid}", 180, str(a + b))
        await m.answer(
            f"Проверка для экранного диктора. Сколько будет {a} плюс {b}? Ответьте числом."
        )
        return
    code = "".join(secrets.choice("23456789ABCDEFGHJKMNPQRTUVWXY") for _ in range(5))
    await cache.setex(f"cap:{uid}", 180, code)
    image = Image.new("RGB", (640, 502), "#102849")
    with Image.open(ROSE_BANNER) as header:
        image.paste(header.resize((640, 360), Image.Resampling.LANCZOS))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 370, 616, 483), radius=24, fill="#ecf8ff")
    for _ in range(4):
        draw.line([(32 + secrets.randbelow(575), 380 + secrets.randbelow(91)) for _ in range(2)],
                  fill="#a6c8db", width=2)
    font = ImageFont.load_default(size=66)
    for i, char in enumerate(code):
        draw.text((85 + 102*i + secrets.randbelow(10), 379 + secrets.randbelow(13)),
                  char, font=font, fill="#05234a")
    stream = io.BytesIO()
    image.save(stream, "PNG")
    from .config import current

    async with engine.begin() as c:
        caption = (await current(c)).captcha_text
    await rose_message(
        m, caption, banner=BufferedInputFile(stream.getvalue(), filename="rose-check.png"), icon="✅",
        markup=keyboard(
            [
                dict(text="🔄 Другой код", callback_data="captcha", style="primary"),
                dict(text="Проверка для экранного диктора", callback_data="accessible"),
            ]
        ),
    )


@dp.callback_query(F.message.chat.type == "private", F.data.in_({"captcha", "accessible"}))
async def new_challenge(q):
    await q.answer()
    uid = q.from_user.id
    async with engine.connect() as c:
        pending = await one(c, "SELECT id FROM users WHERE id=:u AND NOT captcha AND NOT blocked", u=uid)
    if pending:
        await challenge(q.message, uid, q.data == "accessible")


async def menu(m, uid, channels=None):
    if channels is None:
        async with engine.connect() as c:
            channels = await required_channels(c)
    official = any(ch["url"].rstrip("/").lower() == ROSE_NEWS_URL for ch in channels)
    if official and len(channels) > 1:
        text = (
            "Подпишись на Rose News и каналы спонсоров ниже. В Rose News публикуем "
            "обновления колеса и анонсы розыгрышей. После подписки нажми «Проверить подписку»."
        )
    elif official:
        text = (
            "Подпишись на Rose News, официальный канал Rose Spin. "
            "Там публикуем новости, обновления колеса и анонсы розыгрышей.\n\n"
            "После подписки нажми «Проверить подписку», чтобы открыть колесо."
        )
    elif channels:
        text = await chat_copy("gate", "Чтобы открыть колесо, подпишись на каналы и нажми «Проверить подписку».")
    else:
        text = "Всё готово. Нажми «Открыть колесо»."

    await rose_message(
        m, text,
        keyboard([
            dict(text="🌹 Подписаться на Rose News", url=ch["url"], style="primary")
            if ch["url"].rstrip("/").lower() == ROSE_NEWS_URL
            else dict(text=ch["title"], url=ch["url"])
            for ch in channels
        ] + [dict(text="✅ Проверить подписку" if channels else "Открыть колесо",
                  callback_data="verify", style="success")]),
        banner=True,
    )


@dp.message(CommandStart())
async def start(m):
    u = m.from_user
    arg = (m.text.split(maxsplit=1) + [""])[1][:64]
    async with engine.begin() as c:
        profile = await record_start(c, u.id, u.first_name, u.username, arg)
        if arg == "livewins":
            await rows(c, "INSERT INTO visits(uid) VALUES(:i) RETURNING id", i=u.id)
    if profile["blocked"]:
        return
    if not profile["captcha"]:
        await challenge(m, u.id)
    elif profile["active"]:
        if await has_subscriptions(m, u.id):
            await start_destination(m, u.id, arg)
    else:
        await menu(m, u.id)


async def start_destination(message, uid, payload):
    from .rose_sponsors_bot import send_sponsor_offer

    prefix, _, suffix = (payload or "").partition("_")
    if prefix == "sponsor" and suffix.isascii() and suffix.isdecimal() and len(suffix) <= 18:
        if await send_sponsor_offer(message, uid, int(suffix), rose_message, keyboard):
            return
    await home(message, uid)


async def member(uid, chat):
    state = await bot.get_chat_member(
        int(chat) if chat.lstrip("-").isdigit() else chat, uid
    )
    return state.status in ("member", "creator", "administrator") or bool(
        getattr(state, "is_member", False)
    )


@dp.callback_query(F.message.chat.type == "private", F.data == "verify")
async def verify(q):
    uid = q.from_user.id
    await q.answer()
    async with engine.connect() as c:
        channels = await required_channels(c)
    if not await has_subscriptions(q.message, uid, channels):
        return
    async with engine.begin() as c:
        u = await one(
            c,
            "SELECT * FROM users WHERE id=:i AND captcha AND NOT blocked FOR UPDATE",
            i=uid,
        )
        if not u:
            return
        from .sponsors import confirm

        for ch in channels:
            if ch["mandatory"]:
                await confirm(c, uid, ch["id"])
        if not u["active"]:
            await rows(
                c, "UPDATE users SET active=true WHERE id=:u RETURNING id", u=uid
            )
            from .config import current

            settings = await current(c)
            if settings.welcome:
                await credit(c, uid, settings.welcome, "welcome")
    await start_destination(q.message, uid, u["source"] if not u["active"] else "")


@dp.message(Command("theme"))
async def theme(m):
    if not await has_subscriptions(m, m.from_user.id):
        return
    await m.answer_invoice(
        title="Полярное сияние",
        description="Постоянная цветовая тема профиля",
        payload="aurora-v1",
        currency="XTR",
        prices=[LabeledPrice(label="Тема", amount=10)],
    )


register_paid_spin_handlers(dp, missing_subscriptions, member)


@dp.pre_checkout_query()
async def checkout(q):
    async with engine.begin() as c:
        eligible = await one(
            c,
            "SELECT id FROM users WHERE id=:u AND active AND NOT blocked AND NOT EXISTS(SELECT 1 FROM payments WHERE uid=:u AND status='paid' AND kind='theme')",
            u=q.from_user.id,
        )
    ok = bool(
        eligible
        and q.invoice_payload == "aurora-v1"
        and q.currency == "XTR"
        and q.total_amount == 10
    )
    if ok:
        try:
            ok = not await missing_subscriptions(q.from_user.id, member)
        except HTTPException:
            ok = False
    if ok:
        async with engine.begin() as c:
            reserved = await one(
                c,
                "INSERT INTO payment_reservations VALUES(:u,:q,now()+interval '15 minutes') ON CONFLICT(uid) DO UPDATE SET checkout=excluded.checkout,expires=excluded.expires WHERE payment_reservations.checkout=excluded.checkout OR payment_reservations.expires<now() RETURNING uid",
                u=q.from_user.id,
                q=q.id,
            )
            ok = bool(reserved)
    await q.answer(ok=ok, error_message=None if ok else "Покупка недоступна")


@dp.message(F.successful_payment)
async def paid(m):
    p = m.successful_payment
    if (p.invoice_payload, p.total_amount, p.currency) == ("aurora-v1", 10, "XTR"):
        async with engine.begin() as c:
            await rows(
                c,
                "INSERT INTO payments(charge,uid,stars) VALUES(:k,:u,10) ON CONFLICT DO NOTHING RETURNING charge",
                k=p.telegram_payment_charge_id,
                u=m.from_user.id,
            )
        await m.answer("Тема активирована в профиле.")


@dp.message(Command("paysupport"))
async def support(m):
    await m.answer(await chat_copy("support", os.environ["SUPPORT_CONTACT"]))


from .rose_sponsors_bot import register_sponsor_handlers

register_chat_admin(dp)
register_chat_data(dp)
register_chat_mail(dp)
register_sponsor_handlers(dp, rose_message, keyboard, has_subscriptions)


@dp.message(F.text)
async def answer(m):
    uid = m.from_user.id
    if await cache.exists(f"cap-lock:{uid}"):
        return await m.answer("Лимит ответов исчерпан. Повторите через десять минут.")
    expected = await cache.getdel(f"cap:{uid}")
    if expected and secrets.compare_digest(
        m.text.strip().upper().encode(), expected.encode()
    ):
        async with engine.begin() as c:
            verified = await one(
                c, "UPDATE users SET captcha=true WHERE id=:i AND NOT blocked AND NOT captcha RETURNING id", i=uid
            )
        if verified:
            await cache.delete(f"cap-errors:{uid}")
            await menu(m, uid)
    elif expected:
        attempts = await cache.incr(f"cap-errors:{uid}")
        if attempts == 1:
            await cache.expire(f"cap-errors:{uid}", 600)
        if attempts >= 5:
            await cache.setex(f"cap-lock:{uid}", 600, 1)
        await m.answer("Ответ не совпал. Нажмите /start для новой проверки.")


async def refresh_chat_emoji(bot):
    try:
        await asyncio.wait_for(load_chat_emoji(bot, cache), timeout=8)
    except asyncio.TimeoutError:
        pass


async def configure_chat_menu(bot):
    from aiogram.types import MenuButtonWebApp

    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(text="Играть", web_app=mini_app())
    )


dp.startup.register(configure_chat_menu)
dp.startup.register(refresh_chat_emoji)


if __name__ == "__main__":
    asyncio.run(dp.start_polling(bot))
