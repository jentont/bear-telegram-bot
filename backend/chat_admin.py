"""Administration in the bot's private Telegram chat."""
import importlib
import json
import os
from urllib.parse import urljoin
from decimal import Decimal
from uuid import UUID, uuid4

from aiogram import F
from aiogram.filters import Command, Filter
from aiogram.types import BufferedInputFile, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from fastapi import HTTPException
from pydantic import ValidationError
from redis.exceptions import LockError

from .chances import format_chance
from .db import cache, engine, one, rows
from .roles import role_of

FORM_TTL = 900
PAGE_SIZE = 8
BACK = ("‹ Главное меню", "home")
SECTIONS = {
    "home": ("Rose Spin · управление", [
        ("Статистика", "stat"), ("Каналы и спонсоры", "channels"),
        ("Рассылки", "mail"), ("Байт-кнопка", "bait"),
        ("Колесо и призы", "wheel"), ("Канал результатов", "wins"),
        ("Настройки и тексты", "settings"), ("Инструменты", "tools"),
    ]),
    "wheel": ("Колесо и призы", [
        ("Текущие сектора и шансы", "currentwheel"), ("Сохранить сектора", "form:wheel"), ("Шаблон редких призов", "rarewheel"),
        ("Каталог подарков Telegram", "catalog"), ("Добавить подарок из каталога", "form:gift"),
        ("Остатки", "stocks"), ("Изменить остаток", "form:stock"),
        ("Фонд и лимиты", "budget"), ("Изменить лимиты", "form:budget"),
    ]),
    "wins": ("Канал результатов", [
        ("Текущие настройки", "currentwins"), ("Изменить настройки", "form:wins"),
        ("Изменить текст публикации", "form:winstext"), ("Изменить текст редкого выигрыша", "form:raretext"),
        ("Закрепить описание", "pin"), ("Журнал публикаций", "winqueue"),
        ("Повторить публикацию", "form:retry"), ("Сверить публикацию или выдачу", "form:reconcile"),
    ]),
    "settings": ("Настройки и тексты", [
        ("Текущие настройки игры", "currentgame"),
        ("Стартовый бонус", "form:welcome"), ("Ежедневные прокруты", "form:daily"),
        ("Приглашения и награды", "form:referrals"), ("Текст под капчей", "form:captcha"),
        ("Текст главного меню", "form:homecopy"), ("Текст на экране подписки", "form:gatecopy"),
        ("Контакт поддержки", "form:supportcopy"),
    ]),
    "tools": ("Инструменты", [
        ("Поиск участников", "form:users"), ("Начислить или списать прокруты", "form:credit"),
        ("Блокировка участника", "form:block"), ("Модерация", "reviews"),
        ("Создать задание", "form:task"), ("Создать промокод", "form:promo"),
        ("Добавить акцию", "form:promotion"), ("Финансовая запись", "form:expense"),
        ("Рассчитать экономику", "form:forecast"), ("Вернуть платёж", "form:refund"),
    ]),
    "reviews": ("Модерация", [
        ("Очередь на проверку", "reviewqueue"), ("Проверить приглашение", "form:reviewref"),
        ("Проверить заявку на задание", "form:reviewtask"),
    ]),
}
FORMS = {
    "newchannel": ("Новый канал", "Отправьте название и ссылку на канал двумя строками. Третьей строкой можно указать награду в прокрутах, по умолчанию 1. Для закрытого канала используйте полный JSON с ID канала.", "channels"),
    "editchannel": ("Изменить канал", "Ответьте объектом JSON с полями, которые хотите изменить. Текущие настройки можно скачать в карточке канала.", "channels"),
    "wheel": ("Настройка колеса", 'Ответьте JSON вида {"sectors": [...]}. Текущий JSON можно скачать из списка секторов.', "wheel"),
    "gift": ("Подарок Telegram", 'Ответьте JSON. Пример: {"gift":"ID из каталога","title":"Роза","price":25,"quantity":10,"weight":1,"daily":100,"monthly":500,"per_user":25}.', "wheel"),
    "stock": ("Запас подарка", "Ответьте ID подарка и количеством через пробел. Например RoseMystery 5", "wheel"),
    "budget": ("Лимиты Stars", "Ответьте тремя числами через пробел: лимит в день, в месяц, на игрока.", "wheel"),
    "wins": ("Канал и публикации", 'Ответьте JSON с изменениями. Пример: {"channel":"@channel","enabled":true,"images":true,"button":true}.', "wins"),
    "winstext": ("Текст публикации", "Ответьте новым шаблоном. Подстановки: {username}, {name}, {gift_name}, {gift_price}, {chance}, {bot_username}, {date}, {time}, {spin_id}.", "wins"),
    "raretext": ("Текст редкого выигрыша", "Ответьте новым шаблоном. Подстановки доступны те же, что для обычной публикации.", "wins"),
    "retry": ("Повтор публикации", "Ответьте ID вращения и типом публикации через пробел: public или owner.", "wins"),
    "reconcile": ("Сверка отправки", 'Ответьте JSON: {"spin":"ID вращения","target":"gift","delivered":true,"evidence":"Подтверждение","message":0}. Типы: gift, public, owner.', "wins"),
    "welcome": ("Стартовый бонус", "Ответьте числом от 0 до 100.", "settings"),
    "daily": ("Ежедневные прокруты", "Ответьте числами через пробел. Например 1 1 2 1 2 2 3", "settings"),
    "referrals": ("Приглашения и награды", 'Ответьте JSON с нужными полями: {"referral_target":3,"referral_reward":1,"referral_review_threshold":60,"milestones":{"5":2}}.', "settings"),
    "captcha": ("Текст под капчей", "Ответьте новым текстом. До 500 символов.", "settings"),
    "homecopy": ("Текст главного меню", "Ответьте новым текстом. До 500 символов. Данные участника добавятся снизу. Для сброса отправьте —.", "settings"),
    "gatecopy": ("Экран подписки", "Ответьте новым текстом. До 500 символов. Кнопки каналов добавятся снизу. Для сброса отправьте —.", "settings"),
    "supportcopy": ("Контакт поддержки", "Ответьте новым текстом или @username. Для сброса отправьте —.", "settings"),
    "users": ("Поиск участника", "Ответьте ID, @username или именем.", "tools"),
    "credit": ("Баланс участника", "Ответьте ID, изменением баланса и причиной через пробел. Например 1234567 3 Бонус за помощь", "tools"),
    "block": ("Блокировка", "Ответьте ID и 1 для блокировки или 0 для разблокировки.", "tools"),
    "task": ("Новое задание", 'Ответьте JSON: {"title":"Пригласи друзей","description":"","method":"friends","target":5,"period":"once","reward":2}.', "tools"),
    "promo": ("Новый промокод", 'Ответьте JSON: {"code":"ROSE","reward":1,"remaining":10,"expires":"2027-01-01T00:00:00+03:00"}.', "tools"),
    "promotion": ("Новая акция", "Ответьте JSON с title, description, url, starts и ends. Даты указывайте в формате ISO 8601 с часовым поясом.", "tools"),
    "expense": ("Финансовая запись", 'Ответьте JSON: {"category":"fees","amount":100,"reason":"Описание расхода"}. Категории: acquisition, fees, operations, other, star_payout.', "tools"),
    "forecast": ("Расчёт экономики", 'Ответьте JSON: {"users":1000,"sponsors":10,"price":1.5,"conversion":0.7,"attempts":2,"star_cost":1.5,"acquisition":0,"fees":0}.', "tools"),
    "refund": ("Возврат платежа", "Ответьте ID платежа. Платёж будет возвращён, если его состояние это допускает.", "tools"),
    "role": ("Права участника", "Ответьте ID и ролью через пробел. Роли: Administrator, Moderator, Support, Sponsor Manager. Для снятия роли укажите Remove.", "tools"),
    "reviewref": ("Приглашение", "Ответьте ID пользователя и решением через пробел: 1 — подтвердить, 0 — отклонить.", "reviews"),
    "reviewtask": ("Заявка на задание", "Ответьте ID заявки и решением через пробел: 1 — подтвердить, 0 — отклонить.", "reviews"),
}
MODEL_ACTIONS = {
    "wheel": ("operations", "Wheel", "configure"),
    "gift": ("operations", "GiftSetup", "add_catalog_gift"),
    "task": ("tasks", "Task", "add"),
    "promo": ("management", "Promo", "create"),
    "promotion": ("engagement", "Promotion", "promotion"),
    "expense": ("engagement", "Expense", "entry"),
    "forecast": ("management", "Simulation", "simulation"),
}
COPY_FIELDS = {"homecopy": "home", "gatecopy": "gate", "supportcopy": "support"}


