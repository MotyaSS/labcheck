"""История ручных решений с отдельной обратной связью."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teacher_decisions",
        sa.Column("decision_id", sa.String(), primary_key=True),
        sa.Column(
            "report_id", sa.String(), sa.ForeignKey("analysis_reports.report_id"), nullable=False
        ),
        sa.Column("teacher_id", sa.String(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("rationale", sa.String(), nullable=False),
        sa.Column("feedback", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome in ('no_issue','needs_clarification','policy_violation')",
            name="decision_outcome",
        ),
        sa.CheckConstraint(
            "outcome != 'policy_violation' OR length(btrim(rationale)) > 0",
            name="required_rationale",
        ),
    )
    op.create_index("ix_teacher_decisions_report_id", "teacher_decisions", ["report_id"])


def downgrade() -> None:
    op.drop_table("teacher_decisions")
