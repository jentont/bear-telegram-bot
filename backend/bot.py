import asyncio
import io
import os
import secrets
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
    LabeledPrice,
)
from PIL import Image, ImageDraw, ImageFont
from .db import cache, engine, one, rows
from .game import credit

bot = Bot(os.environ["BOT_TOKEN"])
dp = Dispatcher()
dp.message.filter(F.chat.type == "private")


def keyboard(buttons):
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(**b)] for b in buttons]
    )


async def challenge(m, uid, accessible=False):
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
    image = Image.new("RGB", (230, 82), "#19182f")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    for i, ch in enumerate(code):
        draw.text(
            (15 + 42 * i, secrets.randbelow(15) + 8), ch, font=font, fill="#d6c8ff"
        )
    for _ in range(4):
        draw.line(
            [(secrets.randbelow(230), secrets.randbelow(82)) for _ in range(2)],
            fill="#8578ab",
        )
    stream = io.BytesIO()
    image.save(stream, "PNG")
    from .config import current

    async with engine.begin() as c:
        caption = (await current(c)).captcha_text
    await m.answer_photo(
        BufferedInputFile(stream.getvalue(), filename="check.png"),
        caption=caption,
        reply_markup=keyboard(
            [
                dict(text="Другая картинка", callback_data="captcha"),
                dict(text="Проверка для экранного диктора", callback_data="accessible"),
            ]
        ),
    )


@dp.callback_query(F.data.in_({"captcha", "accessible"}))
async def new_challenge(q):
    await q.answer()
    await challenge(q.message, q.from_user.id, q.data == "accessible")


async def menu(m, uid):
    async with engine.begin() as c:
        channels = await rows(
            c, "SELECT * FROM campaigns WHERE enabled AND mandatory ORDER BY id"
        )
    await m.answer(
        "🧸 Чтобы открыть первый прокрут, подпишись на каналы спонсоров и нажми «Готово»."
        if channels
        else "🧸 Всё готово. Нажми «Готово», чтобы открыть колесо.",
        reply_markup=keyboard(
            [dict(text=x["title"], url=x["url"]) for x in channels]
            + [dict(text="✓ Готово", callback_data="verify")]
        ),
    )


@dp.message(CommandStart())
async def start(m):
    u = m.from_user
    arg = (m.text.split(maxsplit=1) + [""])[1][:64]
    async with engine.begin() as c:
        ref = arg[4:] if arg.startswith("ref_") else ""
        inviter = (
            await one(
                c,
                "SELECT id FROM users WHERE id=:i AND active AND NOT blocked",
                i=int(ref),
            )
            if ref.isdecimal() and len(ref) < 19 and int(ref) != u.id
            else None
        )
        profile = await one(
            c,
            "INSERT INTO users(id,name,username,inviter,source) VALUES(:i,:n,:h,:r,:s) ON CONFLICT(id) DO UPDATE SET name=excluded.name,username=excluded.username RETURNING *",
            i=u.id,
            n=u.first_name,
            h=u.username,
            r=inviter["id"] if inviter else None,
            s=arg or "direct",
        )
        if arg == "livewins":
            await rows(c, "INSERT INTO visits(uid) VALUES(:i) RETURNING id", i=u.id)
    if not profile["blocked"]:
        await (menu(m, u.id) if profile["captcha"] else challenge(m, u.id))


async def member(uid, chat):
    state = await bot.get_chat_member(
        int(chat) if chat.lstrip("-").isdigit() else chat, uid
    )
    return state.status in ("member", "creator", "administrator") or bool(
        getattr(state, "is_member", False)
    )


