from string import Formatter
from datetime import timezone

NORMAL = "🎁 {username} получает {gift_name} · {gift_price} ⭐\nШанс {chance}% · @{bot_username}"
RARE = (
    "🏆 Редкий приз\n{username} получает {gift_name}\nШанс {chance}% · @{bot_username}"
)
FIELDS = set(
    "username name gift_name gift_price chance bot_username date time spin_id".split()
)


def validate(template):
    for _, key, spec, conversion in Formatter().parse(template):
        if key is not None and (key not in FIELDS or spec or conversion):
            raise ValueError("Недопустимая переменная шаблона")
    if not template.strip() or len(template) > 450:
        raise ValueError("Шаблон должен содержать 1–450 символов")
    bounds = dict(
        username=65,
        name=64,
        gift_name=60,
        gift_price=12,
        chance=40,
        bot_username=32,
        date=10,
        time=9,
        spin_id=36,
    )
    max_length = sum(
        len(literal) + bounds.get(key, 0)
        for literal, key, _, _ in Formatter().parse(template)
    )
    if max_length > 1000:
        raise ValueError("Слишком длинное сообщение после подстановки")
    return template


def render(row, config, bot):
    prize = row["prize"]
    name = " ".join((row["name"] or "Участник").split())[:64]
    handle = "@" + row["username"] if row["username"] else name
    if not row["username"] and name == str(row.get("uid", "")):
        name = handle = "Участник"
    if row["private"]:
        name = handle = "Анонимный участник"
    stamp = row["created"].astimezone(timezone.utc)
    template = (
        config.get("rare_template", RARE)
        if prize.get("rare")
        else config.get("template", NORMAL)
    )
    if (
        prize.get("kind") in ("empty", "bonus")
        and config.get("template", NORMAL) == NORMAL
    ):
        template = (
            "Результат вращения · {username}\n{gift_name} · {chance}%\n@{bot_username}"
        )
    return validate(template).format(
        username=handle,
        name=name,
        gift_name=prize["title"],
        gift_price=prize.get("price", 0),
        chance=format(row["chance"], "f").rstrip("0").rstrip(".")
        if "." in str(row["chance"])
        else str(row["chance"]),
        bot_username=bot,
        date=stamp.date(),
        time=stamp.strftime("%H:%M UTC"),
        spin_id=row["id"],
    )