def buttons(entries):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=label, callback_data="adm:" + action,
            style=("primary" if action in {"stat", "channels", "wheel", "wins"} else
                   "success" if action in {"mail", "bait", "data"} else None),
        )]
        for label, action in entries
    ])


def state_key(uid):
    return f"rose:admin:form:{uid}"


async def chat_copy(key, default):
    async with engine.connect() as c:
        config = await one(c, "SELECT config FROM system_settings WHERE id=1")
    return config["config"].get("chat_copy", {}).get(key) or default


async def admin_role(uid):
    async with engine.begin() as c:
        return await role_of(c, uid)


class FormReply(Filter):
    async def __call__(self, message):
        if not message.from_user or not message.reply_to_message or message.text.startswith("/"):
            return False
        raw = await cache.get(state_key(message.from_user.id))
        if not raw:
            return False
        state = json.loads(raw)
        return {"admin_form": state} if message.reply_to_message.message_id == state["prompt"] else False


def packet(value):
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


async def show_result(message, title, value, back):
    text = value if isinstance(value, str) else packet(value)
    if len(text) <= 3200:
        await message.answer(title + "\n\n" + text, reply_markup=buttons([("‹ Назад", back)]))
        return
    await message.answer_document(
        BufferedInputFile(text.encode("utf-8"), filename="rose-admin.json"),
        caption=title,
        reply_markup=buttons([("‹ Назад", back)]),
    )