@dp.callback_query(F.data == "verify")
async def verify(q):
    uid = q.from_user.id
    await q.answer()
    async with engine.begin() as c:
        u = await one(
            c,
            "SELECT * FROM users WHERE id=:i AND captcha AND NOT blocked FOR UPDATE",
            i=uid,
        )
        if not u:
            return
        for ch in await rows(c, "SELECT * FROM campaigns WHERE mandatory AND enabled"):
            try:
                ok = await member(uid, ch["chat"])
            except Exception:
                return await q.message.answer("Проверка канала временно недоступна.")
            if not ok:
                return await q.message.answer("Нужна подписка на " + ch["title"])
            from .sponsors import confirm

            await confirm(c, uid, ch["id"])
        if not u["active"]:
            await rows(
                c, "UPDATE users SET active=true WHERE id=:u RETURNING id", u=uid
            )
            from .config import current

            settings = await current(c)
            if settings.welcome:
                await credit(c, uid, settings.welcome, "welcome")
            if u["inviter"]:
                from .referrals import qualify

                await qualify(c, uid, u["inviter"], settings)
        profile = await one(
            c, "SELECT balance,streak FROM users WHERE id=:u", u=uid
        )
    heading = (
        "🧸 Доступен прокрут рулетки!"
        if profile["balance"] else "🧸 Колесо подарков"
    )
    await q.message.answer(
        f"{heading}\n\nДоступно прокрутов: {profile['balance']}\n"
        f"Серия дней: {profile['streak']}",
        reply_markup=keyboard(
            [dict(text="Открыть рулетку", web_app=WebAppInfo(url=os.environ["WEBAPP_URL"]))]
        ),
    )


@dp.message(Command("admin"))
async def admin_menu(message):
    from .roles import role_of
    from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl

    async with engine.begin() as connection:
        role = await role_of(connection, message.from_user.id)
        stats = None
        if role in ("Owner", "Administrator"):
            stats = await one(
                connection,
                """SELECT (SELECT count(*) FROM users WHERE active AND NOT blocked) AS players,
                          (SELECT count(*) FROM campaigns WHERE enabled AND NOT mandatory) AS channels,
                          (SELECT count(*) FROM spins WHERE status='pending') AS pending""",
            )
    if stats is None:
        await message.answer("Раздел доступен администраторам.")
        return
    url = urlsplit(os.environ["WEBAPP_URL"])
    query = dict(parse_qsl(url.query))
    query["section"] = "admin"
    admin_url = urlunsplit(url._replace(query=urlencode(query)))
    await message.answer(
        f"Администрирование Bear\nАктивные участники: {stats['players']}\n"
        f"Активные каналы: {stats['channels']}\nПризов в очереди: {stats['pending']}",
        reply_markup=keyboard([{"text": "Настройки и отчёты", "web_app": WebAppInfo(url=admin_url)}]),
    )


@dp.message(Command("theme"))
async def theme(m):
    await m.answer_invoice(
        title="Полярное сияние",
        description="Постоянная цветовая тема профиля",
        payload="aurora-v1",
        currency="XTR",
        prices=[LabeledPrice(label="Тема", amount=10)],
    )


@dp.pre_checkout_query()
async def checkout(q):
    async with engine.begin() as c:
        eligible = await one(
            c,
            "SELECT id FROM users WHERE id=:u AND active AND NOT blocked AND NOT EXISTS(SELECT 1 FROM payments WHERE uid=:u AND status='paid')",
            u=q.from_user.id,
        )
    ok = bool(
        eligible
        and q.invoice_payload == "aurora-v1"
        and q.currency == "XTR"
        and q.total_amount == 10
    )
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
    await m.answer(os.environ["SUPPORT_CONTACT"])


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
            await rows(
                c, "UPDATE users SET captcha=true WHERE id=:i RETURNING id", i=uid
            )
        await menu(m, uid)
    elif expected:
        attempts = await cache.incr(f"cap-errors:{uid}")
        if attempts == 1:
            await cache.expire(f"cap-errors:{uid}", 600)
        if attempts >= 5:
            await cache.setex(f"cap-lock:{uid}", 600, 1)
        await m.answer("Ответ не совпал. Нажмите /start для новой проверки.")


if __name__ == "__main__":
    asyncio.run(dp.start_polling(bot))
