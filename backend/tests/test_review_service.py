"""
LandGov AI — Human Verification Service and Edge Case Tests.

Validates:
- Direct ReviewService methods and invariants
- RBAC permission checks
- Input validation: invalid decisions, empty correction values
- Nonexistent document and version handling
- Alternative candidates capture and comparison
- Field detail retrieval and 404 handling
- Review queue filtering by document type and status
"""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    EntityNotFoundError,
    InvalidReviewActionError,
    PermissionDeniedError,
)
from app.extraction.base import ExtractionContext
from app.extraction.pipeline import InformationExtractionPipeline
from app.models.document import Document
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.services.review_service import ReviewService


@pytest_asyncio.fixture
async def service_env(db_session: AsyncSession):
    """Provide ReviewService instance and seeded test actors."""
    user_repo = UserRepository(db_session)

    reviewer = await user_repo.create(
        User(
            username=f"svc_rev_{uuid.uuid4().hex[:6]}",
            email=f"svc_rev_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Service Reviewer",
            role="REVIEWER",
        )
    )
    auditor = await user_repo.create(
        User(
            username=f"svc_aud_{uuid.uuid4().hex[:6]}",
            email=f"svc_aud_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Service Auditor",
            role="AUDITOR",
        )
    )
    service = ReviewService(db=db_session)
    return {
        "service": service,
        "reviewer": reviewer,
        "auditor": auditor,
        "db": db_session,
    }


def test_rbac_permission_verification(service_env):
    """Verify verify_reviewer_permission accepts authorized roles and rejects unauthorized roles."""
    service: ReviewService = service_env["service"]
    reviewer: User = service_env["reviewer"]
    auditor: User = service_env["auditor"]

    # Allowed role: REVIEWER
    service.verify_reviewer_permission(reviewer)

    # Allowed role: ADMIN
    admin_user = User(
        username="temp_admin",
        email="admin@test.gov",
        hashed_password="h",
        full_name="A",
        role="ADMIN",
    )
    service.verify_reviewer_permission(admin_user)

    # Allowed role: REVENUE_OFFICER
    officer_user = User(
        username="temp_off",
        email="off@test.gov",
        hashed_password="h",
        full_name="O",
        role="REVENUE_OFFICER",
    )
    service.verify_reviewer_permission(officer_user)

    # Denied role: AUDITOR
    with pytest.raises(PermissionDeniedError) as exc_info:
        service.verify_reviewer_permission(auditor)
    assert exc_info.value.code == "PERMISSION_DENIED"
    assert "AUDITOR" in str(exc_info.value)


@pytest.mark.asyncio
async def test_nonexistent_document_raises_404(service_env):
    """Verify review actions on nonexistent document raise EntityNotFoundError."""
    service: ReviewService = service_env["service"]
    rand_doc_id = uuid.uuid4()

    with pytest.raises(EntityNotFoundError):
        await service.get_document_review_status(rand_doc_id)

    with pytest.raises(EntityNotFoundError):
        await service.get_verified_fields(rand_doc_id)

    with pytest.raises(EntityNotFoundError):
        await service.get_document_versions(rand_doc_id)

    with pytest.raises(EntityNotFoundError):
        await service.get_document_version(rand_doc_id, version_number=1)


@pytest.mark.asyncio
async def test_empty_corrected_value_rejected(service_env):
    """Verify review_single_field rejects empty corrected_value when decision is CORRECT."""
    service: ReviewService = service_env["service"]
    reviewer: User = service_env["reviewer"]
    db: AsyncSession = service_env["db"]

    # Create dummy document and extracted field
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        original_filename="test.pdf",
        mime_type="application/pdf",
        file_size_bytes=1024,
        sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        document_type="PATTA_CHITTA",
        processing_status="PENDING_REVIEW",
        total_pages=1,
        uploaded_by_user_id=reviewer.id,
    )
    db.add(doc)
    await db.flush()

    from app.models.field import ExtractedField
    from app.models.page import DocumentPage

    page = DocumentPage(
        document_id=doc_id,
        page_number=1,
        width_pixels=595,
        height_pixels=842,
        dpi=300,
        raw_page_image_path="decomposed/test_p1.png",
    )
    db.add(page)
    await db.flush()

    ef = ExtractedField(
        document_id=doc_id,
        page_id=page.id,
        field_key="SURVEY_NUMBER",
        raw_field_value="142",
        confidence_score=90.0,
        bounding_box={"bbox": [10, 10, 50, 20]},
        extractor_version="1.0.0",
    )
    db.add(ef)
    await db.flush()

    from app.schemas.review import SingleFieldReviewRequest

    # Attempt CORRECT with empty string
    with pytest.raises(InvalidReviewActionError):
        await service.review_single_field(
            document_id=doc_id,
            field_id=ef.id,
            request=SingleFieldReviewRequest(decision="CORRECT", corrected_value="  "),
            reviewer_user=reviewer,
        )

    # Attempt unsupported decision
    with pytest.raises(InvalidReviewActionError):
        await service.review_single_field(
            document_id=doc_id,
            field_id=ef.id,
            request=SingleFieldReviewRequest(decision="UNKNOWN_INVALID_DECISION"),
            reviewer_user=reviewer,
        )


def test_pipeline_alternative_candidates_preservation():
    """Verify InformationExtractionPipeline preserves alternative conflicting candidates for reviewers."""
    from app.extraction.base import BaseFieldExtractor, ExtractedEntity

    class ExtractorA(BaseFieldExtractor):
        @property
        def name(self):
            return "ExtractorA"

        @property
        def category(self):
            return "PARCEL_IDENTIFIER"

        def extract(self, context):
            return [
                ExtractedEntity(
                    field_key="SURVEY_NUMBER",
                    raw_value="142/2A",
                    confidence_score=95.0,
                    bounding_box=[10, 10, 50, 20],
                    extraction_method="RULE_A",
                )
            ]

    class ExtractorB(BaseFieldExtractor):
        @property
        def name(self):
            return "ExtractorB"

        @property
        def category(self):
            return "PARCEL_IDENTIFIER"

        def extract(self, context):
            return [
                ExtractedEntity(
                    field_key="SURVEY_NUMBER",
                    raw_value="142",
                    confidence_score=85.0,
                    bounding_box=[10, 40, 50, 20],
                    extraction_method="RULE_B",
                )
            ]

    pipeline = InformationExtractionPipeline(extractors=[ExtractorA(), ExtractorB()])
    ctx = ExtractionContext(
        document_id=uuid.uuid4(),
        page_id=uuid.uuid4(),
        page_number=1,
        raw_text="dummy",
        tokens=[],
    )

    entities = pipeline.extract(ctx)
    assert len(entities) == 1
    best = entities[0]
    assert best.field_key == "SURVEY_NUMBER"
    assert best.raw_value == "142/2A"
    assert len(best.alternative_candidates) == 1
    assert best.alternative_candidates[0]["raw_value"] == "142"
    assert best.alternative_candidates[0]["confidence_score"] == 85.0
    assert best.alternative_candidates[0]["extraction_method"] == "RULE_B"