def object_from(raw):
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Нужен объект JSON.")
    return value


def boolean(value):
    if value not in {"0", "1"}:
        raise ValueError("Укажите 1 или 0.")
    return value == "1"


def user_id(raw):
    uid = int(raw)
    if not 0 < uid <= 2**63 - 1:
        raise ValueError("Укажите корректный Telegram ID.")
    return uid


def number(raw):
    result = int(raw)
    if not 0 <= result <= 2**31 - 1:
        raise ValueError("Число вне допустимого диапазона.")
    return result


async def channel_rows(page):
    async with engine.begin() as c:
        return await rows(
            c,
            """SELECT ch.*, (SELECT count(*) FROM completions WHERE campaign=ch.id) AS used
               FROM campaigns ch ORDER BY enabled DESC, id DESC LIMIT :size OFFSET :start""",
            size=PAGE_SIZE + 1, start=page * PAGE_SIZE,
        )


async def channel_data(cid):
    async with engine.begin() as c:
        return await one(
            c,
            """SELECT ch.*, (SELECT count(*) FROM completions WHERE campaign=ch.id) AS used,
              (SELECT coalesce(sum(billed),0) FROM completions WHERE campaign=ch.id) AS billed
              FROM campaigns ch WHERE id=:cid""", cid=cid,
        )


