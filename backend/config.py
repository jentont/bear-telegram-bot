from pydantic import BaseModel, Field, field_validator
from fastapi import Depends
from .main import app, admin, audit
from .db import engine, one


DEFAULT_DAILY_REWARDS = [1] * 6 + [2] + [1] * 6 + [3] + [1] * 6 + [5]


class GameSettings(BaseModel):
    welcome: int = Field(default=1, ge=0, le=100)
    daily: list[int] = Field(default_factory=DEFAULT_DAILY_REWARDS.copy, min_length=1, max_length=366)
    referral_target: int = Field(default=3, ge=1, le=100)
    referral_reward: int = Field(default=1, ge=1, le=100)
    referral_review_threshold: int = Field(default=60, ge=1, le=100000)
    chat_copy: dict[str, str] = Field(default_factory=dict)
    milestones: dict[int, int] = Field(default_factory=dict)
    captcha_text: str = Field(
        default="Введите пять символов в течение трёх минут.",
        min_length=1,
        max_length=500,
    )

    @field_validator("daily")
    @classmethod
    def valid_daily(cls, items):
        if any(not 0 < x <= 100 for x in items):
            raise ValueError("Бонус должен быть от 1 до 100")
        return items

    @field_validator("milestones")
    @classmethod
    def valid_thresholds(cls, items):
        if any(n <= 0 or not 0 < r <= 100 for n, r in items.items()):
            raise ValueError("Пороги и награды должны быть положительными")
        return items


async def current(c):
    item = await one(c, "SELECT config FROM system_settings WHERE id=1")
    return GameSettings(**item["config"])


@app.post("/api/admin/game-settings")
async def update(settings: GameSettings, uid=Depends(admin)):
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE system_settings SET config=CAST(:v AS jsonb) WHERE id=1 RETURNING id",
            v=settings.model_dump_json(),
        )
        await audit(c, uid, "Настройки игры " + settings.model_dump_json())
    return settings
