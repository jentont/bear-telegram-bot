"""Owner-only, versioned logical PostgreSQL backups in the bot chat."""

import io
import json
import logging
import os
from datetime import datetime, timezone
from uuid import uuid4

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .db import cache, engine, one, rows

BACKUP_FORMAT = "rose-spin-db-v1"
MAX_BYTES = 12 * 1024 * 1024
DRAFT_TTL = 900

# Restore parent tables before their dependent tables.
TABLES = """
users campaigns wheel_config_versions stock win_logs_settings admin_audit_logs budget
broadcasts system_settings tasks promo_codes campaigns_promotions finance_entries
completions ledger spins win_log_publications payments visits daily_activity admin_roles
referrals antifraud_flags notifications task_completions promo_activations user_alerts
payment_reservations
""".split()
SERIAL_TABLES = """
campaigns wheel_config_versions admin_audit_logs broadcasts tasks campaigns_promotions
finance_entries ledger visits antifraud_flags notifications task_completions user_alerts
""".split()

HOME = ("Назад в админку", "adm:home")
DATA = ("Резервные копии", "adm:data")


def keyboard(*buttons):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=action)] for label, action in buttons
    ])


def owner(event):
    return event.from_user is not None and str(event.from_user.id) == os.environ.get("OWNER_ID")


def upload_key(uid):
    return f"rose:backup:upload:{uid}"


def draft_key(uid, nonce):
    return f"rose:backup:draft:{uid}:{nonce}"


async def schema_version(c):
    result = await one(c, "SELECT version_num FROM alembic_version")
    return result["version_num"]