async def save_channel(uid, raw, cid):
    from .main import audit
    from .operations import Campaign, campaign

    if not cid:
        if raw.startswith("{"):
            data = object_from(raw)
        else:
            parts = [part.strip() for part in raw.splitlines()]
            if not 2 <= len(parts) <= 3:
                raise ValueError("Укажите название, ссылку и, при желании, награду.")
            title, url = parts[:2]
            name = url.removeprefix("https://t.me/")
            if not name or name.startswith(("+", "joinchat/")) or "/" in name:
                raise ValueError("Для закрытого канала укажите chat и url в JSON.")
            data = {"title": title, "url": url, "chat": "@" + name}
            if len(parts) == 3:
                data["reward"] = number(parts[2])
        return await campaign(Campaign.model_validate(data), uid)

    updates = object_from(raw)
    if not updates or updates.keys() - Campaign.model_fields.keys():
        raise ValueError("Укажите допустимые поля канала.")
    async with engine.begin() as c:
        original = await one(c, "SELECT * FROM campaigns WHERE id=:cid FOR UPDATE", cid=cid)
        if not original:
            raise HTTPException(404, "Канал не найден")
        merged = Campaign.model_validate({
            **{key: original[key] for key in Campaign.model_fields}, **updates,
        })
        result = await one(
            c,
            """UPDATE campaigns SET title=:title,chat=:chat,url=:url,sponsor=:sponsor,
                 hold_hours=:hold_hours,mandatory=:mandatory,reward=:reward,
                 unit_price=:unit_price,capacity=:capacity
               WHERE id=:cid RETURNING id""",
            cid=cid, **merged.model_dump(),
        )
        await audit(c, uid, f"Изменён канал {cid}")
        return result


async def channel_toggle(uid, cid, enabled):
    from .accounts import archive
    from .main import audit

    if not enabled:
        return await archive(cid, uid)
    async with engine.begin() as c:
        ch = await one(
            c,
            """UPDATE campaigns SET enabled=true WHERE id=:cid
               AND capacity > (SELECT count(*) FROM completions WHERE campaign=:cid) RETURNING id""",
            cid=cid,
        )
        if not ch:
            raise HTTPException(409, "Канал не найден или лимит наград уже исчерпан")
        await audit(c, uid, f"Канал включён {cid}")
        return ch


async def stat_text():
    async with engine.begin() as c:
        totals = await one(c, """SELECT count(*) AS users,
            count(*) FILTER(WHERE created>=date_trunc('day',now())) AS today,
            count(*) FILTER(WHERE active AND NOT blocked) AS active,
            count(*) FILTER(WHERE captcha) AS verified,
            (SELECT count(*) FROM spins) AS spins,
            (SELECT count(*) FROM spins WHERE status='delivered') AS gifts,
            (SELECT count(*) FROM campaigns WHERE enabled) AS campaigns,
            (SELECT count(*) FROM completions) AS joins,
            (SELECT count(*) FROM referrals WHERE status='confirmed') AS referrals,
            (SELECT coalesce(sum(stars),0) FROM payments WHERE status='paid') AS stars FROM users""")
        sources = await rows(
            c, """SELECT source, count(*) AS qty FROM users GROUP BY source
                  ORDER BY qty DESC, source LIMIT 7""",
        )
    source_lines = "\n".join(f"{row['source'] or 'direct'} · {row['qty']}" for row in sources)
    return (
        "Статистика Rose Spin\n\n"
        f"Пользователей: {totals['users']} · сегодня +{totals['today']}\n"
        f"Прошли CAPTCHA: {totals['verified']} · активированы: {totals['active']}\n"
        f"Приглашений подтверждено: {totals['referrals']}\n"
        f"Прокрутов: {totals['spins']} · подарков выдано: {totals['gifts']}\n"
        f"Кампаний активно: {totals['campaigns']} · подписок засчитано: {totals['joins']}\n"
        f"Оплачено: {totals['stars']} Stars"
        + ("\n\nИсточники\n" + source_lines if source_lines else "")
    )


async def game_changes(uid, changes):
    from .config import GameSettings, current
    from .main import audit

    async with engine.begin() as c:
        await one(c, "SELECT id FROM system_settings WHERE id=1 FOR UPDATE")
        original = await current(c)
        update = GameSettings.model_validate({**original.model_dump(), **changes})
        await one(c, "UPDATE system_settings SET config=CAST(:config AS jsonb) WHERE id=1 RETURNING id",
                  config=update.model_dump_json())
        await audit(c, uid, "Изменены настройки игры: " + ", ".join(changes))
    return changes


