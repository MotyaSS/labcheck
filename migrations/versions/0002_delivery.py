"""Журнал попыток и подтверждение доставки результата."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analysis_jobs", sa.Column("execution_no", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("analysis_jobs", sa.Column("acknowledged_at", sa.DateTime(timezone=True)))
    op.create_table(
        "analysis_attempts",
        sa.Column("job_id", sa.String(), sa.ForeignKey("analysis_jobs.job_id"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error_code", sa.String()),
        sa.Column("analyzer_version", sa.String(), nullable=False),
    )
    # В ЛР 3 не было отдельных попыток. Переносим только известный запуск.
    op.execute("""INSERT INTO analysis_attempts
        (job_id,number,started_at,finished_at,status,error_code,analyzer_version)
        SELECT j.job_id,1,j.started_at,j.finished_at,j.status,j.error_code,
               coalesce(r.payload->>'analyzer_version','legacy')
        FROM analysis_jobs j LEFT JOIN analysis_reports r ON j.job_id=r.job_id
        WHERE j.started_at IS NOT NULL""")
    op.execute("UPDATE analysis_jobs SET execution_no=1 WHERE started_at IS NOT NULL")
    op.execute("UPDATE analysis_jobs SET acknowledged_at=finished_at WHERE finished_at IS NOT NULL")


def downgrade() -> None:
    op.drop_table("analysis_attempts")
    op.drop_column("analysis_jobs", "acknowledged_at")
    op.drop_column("analysis_jobs", "execution_no")
