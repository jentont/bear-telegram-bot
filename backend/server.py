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

from .main import auth, bot
from .paid_spins import register_paid_spin_api

register_paid_spin_api(app, auth, bot)