async def text_override(uid, key, raw):
    from .main import audit

    if not 1 <= len(raw) <= 500:
        raise ValueError("Длина текста должна быть от 1 до 500 символов.")
    async with engine.begin() as c:
        row = await one(c, "SELECT config FROM system_settings WHERE id=1 FOR UPDATE")
        config = row["config"]
        copy = config.setdefault("chat_copy", {})
        if raw == "—":
            copy.pop(key, None)
            result = "Восстановлен текст по умолчанию"
        else:
            copy[key] = raw
            result = "Текст сохранён"
        await one(c, "UPDATE system_settings SET config=CAST(:data AS jsonb) WHERE id=1 RETURNING id",
                  data=packet(config))
        await audit(c, uid, "Изменён текст: " + key)
    return result


async def apply_form(action, uid, cid, raw, key):
    if action in MODEL_ACTIONS:
        module_name, model_name, worker_name = MODEL_ACTIONS[action]
        module = importlib.import_module(f"backend.{module_name}")
        return await getattr(module, worker_name)(getattr(module, model_name).model_validate_json(raw), uid)
    if action in {"newchannel", "editchannel"}:
        return await save_channel(uid, raw, cid)

    if action == "welcome":
        return await game_changes(uid, {"welcome": number(raw)})
    if action == "daily":
        return await game_changes(uid, {"daily": [number(piece) for piece in raw.split()]})
    if action == "captcha":
        return await game_changes(uid, {"captcha_text": raw})
    if action == "referrals":
        changes = object_from(raw)
        if not changes or changes.keys() - {"referral_target", "referral_reward", "referral_review_threshold", "milestones"}:
            raise ValueError("Укажите допустимые настройки приглашений.")
        return await game_changes(uid, changes)
    if action in COPY_FIELDS:
        return await text_override(uid, COPY_FIELDS[action], raw)

    if action == "budget":
        from .report import Limits, budget
        daily, monthly, per_user = (number(x) for x in raw.split())
        return await budget(Limits(daily=daily, monthly=monthly, per_user=per_user), uid)
    if action == "stock":
        from .operations import stock
        gift, quantity = raw.split()
        return await stock(gift, number(quantity), uid)
    if action in {"wins", "winstext", "raretext"}:
        from .main import Settings, settings
        async with engine.begin() as c:
            before = (await one(c, "SELECT config FROM win_logs_settings WHERE id=1"))["config"]
        changed = object_from(raw) if action == "wins" else {
            "template" if action == "winstext" else "rare_template": raw,
        }
        if not changed or changed.keys() - Settings.model_fields.keys():
            raise ValueError("Укажите допустимые настройки публикаций.")
        return await settings(Settings.model_validate({**before, **changed}), uid)
    if action == "retry":
        from .main import retry
        spin, audience = raw.split()
        if audience not in {"public", "owner"}:
            raise ValueError("Укажите public или owner.")
        return await retry(UUID(spin), audience, uid)
    if action == "reconcile":
        from .management import Reconcile, reconcile
        data = object_from(raw)
        target = data.pop("target")
        if target not in {"gift", "public", "owner"}:
            raise ValueError("Укажите gift, public или owner.")
        spin = UUID(data.pop("spin"))
        return await reconcile(spin, target, Reconcile.model_validate(data), uid)
    if action == "users":
        from .accounts import search
        if len(raw) > 80:
            raise ValueError("Слишком длинный запрос.")
        return await search(q=raw.lstrip("@"), offset=0, uid=uid)
    if action == "credit":
        from .accounts import Adjustment, adjust
        account, delta, reason = raw.split(maxsplit=2)
        return await adjust(user_id(account), key, Adjustment(delta=int(delta), reason=reason), uid)
    if action in {"block", "reviewref", "reviewtask"}:
        from .accounts import block
        from .referrals import review as review_referral
        from .tasks import review as review_task
        target, decision = raw.split()
        worker = {"block": block, "reviewref": review_referral, "reviewtask": review_task}[action]
        return await worker(user_id(target), boolean(decision), uid)
    if action == "refund":
        from .operations import refund
        return await refund(raw, uid)
    if action == "role":
        from .accounts import assign
        account, role = raw.split(maxsplit=1)
        if role not in {"Administrator", "Moderator", "Support", "Sponsor Manager", "Remove"}:
            raise ValueError("Неизвестная роль.")
        return await assign(user_id(account), role, uid)
    raise ValueError("Неизвестное действие.")


