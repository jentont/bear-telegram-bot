from pathlib import Path

from alembic import op

revision = "004_delivery_account"
down_revision = "003_paid_spins"
branch_labels = None
depends_on = None


def upgrade():
    op.execute((Path(__file__).resolve().parents[1] / "004.sql").read_text(encoding="utf8"))


def downgrade():
    op.execute("DROP TABLE delivery_account")
