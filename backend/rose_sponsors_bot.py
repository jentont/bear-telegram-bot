from aiogram import F
from aiogram.filters import Command
from fastapi import HTTPException

from .rose_media import ROSE_SPONSOR_BANNER
from .sponsors import available, claim


def spins(amount):
    if amount % 100 in range(11, 15):
        return "прокруток"
    return {1: "прокрутка", 2: "прокрутки", 3: "прокрутки", 4: "прокрутки"}.get(
        amount % 10, "прокруток",
    )


async def show_offer(message, task, rose_message, keyboard):
    reward = task["reward"]
    buttons = [
        {"text": "🎁 Подписаться на канал", "url": task["url"], "style": "primary"},
        {"text": "✅ Проверить подписку", "callback_data": f"rose:claim:{task['id']}", "style": "success"},
        {"text": "Бонусы спонсоров", "callback_data": "rose:sponsors"},
        {"text": "На главную", "callback_data": "rose:home"},
    ]
    await rose_message(
        message,
        f"+{reward} {spins(reward)} за подписку\n\n"
        f"Открой «{task['title']}», подпишись и нажми «Проверить подписку». "
        "После проверки бонус появится на балансе.",
        keyboard(buttons), banner=ROSE_SPONSOR_BANNER, icon="✨",
    )



async def send_sponsor_offer(message, uid, campaign, rose_message, keyboard):
    tasks = await available(uid, task=campaign)
    if not tasks:
        return False
    await show_offer(message, tasks[0], rose_message, keyboard)
    return True


def register_sponsor_handlers(dp, rose_message, keyboard, has_subscriptions):
    home = {"text": "На главную", "callback_data": "rose:home"}
    bonuses = {"text": "Бонусы спонсоров", "callback_data": "rose:sponsors"}
    page_size = 8

    async def show_tasks(message, uid, offset=0):
        if not await has_subscriptions(message, uid):
            return
        tasks = await available(uid, offset=offset)
        if not tasks:
            await rose_message(
                message, "Сейчас нет новых бонусов. Загляни позже.", keyboard([home]), icon="✨",
            )
            return
        if len(tasks) == 1 and not offset:
            await show_offer(message, tasks[0], rose_message, keyboard)
            return
        buttons = [
            {"text": f"{task['title']} · +{task['reward']}", "callback_data": f"rose:sponsor:{task['id']}"}
            for task in tasks[:page_size]
        ]
        if offset:
            buttons.append({"text": "Предыдущие задания", "callback_data": f"rose:sponsors:{offset-page_size}"})
        if len(tasks) > page_size:
            buttons.append({"text": "Ещё задания", "callback_data": f"rose:sponsors:{offset+page_size}"})
        await rose_message(
            message, "Бонусы за подписку\n\nВыбери канал и получи дополнительные прокрутки после проверки.",
            keyboard([*buttons, home]), banner=ROSE_SPONSOR_BANNER, icon="✨",
        )

    @dp.message(Command("bonus"))
    async def sponsor_command(message):
        await show_tasks(message, message.from_user.id)

    @dp.callback_query(F.message.chat.type == "private", F.data.regexp(r"^rose:sponsors(?::[1-9][0-9]{0,7})?$"))
    async def sponsor_menu(query):
        await query.answer()
        _, _, suffix = query.data.partition("sponsors")
        await show_tasks(query.message, query.from_user.id, int(suffix[1:]) if suffix else 0)

    @dp.callback_query(F.message.chat.type == "private", F.data.regexp(r"^rose:sponsor:[1-9][0-9]{0,17}$"))
    async def sponsor_offer(query):
        if not await has_subscriptions(query.message, query.from_user.id):
            await query.answer()
            return
        tasks = await available(query.from_user.id, task=int(query.data.rsplit(":", 1)[1]))
        if not tasks:
            await query.answer("Задание больше не доступно", show_alert=True)
            return
        await query.answer()
        await show_offer(query.message, tasks[0], rose_message, keyboard)

    @dp.callback_query(F.message.chat.type == "private", F.data.regexp(r"^rose:claim:[1-9][0-9]{0,17}$"))
    async def sponsor_claim(query):
        if not await has_subscriptions(query.message, query.from_user.id):
            await query.answer()
            return
        from .bot import member

        try:
            reward = await claim(query.from_user.id, int(query.data.rsplit(":", 1)[1]), member)
        except HTTPException as exc:
            await query.answer(exc.detail, show_alert=True)
            return
        await query.answer()
        body = "Бонус за эту подписку уже зачислен." if reward is None else f"Бонус зачислен: +{reward} {spins(reward)}."
        await rose_message(query.message, body, keyboard([bonuses, home]), icon="✨")
