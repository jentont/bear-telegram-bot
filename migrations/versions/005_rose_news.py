import os

from alembic import op

revision = "005_rose_news"
down_revision = "004_delivery_account"
branch_labels = None
depends_on = None


def upgrade():
    if os.getenv("BOT_USERNAME", "").strip().lstrip("@").lower() != "rosedropbot":
        return
    op.execute("""
        INSERT INTO campaigns(title,chat,url,mandatory,reward,capacity)
        SELECT 'Rose News','@rose_new','https://t.me/rose_new',true,0,2147483647
        WHERE NOT EXISTS (
            SELECT 1 FROM campaigns WHERE lower(chat)='@rose_new' OR
                lower(rtrim(url,'/'))='https://t.me/rose_new'
        )
    """)
    op.execute("""
        UPDATE campaigns SET title='Rose News', url='https://t.me/rose_new',
            chat='@rose_new', mandatory=true, enabled=true, reward=0, capacity=2147483647
        WHERE id=(
            SELECT id FROM campaigns WHERE lower(chat)='@rose_new'
                OR lower(rtrim(url,'/'))='https://t.me/rose_new'
            ORDER BY id LIMIT 1
        )
    """)


def downgrade():
    pass
