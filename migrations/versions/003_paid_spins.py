from pathlib import Path
from alembic import op

revision = "003_paid_spins"
down_revision = "002_engagement"
branch_labels = None
depends_on = None


def upgrade():
    op.execute((Path(__file__).resolve().parents[1] / "003.sql").read_text(encoding="utf8"))


def downgrade():
    op.execute("ALTER TABLE payments DROP COLUMN kind")
