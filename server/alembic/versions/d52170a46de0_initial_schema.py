"""initial schema

Revision ID: d52170a46de0
Revises: 
Create Date: 2026-12-01 00:41:56.864821

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd52170a46de0'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id         SERIAL PRIMARY KEY,
            name       VARCHAR(100) NOT NULL,
            email      VARCHAR(200) NOT NULL UNIQUE,
            created_at TIMESTAMPTZ DEFAULT NOW()
        )
    """)
    op.execute("""
        CREATE TABLE projects (
            id          SERIAL PRIMARY KEY,
            name        VARCHAR(100) NOT NULL,
            description TEXT,
            created_at  TIMESTAMPTZ DEFAULT NOW()
        )
    """)
    op.execute("""
        CREATE TABLE tasks (
            id          SERIAL PRIMARY KEY,
            title       VARCHAR(150) NOT NULL,
            description TEXT,
            status      VARCHAR(20) NOT NULL DEFAULT 'todo'
                        CHECK (status IN ('todo','in_progress','done')),
            priority    VARCHAR(10) NOT NULL DEFAULT 'medium'
                        CHECK (priority IN ('low','medium','high')),
            user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
            project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
            created_at  TIMESTAMPTZ DEFAULT NOW()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE tasks")
    op.execute("DROP TABLE projects")
    op.execute("DROP TABLE users")