async def export_backup(c, bot_id):
    header = dict(
        format=BACKUP_FORMAT,
        version=await schema_version(c),
        bot_id=bot_id,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    data = io.BytesIO()

    def write(chunk):
        data.write(chunk)
        if data.tell() > MAX_BYTES:
            raise ValueError("Снимок больше 12 МБ. Используй резервное копирование PostgreSQL в Bothost.")

    write(json.dumps(header).encode()[:-1] + b',"tables":{')
    for index, table in enumerate(TABLES):
        if index:
            write(b",")
        write(json.dumps(table).encode() + b":[")
        async with c.stream(text(f"SELECT row_to_json(t)::text FROM {table} t")) as result:
            separator = b""
            async for (item,) in result:
                write(separator + item.encode("utf-8"))
                separator = b","
        write(b"]")
    write(b"}}")
    return data.getvalue()


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("В файле повторяются ключи.")
    return result


def decode_backup(raw, bot_id):
    if len(raw) > MAX_BYTES:
        raise ValueError("Файл больше 12 МБ.")
    original = raw.decode("utf-8")
    data = json.loads(original, object_pairs_hook=unique_object)
    if (
        not isinstance(data, dict)
        or data.get("format") != BACKUP_FORMAT
        or data.get("bot_id") != bot_id
        or not isinstance(data.get("tables"), dict)
        or set(data["tables"]) != set(TABLES)
    ):
        raise ValueError("Загрузи резервную копию, выгруженную этой версией Rose Spin для этого бота.")
    return original, data


async def check_backup(c, original, data):
    if data.get("version") != await schema_version(c):
        raise ValueError("Версия базы в файле отличается от текущей.")
    result = await rows(c, """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name=ANY(CAST(:names AS text[]))
    """, names=TABLES)
    columns = {table: set() for table in TABLES}
    for item in result:
        columns[item["table_name"]].add(item["column_name"])
    counts = {}
    for table, records in data["tables"].items():
        if not columns[table] or not isinstance(records, list) or any(
            not isinstance(row, dict) or row.keys() != columns[table] for row in records
        ):
            raise ValueError(f"Таблица {table} отличается от текущей схемы.")
        await c.execute(text(f"""
            SELECT count(*) FROM jsonb_populate_recordset(
                NULL::{table}, CAST(:backup AS jsonb)->'tables'->CAST(:table AS text)
            )
        """), {"backup": original, "table": table})
        counts[table] = len(records)
    for table in ("budget", "win_logs_settings", "system_settings"):
        if counts[table] != 1 or data["tables"][table][0].get("id") != 1:
            raise ValueError("В резервной копии отсутствуют основные настройки.")
    if counts["wheel_config_versions"] == 0:
        raise ValueError("В резервной копии нет конфигурации колеса.")
    return counts


async def apply_backup(c, original, version, uid):
    if version != await schema_version(c):
        raise ValueError("Версия базы изменилась. Загрузи резервную копию заново.")
    relation_list = ", ".join(TABLES)
    # NOWAIT avoids an indefinite lock queue behind an active worker.
    await c.execute(text(f"LOCK TABLE {relation_list} IN ACCESS EXCLUSIVE MODE NOWAIT"))
    processing = await one(c, """
        SELECT EXISTS(SELECT 1 FROM spins WHERE status='sending')
            OR EXISTS(SELECT 1 FROM win_log_publications WHERE status='sending')
            OR EXISTS(SELECT 1 FROM notifications WHERE status='sending')
            OR EXISTS(SELECT 1 FROM user_alerts WHERE status='sending')
            OR EXISTS(SELECT 1 FROM payments WHERE status='refunding') AS active
    """)
    if processing["active"]:
        raise ValueError("Есть операции в обработке. Повтори подтверждение после их завершения.")
    external_changes = await one(c, """
        WITH backup AS (SELECT CAST(:backup AS jsonb)->'tables' AS data)
        SELECT EXISTS (
            SELECT 1 FROM payments p CROSS JOIN backup
            WHERE NOT EXISTS (
                SELECT 1 FROM jsonb_populate_recordset(NULL::payments, data->'payments') b
                WHERE b.charge=p.charge AND b.status=p.status AND b.uid=p.uid
            )
        ) OR EXISTS (
            SELECT 1 FROM spins s CROSS JOIN backup
            WHERE s.status IN ('delivered', 'review') AND NOT EXISTS (
                SELECT 1 FROM jsonb_populate_recordset(NULL::spins, data->'spins') b
                WHERE b.id=s.id AND b.status=s.status AND b.uid=s.uid
            )
        ) AS found
    """, backup=original)
    if external_changes["found"]:
        raise ValueError("После копии появились платежи или выдачи призов. Сначала выгрузи актуальную копию.")
    await c.execute(text(f"TRUNCATE TABLE {relation_list} RESTART IDENTITY"))
    for table in TABLES:
        await c.execute(text(f"""
            INSERT INTO {table}
            SELECT * FROM jsonb_populate_recordset(
                NULL::{table}, CAST(:backup AS jsonb)->'tables'->CAST(:table AS text)
            )
        """), {"backup": original, "table": table})
    # Resume from the restored ids without reusing ids. ALTER SEQUENCE is transactional.
    for table in SERIAL_TABLES:
        result = await one(c, f"SELECT GREATEST(1, COALESCE(max(id), 0) + 1) AS id FROM {table}")
        next_id = int(result["id"])
        await c.execute(text(f"ALTER SEQUENCE {table}_id_seq RESTART WITH {next_id}"))
    for table in ("spins", "win_log_publications", "notifications", "user_alerts"):
        await c.execute(text(f"UPDATE {table} SET status='review' WHERE status IN ('pending', 'waiting', 'sending', 'choice')"))
    await c.execute(text("DELETE FROM payment_reservations"))
    await c.execute(text("UPDATE budget SET checked=NULL"))
    await c.execute(
        text("INSERT INTO admin_audit_logs(actor,action) VALUES(:actor,:action)"),
        {"actor": uid, "action": "Восстановлена резервная копия Rose Spin"},
    )


def register_chat_data(dp):
    async def has_upload(message):
        return await cache.exists(upload_key(message.from_user.id))

    @dp.callback_query(F.data == "adm:data", F.message.chat.type == "private", owner)
    async def data_menu(q):
        await q.answer()
        await cache.delete(upload_key(q.from_user.id))
        await q.message.answer(
            "Резервные копии Rose Spin\n\n"
            "В файл входят пользователи, балансы, история, спонсоры, призы и настройки. "
            "Загрузка подходит для восстановления этого бота на той же версии базы.",
            reply_markup=keyboard(("Скачать копию", "adm:data:export"), ("Загрузить копию", "adm:data:import"), HOME),
        )

    @dp.callback_query(F.data == "adm:data:export", F.message.chat.type == "private", owner)
    async def export(q):
        await q.answer()
        try:
            async with engine.connect() as c:
                async with c.begin():
                    await c.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                    data = await export_backup(c, q.bot.id)
            name = f"rose-spin-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
            await q.message.answer_document(
                BufferedInputFile(data, filename=name),
                caption="Резервная копия PostgreSQL. Файл содержит данные участников.",
                reply_markup=keyboard(DATA),
            )
        except ValueError as exc:
            await q.message.answer(str(exc), reply_markup=keyboard(DATA))
        except (SQLAlchemyError, TelegramAPIError) as exc:
            logging.warning("Rose Spin export failed: %s", type(exc).__name__)
            await q.message.answer("Не удалось выгрузить архив. Попробуй позже.", reply_markup=keyboard(DATA))

    @dp.callback_query(F.data == "adm:data:import", F.message.chat.type == "private", owner)
    async def import_prompt(q):
        await q.answer()
        await cache.set(upload_key(q.from_user.id), "1", ex=DRAFT_TTL)
        await q.message.answer(
            "Отправь JSON-файл, выгруженный кнопкой «Скачать копию». До подтверждения база останется прежней.",
            reply_markup=keyboard(DATA),
        )

    @dp.message(F.document, F.chat.type == "private", owner, has_upload)
    async def stage_import(message):
        uid = message.from_user.id
        document = message.document
        try:
            if not (document.file_name or "").lower().endswith(".json") or not 0 < (document.file_size or 0) <= MAX_BYTES:
                raise ValueError("Нужен JSON-файл размером до 12 МБ.")
            stream = io.BytesIO()
            await message.bot.download(document, destination=stream)
            original, data = decode_backup(stream.getvalue(), message.bot.id)
            async with engine.connect() as c:
                counts = await check_backup(c, original, data)
        except (UnicodeError, json.JSONDecodeError, RecursionError, SQLAlchemyError, TelegramAPIError):
            await message.answer("Не удалось проверить файл. Проверь формат и версию.", reply_markup=keyboard(DATA))
            return
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=keyboard(DATA))
            return
        nonce = uuid4().hex
        await cache.set(draft_key(uid, nonce), original, ex=DRAFT_TTL)
        await cache.delete(upload_key(uid))
        await message.answer(
            f"Файл проверен: {counts['users']} пользователей, {counts['campaigns']} кампаний, "
            f"{counts['spins']} прокрутов, {counts['payments']} платежей.\n\n"
            "Подтверждение заменит текущие данные целиком. Старые рассылки и невыданные призы "
            "будут переведены на ручную проверку. Перед заменой сохрани текущую копию.",
            reply_markup=keyboard(
                ("Подтвердить замену базы", f"adm:data:apply:{nonce}"),
                ("Отменить", f"adm:data:cancel:{nonce}"),
            ),
        )

    @dp.callback_query(
        F.data.regexp(r"^adm:data:cancel:[0-9a-f]{32}$"), F.message.chat.type == "private", owner,
    )
    async def cancel(q):
        await q.answer()
        await cache.delete(draft_key(q.from_user.id, q.data.rsplit(":", 1)[1]))
        await q.message.answer("Загрузка отменена.", reply_markup=keyboard(DATA))

    @dp.callback_query(
        F.data.regexp(r"^adm:data:apply:[0-9a-f]{32}$"), F.message.chat.type == "private", owner,
    )
    async def confirm(q):
        await q.answer()
        uid = q.from_user.id
        key = draft_key(uid, q.data.rsplit(":", 1)[1])
        original = await cache.getdel(key)
        if original is None:
            await q.message.answer("Срок загрузки истёк. Отправь файл ещё раз.", reply_markup=keyboard(DATA))
            return
        data = json.loads(original)
        try:
            async with engine.begin() as c:
                await apply_backup(c, original, data["version"], uid)
        except (SQLAlchemyError, ValueError) as exc:
            await cache.set(key, original, ex=DRAFT_TTL, nx=True)
            logging.warning("Rose Spin restore rejected: %s", type(exc).__name__)
            reason = str(exc) if isinstance(exc, ValueError) else "База занята или файл не прошёл проверку связей."
            await q.message.answer(
                f"База не изменена. {reason}",
                reply_markup=keyboard(("Повторить подтверждение", q.data), DATA),
            )
            return
        await q.message.answer("Резервная копия восстановлена.", reply_markup=keyboard(DATA))
