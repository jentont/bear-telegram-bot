from .main import app
from . import (
    accounts,
    delivery_account,
    broadcasts,
    config,
    management,
    operations,
    referrals,
    report,
    tasks,
)  # Register administrative routes.

from . import engagement

from .main import bot, subscribed_player
from .paid_spins import register_paid_spin_api

register_paid_spin_api(app, subscribed_player, bot)
