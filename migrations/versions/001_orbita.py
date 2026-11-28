from pathlib import Path
from alembic import op

revision = "001_orbita"
down_revision = None


def upgrade():
    sql = (Path(__file__).resolve().parents[1] / "001.sql").read_text(encoding="utf8")
    for statement in sql.split(";"):
        if statement.strip():
            op.get_bind().exec_driver_sql(statement)


def downgrade():
    raise RuntimeError("Restore a backup to roll back initial schema and data.")
