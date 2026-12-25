"""guest accounts, which are deleted after a day"""

import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('guest_until', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_users_guest_until', 'users', ['guest_until'])


def downgrade() -> None:
    op.drop_index('ix_users_guest_until', 'users')
    op.drop_column('users', 'guest_until')