def rare_wheel(sectors):
    rare = [
        dict(kind="gift", gift="RoseSignedBear", title="Мишка с росписью от @nudick",
             weight=10, delivery="manual", price=0, art="standard_bear", rare=True),
        dict(kind="gift", gift="RoseNft", title="NFT-лот",
             weight=1, delivery="manual", price=0, art="diamond_ring", rare=True),
        dict(kind="gift", gift="RosePremium3", title="Telegram Premium · 3 месяца",
             weight=1, delivery="premium", price=1000, months=3, emoji="🌟", rare=True),
        dict(kind="gift", gift="RoseMystery", title="Таинственный знак вопроса",
             weight=1, delivery="manual", price=0, art="rose_mystery", rare=True),
    ]
    presets = {item["gift"]: item for item in rare}
    common = [dict(item) for item in sectors if item.get("gift") not in presets]
    if len(common) > 20:
        raise ValueError("Для четырёх редких призов оставьте до 20 обычных секторов.")
    if not common:
        common = [dict(kind="empty", title="Без приза", weight=1)]
    target = 1_000_000 - sum(item["weight"] for item in rare)
    total = sum(item["weight"] for item in common)
    for item in common:
        item["weight"] = max(1, item["weight"] * target // total)
    max(common, key=lambda item: item["weight"])["weight"] += target - sum(item["weight"] for item in common)
    for item in sectors:
        if item.get("gift") in presets:
            presets[item["gift"]]["price"] = item["price"]
    return {"sectors": common + rare}


async def view_data(action, uid):
    if action == "currentgame":
        from .config import current
        async with engine.begin() as c:
            return (await current(c)).model_dump()
    if action in {"currentwins", "winqueue"}:
        from .main import dashboard
        result = await dashboard(uid)
        return result["settings"].model_dump() if action == "currentwins" else result["publications"]
    if action in {"catalog", "pin"}:
        from .operations import gift_catalog, pin
        return await (gift_catalog(uid) if action == "catalog" else pin(uid))
    if action == "reviewqueue":
        from .referrals import reviews
        return await reviews(uid)
    async with engine.begin() as c:
        if action == "stocks":
            return await rows(c, "SELECT gift,qty FROM stock ORDER BY gift LIMIT 250")
        if action == "currentwheel":
            return await one(c, "SELECT id,sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
        if action == "budget":
            return await one(c, "SELECT daily,monthly,per_user,stars,checked FROM budget WHERE id=1")
    raise ValueError("Неизвестный раздел.")


def validation_text(exc):
    if isinstance(exc, HTTPException):
        return str(exc.detail)
    if isinstance(exc, ValidationError):
        return "\n".join(
            f"{'.'.join(map(str, error['loc']))}: {error['msg']}"
            for error in exc.errors(include_url=False, include_input=False)[:5]
        )
    if isinstance(exc, KeyError):
        return f"Укажите поле {exc.args[0]}."
    if isinstance(exc, json.JSONDecodeError):
        return "Проверьте синтаксис JSON."
    return str(exc)


async def open_section(message, action, role):
    title, menu = SECTIONS[action]
    entries = [entry for entry in menu if role == "Owner" or entry[1] not in {"mail", "bait"}]
    if role == "Owner":
        if action == "home":
            entries.append(("База и резервные копии", "data"))
        if action == "tools":
            entries.append(("Управление ролями", "form:role"))
    if action != "home":
        entries.append(BACK)
    markup = buttons(entries)
    if action == "home":
        url = urljoin(os.environ["WEBAPP_URL"], "/admin")
        markup.inline_keyboard.insert(0, [InlineKeyboardButton(
            text="Открыть админ-панель", web_app=WebAppInfo(url=url),
        )])
    await message.answer(title, reply_markup=markup)


async def show_channels(message, page):
    channels = await channel_rows(page)
    entries = []
    for row in channels[:PAGE_SIZE]:
        status = "●" if row["enabled"] else "○"
        entries.append((f"{status} {row['title'][:40]} · {row['used']}/{row['capacity']}", f"channel:{row['id']}"))
    if page:
        entries.append(("‹ Предыдущая страница", f"channels:{page-1}"))
    if len(channels) > PAGE_SIZE:
        entries.append(("Следующая страница ›", f"channels:{page+1}"))
    markup = buttons([*entries, BACK])
    markup.inline_keyboard.insert(0, [InlineKeyboardButton(
        text="Добавить канал", web_app=WebAppInfo(url=urljoin(os.environ["WEBAPP_URL"], "/admin?tab=channels")),
    )])
    await message.answer("Каналы и спонсоры", reply_markup=markup)


async def show_channel(message, cid):
    row = await channel_data(cid)
    if not row:
        raise HTTPException(404, "Канал не найден")
    title = row["title"]
    status = "активна" if row["enabled"] else "выключена"
    mandatory = "да" if row["mandatory"] else "нет"
    toggle = ("Отключить", f"toggle:{cid}:0") if row["enabled"] else ("Включить", f"toggle:{cid}:1")
    await message.answer(
        f"{title}\n{row['url']}\n\n"
        f"Кампания: {status} · обязательная: {mandatory}\n"
        f"Прокрутов за подписку: {row['reward']}\n"
        f"Подписок: {row['used']}/{row['capacity']} · в отчёт: {row['billed']} ₽",
        reply_markup=buttons([
            ("Изменить поля", f"form:editchannel:{cid}"), ("Поля кампании", f"channeljson:{cid}"),
            toggle, ("‹ Каналы", "channels"),
        ]),
    )


def register_chat_admin(dp):
    @dp.message(Command("admin"), F.chat.type == "private")
    async def main_menu(message):
        uid = message.from_user.id
        role = await admin_role(uid)
        if role not in {"Owner", "Administrator"}:
            await message.answer("Раздел доступен администраторам.")
            return
        await cache.delete(state_key(uid))
        await open_section(message, "home", role)

    @dp.callback_query(
        F.message.chat.type == "private",
        F.data.regexp(r"^adm:(?:home|stat|channels(?::[0-9]{1,8})?|channel:[0-9]{1,18}|channeljson:[0-9]{1,18}|toggle:[0-9]{1,18}:[01]|wheel|wins|settings|tools|reviews|currentgame|currentwins|winqueue|catalog|pin|reviewqueue|stocks|currentwheel|rarewheel|budget|form:[a-z]+(?::[0-9]{1,18})?)$"),
    )
    async def navigate(query):
        uid = query.from_user.id
        role = await admin_role(uid)
        path = query.data.split(":")[1:]
        if role not in {"Owner", "Administrator"} or (path == ["form", "role"] and role != "Owner"):
            await query.answer("Недостаточно прав", show_alert=True)
            return
        await query.answer()
        await cache.delete(state_key(uid))
        action, *args = path
        m = query.message
        try:
            if action in SECTIONS:
                await open_section(m, action, role)
            elif action == "stat":
                await m.answer(await stat_text(), reply_markup=buttons([BACK]))
            elif action == "channels":
                await show_channels(m, int(args[0]) if args else 0)
            elif action == "channel":
                await show_channel(m, user_id(args[0]))
            elif action == "channeljson":
                data = await channel_data(user_id(args[0]))
                await show_result(m, "Поля кампании", data, "channels")
            elif action == "toggle":
                await channel_toggle(uid, user_id(args[0]), boolean(args[1]))
                await show_channel(m, user_id(args[0]))
            elif action == "rarewheel":
                wheel = await view_data("currentwheel", uid)
                draft = rare_wheel(wheel["sectors"])
                await m.answer_document(
                    BufferedInputFile(packet(draft).encode("utf-8"), filename="rose-rare-wheel.json"),
                    caption="Шанс каждого редкого приза ниже 0,1%. "
                    "До сохранения укажите стоимость ручных призов в Stars и настройте реальные остатки и лимиты.",
                    reply_markup=buttons([("Сохранить сектора", "form:wheel"), ("‹ Колесо", "wheel")]),
                )
            elif action == "form" and args == ["newchannel"]:
                await show_channels(m, 0)
            elif action == "form":
                title, instruction, _ = FORMS[args[0]]
                cid = user_id(args[1]) if len(args) == 2 else None
                if (args[0] == "editchannel") != (cid is not None):
                    raise ValueError("Выберите канал.")
                sent = await m.answer(
                    title + "\n\n" + instruction + "\n\nОтветьте на это сообщение.",
                    reply_markup=ForceReply(selective=False),
                )
                await cache.setex(state_key(uid), FORM_TTL, packet({
                    "prompt": sent.message_id, "action": args[0], "cid": cid, "key": str(uuid4()),
                }))
            else:
                titles = {
                    "currentgame": ("Настройки игры", "settings"), "currentwins": ("Публикации", "wins"),
                    "winqueue": ("Журнал публикаций", "wins"), "catalog": ("Каталог Telegram", "wheel"),
                    "pin": ("Описание закреплено", "wins"), "reviewqueue": ("Очередь на проверку", "reviews"),
                    "stocks": ("Запасы", "wheel"), "currentwheel": ("Версия колеса", "wheel"),
                    "budget": ("Фонд и лимиты", "wheel"),
                }
                title, back = titles[action]
                data = await view_data(action, uid)
                if action == "currentwheel":
                    total = sum(s["weight"] for s in data["sectors"])
                    lines = [f"Версия {data['id']} · общий вес {total}"]
                    lines.extend(
                        f"{s['title']} · {format_chance(100 * Decimal(s['weight']) / total)}%"
                        for s in data["sectors"]
                    )
                    await m.answer_document(
                        BufferedInputFile(packet({"sectors": data["sectors"]}).encode("utf-8"), filename="rose-wheel.json"),
                        caption="\n".join(lines)[:1024],
                        reply_markup=buttons([("‹ Колесо", "wheel")]),
                    )
                else:
                    await show_result(m, title, data, back)
        except (HTTPException, ValueError, KeyError) as exc:
            await m.answer(validation_text(exc), reply_markup=buttons([BACK]))

    @dp.message(F.chat.type == "private", F.text, FormReply())
    async def handle_form(message, admin_form):
        uid = message.from_user.id
        role = await admin_role(uid)
        action = admin_form["action"]
        if role not in {"Owner", "Administrator"} or (action == "role" and role != "Owner"):
            await cache.delete(state_key(uid))
            await message.answer("Недостаточно прав.")
            return
        # Each reply is attached to the exact form a particular admin opened.
        lock = cache.lock(state_key(uid) + ":lock", timeout=120, blocking=False)
        try:
            async with lock:
                current = await cache.get(state_key(uid))
                if not current or json.loads(current)["key"] != admin_form["key"]:
                    return
                back = FORMS[action][2]
                try:
                    value = await apply_form(
                        action, uid, admin_form["cid"], message.text.strip(), UUID(admin_form["key"]),
                    )
                except (HTTPException, ValueError, KeyError) as exc:
                    await message.answer(
                        validation_text(exc) + "\n\nМожно ответить заново на исходное сообщение.",
                        reply_markup=buttons([("‹ Назад", back)]),
                    )
                    return
                await cache.delete(state_key(uid))
        except LockError:
            return
        await show_result(message, "Готово", value, back)
