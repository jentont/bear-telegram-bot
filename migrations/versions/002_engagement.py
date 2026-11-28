from pathlib import Path
from alembic import op

revision = "002_engagement"
down_revision = "001_orbita"


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "002.sql").read_text(encoding="utf8")
    for statement in sql.split(";"):
        if statement.strip():
            op.get_bind().exec_driver_sql(statement)


def downgrade():
    raise RuntimeError("Restore a backup to roll back engagement records.")
