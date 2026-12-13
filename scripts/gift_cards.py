"""Rebuild static Telegram cards with python -m scripts.gift_cards."""
from backend.rose_media import ASSETS, gift_card


def build():
    for name, title, subtitle, art in [
        ("sponsor", "Задания", "Бонусы от партнёров", "box"),
        ("invite", "Давай вместе", "Приглашение в Rose Spin", "heart"),
        ("invite-bear", "Твой ход", "Открой колесо подарков", "bear"),
        ("invite-rose", "Твой ход", "Открой колесо подарков", "rose"),
    ]:
        gift_card(title, subtitle, "standard_"+art).save(ASSETS / f"rose-{name}.jpg", quality=90)
    gifts = dict(bear="Мишка", rose="Роза", box="Подарок", heart="Сердце", cake="Торт",
                 diamond="Алмаз", bouquet="Букет", ring="Кольцо", cup="Кубок",
                 champagne="Шампанское", rocket="Ракета")
    for art,title in gifts.items():
        gift_card(title, "Выигрыш в Rose Spin", "standard_"+art).save(
            ASSETS / "results" / f"{art}.jpg", quality=90)


if __name__ == "__main__":
    build()
