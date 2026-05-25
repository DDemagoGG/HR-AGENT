"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-05-03 00:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

application_status = postgresql.ENUM(
    "sent", "processed", "failed",
    name="application_status",
    create_type=False,
)


def upgrade() -> None:
    application_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "vacancies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.VARCHAR(256), nullable=False),
        sa.Column("required_skills", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("important_skills", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("nice_to_have_skills", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("responsibilities", postgresql.ARRAY(sa.Text), nullable=False),
        sa.Column("min_experience_years", sa.SmallInteger, nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP,
            nullable=False,
            server_default=sa.text("now()"),
        )
    )

    op.create_table(
        "applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("vacancy_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", application_status, nullable=False),
        sa.Column("resume_pdf_object_key", sa.VARCHAR(256), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP,
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP,
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["vacancy_id"], ["vacancies.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "analysis_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_full_name", sa.VARCHAR(256), nullable=False),
        sa.Column("candidate_total_experience_years", sa.INTEGER, nullable=False),
        sa.Column("candidate_contacts", sa.VARCHAR(256), nullable=False),
        sa.Column("candidate_education", sa.Text, nullable=False),
        sa.Column("short_description", sa.Text, nullable=False),
        sa.Column("rating", sa.INTEGER, nullable=False),
        sa.Column("skills", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("similar_experience", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("same_experience", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("red_flags", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("red_flags_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP,
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("application_id", name="analysis_results_application_id_unique"),
    )


def downgrade() -> None:
    op.drop_table("analysis_results")
    op.drop_table("applications")
    op.drop_table("vacancies")
    application_status.drop(op.get_bind(), checkfirst=True)
