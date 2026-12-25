"""signed-in browsers, allergies that restaurants don't list, and when a restaurant opened"""

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('web_sessions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_web_sessions_user_id', 'web_sessions', ['user_id'])
    op.add_column('users', sa.Column('other_allergies', sa.JSON(), server_default='[]', nullable=False))
    op.add_column('restaurant_settings', sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True))
    # A restaurant that is open right now counts as opened now, so it isn't closed for an evening long ago.
    op.execute("UPDATE restaurant_settings SET opened_at = CURRENT_TIMESTAMP WHERE is_open")


def downgrade() -> None:
    op.drop_column('restaurant_settings', 'opened_at')
    op.drop_column('users', 'other_allergies')
    op.drop_index('ix_web_sessions_user_id', 'web_sessions')
    op.drop_table('web_sessions')
