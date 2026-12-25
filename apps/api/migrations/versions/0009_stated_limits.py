"""limits the user told an outside assistant, kept with the cart"""

import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('carts', sa.Column('stated', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('carts', 'stated')
