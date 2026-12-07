from pathlib import Path

from alembic import op

revision = "006_referral_notice"
down_revision = "005_rose_news"
branch_labels = None
depends_on = None


def upgrade():
    op.execute((Path(__file__).resolve().parents[1] / "006.sql").read_text(encoding="utf8"))


def downgrade():
    op.execute("ALTER TABLE user_alerts DROP COLUMN referral_count")
