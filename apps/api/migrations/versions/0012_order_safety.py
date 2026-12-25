"""second approvals, tokens that expire, and only real order statuses"""

import sqlalchemy as sa
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

STATUSES = "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')"


def upgrade() -> None:
    op.add_column('confirmations', sa.Column('approvals_required', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('confirmations', sa.Column('asked_again_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('access_tokens', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.create_check_constraint('orders_status', STATUSES)


def downgrade() -> None:
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.drop_constraint('orders_status', type_='check')
    op.drop_column('access_tokens', 'expires_at')
    op.drop_column('confirmations', 'asked_again_at')
    op.drop_column('confirmations', 'approvals_required')
