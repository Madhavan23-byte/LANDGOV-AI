"""
LandGov AI — Processing Job Status Endpoints.

Provides RESTful endpoints for querying asynchronous job progress, lifecycle states,
and execution diagnostics.

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 3.2: Job Status)
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError
from app.database.session import get_db_session
from app.repositories.document_repo import ProcessingJobRepository
from app.schemas.processing import ProcessingJobResponse

router = APIRouter(prefix="/processing", tags=["Processing"])


@router.get(
    "/{job_id}",
    response_model=ProcessingJobResponse,
    summary="Get processing job status",
    description="Retrieve execution state, progress percentage, diagnostic metadata, and error details for a job.",
)
async def get_processing_job(
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
) -> ProcessingJobResponse:
    """Fetch status and progress for a background processing job."""
    job_repo = ProcessingJobRepository(db)
    job = await job_repo.get_by_id(job_id)

    if job is None:
        raise EntityNotFoundError(entity="ProcessingJob", entity_id=str(job_id))

    return ProcessingJobResponse(
        job_id=job.id,
        document_id=job.document_id,
        job_type=job.job_type,
        status=job.status,
        progress_percent=job.progress_percent,
        error_message=job.error_message,
        execution_metadata=job.execution_metadata,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )
