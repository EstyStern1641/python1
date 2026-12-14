"""auth comments roles

Revision ID: 1d735641ffc3
Revises: d52170a46de0
Create Date: 2026-12-01 00:43:35.514590

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1d735641ffc3'
down_revision: Union[str, Sequence[str], None] = 'd52170a46de0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users
            ADD COLUMN password_hash TEXT,
            ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user',
            ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE
    """)
    op.execute("""
        ALTER TABLE users ADD CONSTRAINT users_role_check
            CHECK (role IN ('admin', 'secretary', 'user'))
    """)
    op.execute("CREATE UNIQUE INDEX users_email_lower_key ON users (lower(email))")

    op.execute("""
        ALTER TABLE tasks
            ADD COLUMN due_date DATE,
            ADD COLUMN estimated_hours INTEGER
    """)
    op.execute("""
        ALTER TABLE tasks ADD CONSTRAINT tasks_estimated_hours_check
            CHECK (estimated_hours >= 0)
    """)
    op.execute("CREATE INDEX tasks_project_id_idx ON tasks (project_id)")
    op.execute("CREATE INDEX tasks_user_id_idx ON tasks (user_id)")

    op.execute("""
        CREATE TABLE comments (
            id         SERIAL PRIMARY KEY,
            content    TEXT NOT NULL,
            task_id    INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX comments_task_id_idx ON comments (task_id)")
    op.execute("CREATE INDEX comments_user_id_idx ON comments (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE comments")
    op.execute("DROP INDEX tasks_user_id_idx")
    op.execute("DROP INDEX tasks_project_id_idx")
    op.execute("ALTER TABLE tasks DROP COLUMN estimated_hours, DROP COLUMN due_date")
    op.execute("DROP INDEX users_email_lower_key")
    op.execute("ALTER TABLE users DROP COLUMN is_active, DROP COLUMN role, DROP COLUMN password_hash")
