"""
LandGov AI — Search and Tag Repositories.

Provides high-throughput multi-lingual querying across:
- Document metadata (file_number, original_filename, document_type, processing_status)
- Authoritative human-verified entities (VerifiedField)
- Machine-extracted structured properties (ExtractedField)
- Raw full-text OCR streams (OCRResult) across English, Tamil, and Hindi Unicode
- Organizational collections and tags (DocumentTag)

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 5.1)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-015, FR-016)
"""

from datetime import datetime
import re
from typing import Dict, List, Optional, Set, Tuple
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.field import ExtractedField, VerifiedField
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.models.tag import DocumentTag
from app.schemas.search import (
    SearchHit,
    SearchSuggestionItem,
    SystemTagSummaryItem,
)


def generate_snippet(full_text: str, query: str, window_chars: int = 50) -> str:
    """Generate a contextual snippet highlighting the matched term in <b>query</b>.

    Works cleanly across English, Tamil, and Hindi Unicode scripts.
    """
    if not full_text:
        return ""
    if not query:
        return full_text[: window_chars * 2] + (
            "..." if len(full_text) > window_chars * 2 else ""
        )

    # Case-insensitive Unicode regex search
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    match = pattern.search(full_text)
    if not match:
        return full_text[: window_chars * 2] + (
            "..." if len(full_text) > window_chars * 2 else ""
        )

    start, end = match.span()
    matched_text = match.group(0)

    # Slice surrounding context window
    prefix_start = max(0, start - window_chars)
    suffix_end = min(len(full_text), end + window_chars)

    prefix = full_text[prefix_start:start]
    suffix = full_text[end:suffix_end]

    # Prepend/append ellipsis if truncated
    if prefix_start > 0:
        prefix = "..." + prefix
    if suffix_end < len(full_text):
        suffix = suffix + "..."

    return f"{prefix}<b>{matched_text}</b>{suffix}"


class TagRepository:
    """Repository for managing flexible document organizational tags."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_tag(
        self,
        document_id: uuid.UUID,
        tag_name: str,
        user_id: Optional[uuid.UUID] = None,
    ) -> DocumentTag:
        """Attach a tag to a document idempotently."""
        clean_tag = tag_name.strip().lower()
        stmt = select(DocumentTag).where(
            DocumentTag.document_id == document_id,
            DocumentTag.tag_name == clean_tag,
        )
        res = await self.session.execute(stmt)
        existing = res.scalars().first()
        if existing:
            return existing

        tag = DocumentTag(
            document_id=document_id,
            tag_name=clean_tag,
            created_by_user_id=user_id,
        )
        self.session.add(tag)
        await self.session.flush()
        return tag

    async def remove_tag(self, document_id: uuid.UUID, tag_name: str) -> bool:
        """Remove a tag from a document."""
        clean_tag = tag_name.strip().lower()
        stmt = delete(DocumentTag).where(
            DocumentTag.document_id == document_id,
            DocumentTag.tag_name == clean_tag,
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return bool(result.rowcount and result.rowcount > 0)

    async def get_tags_for_document(self, document_id: uuid.UUID) -> List[str]:
        """Fetch all tags assigned to a specific document."""
        stmt = (
            select(DocumentTag.tag_name)
            .where(DocumentTag.document_id == document_id)
            .order_by(DocumentTag.tag_name.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def get_tags_for_documents(
        self, document_ids: List[uuid.UUID]
    ) -> Dict[uuid.UUID, List[str]]:
        """Fetch tags mapped by document_id in bulk."""
        if not document_ids:
            return {}
        stmt = (
            select(DocumentTag.document_id, DocumentTag.tag_name)
            .where(DocumentTag.document_id.in_(document_ids))
            .order_by(DocumentTag.tag_name.asc())
        )
        res = await self.session.execute(stmt)
        tag_map: Dict[uuid.UUID, List[str]] = {d: [] for d in document_ids}
        for doc_id, tag_name in res.all():
            tag_map[doc_id].append(tag_name)
        return tag_map

    async def get_all_system_tags(self) -> List[SystemTagSummaryItem]:
        """Retrieve all distinct tags in the registry with document frequency counts."""
        stmt = (
            select(DocumentTag.tag_name, func.count(DocumentTag.document_id))
            .group_by(DocumentTag.tag_name)
            .order_by(
                func.count(DocumentTag.document_id).desc(), DocumentTag.tag_name.asc()
            )
        )
        res = await self.session.execute(stmt)
        return [
            SystemTagSummaryItem(tag_name=row[0], usage_count=row[1])
            for row in res.all()
        ]


class SearchRepository:
    """PostgreSQL-backed search repository delivering sub-second queries across documents."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.tag_repo = TagRepository(session)

    async def search(
        self,
        q: Optional[str] = None,
        survey_no: Optional[str] = None,
        patta_no: Optional[str] = None,
        village: Optional[str] = None,
        taluk: Optional[str] = None,
        district: Optional[str] = None,
        state: Optional[str] = None,
        owner_name: Optional[str] = None,
        status: Optional[str] = None,
        document_type: Optional[str] = None,
        source_id: Optional[uuid.UUID] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        tag: Optional[str] = None,
        is_verified_only: bool = False,
        sort_by: str = "relevance",
        skip: int = 0,
        limit: int = 20,
    ) -> Tuple[List[SearchHit], int]:
        """Execute multi-criteria search and ranking across PostgreSQL metadata, OCR, and entities."""
        # 1. Base Document candidate selection
        doc_stmt = select(Document)

        # Filters on Document table
        if status:
            doc_stmt = doc_stmt.where(
                Document.processing_status == status.strip().upper()
            )
        if document_type:
            doc_stmt = doc_stmt.where(
                Document.document_type == document_type.strip().upper()
            )
        if source_id:
            doc_stmt = doc_stmt.where(Document.source_id == source_id)
        if date_from:
            doc_stmt = doc_stmt.where(Document.created_at >= date_from)
        if date_to:
            doc_stmt = doc_stmt.where(Document.created_at <= date_to)

        # Filter by Tag
        if tag:
            doc_stmt = doc_stmt.join(
                DocumentTag, Document.id == DocumentTag.document_id
            ).where(DocumentTag.tag_name == tag.strip().lower())

        # Execute document candidate query
        doc_result = await self.session.execute(doc_stmt)
        candidate_docs: List[Document] = list(doc_result.scalars().all())
        if not candidate_docs:
            return [], 0

        doc_ids = [d.id for d in candidate_docs]
        docs_by_id = {d.id: d for d in candidate_docs}

        # Bulk fetch associated tags
        tags_by_doc = await self.tag_repo.get_tags_for_documents(doc_ids)

        # Bulk fetch verified fields for candidates
        vf_stmt = select(VerifiedField).where(VerifiedField.document_id.in_(doc_ids))
        vf_result = await self.session.execute(vf_stmt)
        verified_by_doc: Dict[uuid.UUID, List[VerifiedField]] = {d: [] for d in doc_ids}
        for vf in vf_result.scalars().all():
            verified_by_doc[vf.document_id].append(vf)

        # Bulk fetch extracted fields for candidates
        ef_stmt = (
            select(ExtractedField, DocumentPage.page_number)
            .join(DocumentPage, ExtractedField.page_id == DocumentPage.id)
            .where(ExtractedField.document_id.in_(doc_ids))
        )
        ef_result = await self.session.execute(ef_stmt)
        extracted_by_doc: Dict[uuid.UUID, List[Tuple[ExtractedField, int]]] = {
            d: [] for d in doc_ids
        }
        for ef, page_num in ef_result.all():
            extracted_by_doc[ef.document_id].append((ef, page_num))

        # Bulk fetch OCR results for candidates
        ocr_stmt = (
            select(OCRResult, DocumentPage.document_id, DocumentPage.page_number)
            .join(DocumentPage, OCRResult.page_id == DocumentPage.id)
            .where(DocumentPage.document_id.in_(doc_ids))
        )
        ocr_result = await self.session.execute(ocr_stmt)
        ocr_by_doc: Dict[uuid.UUID, List[Tuple[OCRResult, int]]] = {
            d: [] for d in doc_ids
        }
        for ocr_res, doc_id, page_num in ocr_result.all():
            ocr_by_doc[doc_id].append((ocr_res, page_num))

        # 2. Evaluate hits and match criteria
        hits_by_doc: Dict[uuid.UUID, List[SearchHit]] = {}

        q_clean = q.strip() if q else None
        survey_clean = survey_no.strip() if survey_no else None
        patta_clean = patta_no.strip() if patta_no else None
        village_clean = village.strip() if village else None
        taluk_clean = taluk.strip() if taluk else None
        district_clean = district.strip() if district else None
        state_clean = state.strip() if state else None
        owner_clean = owner_name.strip() if owner_name else None

        for doc_id, doc in docs_by_id.items():
            doc_hits: List[SearchHit] = []
            doc_tags = tags_by_doc.get(doc_id, [])

            # Check specific property filters
            # A. Survey Number Filter
            if survey_clean:
                matched_survey = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key
                        in (
                            "SURVEY_NUMBER",
                            "SUBDIVISION",
                            "SURVEY_SUBDIVISION",
                            "PATTA_NUMBER",
                        )
                        and survey_clean.lower() in vf.verified_value.lower()
                    ):
                        doc_hits.append(
                            SearchHit(
                                document_id=doc.id,
                                file_number=doc.file_number,
                                original_filename=doc.original_filename,
                                document_type=doc.document_type,
                                processing_status=doc.processing_status,
                                matched_field=vf.field_key,
                                matched_value=vf.verified_value,
                                matched_field_tier="HUMAN_VERIFIED",
                                is_verified=True,
                                verified_value=vf.verified_value,
                                source_page=1,
                                confidence_score=100.0,
                                text_snippet=generate_snippet(
                                    vf.verified_value, survey_clean
                                ),
                                score=150.0,
                                created_at=doc.created_at,
                                tags=doc_tags,
                            )
                        )
                        matched_survey = True
                        break
                if not matched_survey and not is_verified_only:
                    for ef, page_num in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key
                            in (
                                "SURVEY_NUMBER",
                                "SUBDIVISION",
                                "SURVEY_SUBDIVISION",
                                "PATTA_NUMBER",
                            )
                            and survey_clean.lower() in ef.raw_field_value.lower()
                        ):
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field=ef.field_key,
                                    matched_value=ef.raw_field_value,
                                    matched_field_tier="MACHINE_EXTRACTED",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ef.confidence_score,
                                    text_snippet=generate_snippet(
                                        ef.raw_field_value, survey_clean
                                    ),
                                    score=80.0,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_survey = True
                            break
                if not matched_survey:
                    continue  # Required filter not met

            # B. Patta Number Filter
            if patta_clean:
                matched_patta = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key in ("PATTA_NUMBER", "PATTA")
                        and patta_clean.lower() in vf.verified_value.lower()
                    ):
                        doc_hits.append(
                            SearchHit(
                                document_id=doc.id,
                                file_number=doc.file_number,
                                original_filename=doc.original_filename,
                                document_type=doc.document_type,
                                processing_status=doc.processing_status,
                                matched_field="PATTA_NUMBER",
                                matched_value=vf.verified_value,
                                matched_field_tier="HUMAN_VERIFIED",
                                is_verified=True,
                                verified_value=vf.verified_value,
                                source_page=1,
                                confidence_score=100.0,
                                text_snippet=generate_snippet(
                                    vf.verified_value, patta_clean
                                ),
                                score=145.0,
                                created_at=doc.created_at,
                                tags=doc_tags,
                            )
                        )
                        matched_patta = True
                        break
                if not matched_patta and not is_verified_only:
                    for ef, page_num in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key in ("PATTA_NUMBER", "PATTA")
                            and patta_clean.lower() in ef.raw_field_value.lower()
                        ):
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field="PATTA_NUMBER",
                                    matched_value=ef.raw_field_value,
                                    matched_field_tier="MACHINE_EXTRACTED",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ef.confidence_score,
                                    text_snippet=generate_snippet(
                                        ef.raw_field_value, patta_clean
                                    ),
                                    score=80.0,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_patta = True
                            break
                if not matched_patta:
                    continue

            # C. Village Filter
            if village_clean:
                matched_village = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key == "VILLAGE"
                        and village_clean.lower() in vf.verified_value.lower()
                    ):
                        doc_hits.append(
                            SearchHit(
                                document_id=doc.id,
                                file_number=doc.file_number,
                                original_filename=doc.original_filename,
                                document_type=doc.document_type,
                                processing_status=doc.processing_status,
                                matched_field="VILLAGE",
                                matched_value=vf.verified_value,
                                matched_field_tier="HUMAN_VERIFIED",
                                is_verified=True,
                                verified_value=vf.verified_value,
                                source_page=1,
                                confidence_score=100.0,
                                text_snippet=generate_snippet(
                                    vf.verified_value, village_clean
                                ),
                                score=140.0,
                                created_at=doc.created_at,
                                tags=doc_tags,
                            )
                        )
                        matched_village = True
                        break
                if not matched_village and not is_verified_only:
                    for ef, page_num in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key == "VILLAGE"
                            and village_clean.lower() in ef.raw_field_value.lower()
                        ):
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field="VILLAGE",
                                    matched_value=ef.raw_field_value,
                                    matched_field_tier="MACHINE_EXTRACTED",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ef.confidence_score,
                                    text_snippet=generate_snippet(
                                        ef.raw_field_value, village_clean
                                    ),
                                    score=75.0,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_village = True
                            break
                if not matched_village:
                    continue

            # D. Taluk Filter
            if taluk_clean:
                matched_taluk = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key == "TALUK"
                        and taluk_clean.lower() in vf.verified_value.lower()
                    ):
                        matched_taluk = True
                        break
                if not matched_taluk and not is_verified_only:
                    for ef, _ in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key == "TALUK"
                            and taluk_clean.lower() in ef.raw_field_value.lower()
                        ):
                            matched_taluk = True
                            break
                if not matched_taluk:
                    continue

            # E. District Filter
            if district_clean:
                matched_district = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key == "DISTRICT"
                        and district_clean.lower() in vf.verified_value.lower()
                    ):
                        matched_district = True
                        break
                if not matched_district and not is_verified_only:
                    for ef, _ in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key == "DISTRICT"
                            and district_clean.lower() in ef.raw_field_value.lower()
                        ):
                            matched_district = True
                            break
                if not matched_district:
                    continue

            # F. State Filter
            if state_clean:
                matched_state = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key == "STATE"
                        and state_clean.lower() in vf.verified_value.lower()
                    ):
                        matched_state = True
                        break
                if not matched_state and not is_verified_only:
                    for ef, _ in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key == "STATE"
                            and state_clean.lower() in ef.raw_field_value.lower()
                        ):
                            matched_state = True
                            break
                if not matched_state:
                    continue

            # G. Owner Name Filter
            if owner_clean:
                matched_owner = False
                for vf in verified_by_doc.get(doc_id, []):
                    if (
                        vf.field_key in ("PATTADAR_NAME", "FATHER_HUSBAND_NAME")
                        and owner_clean.lower() in vf.verified_value.lower()
                    ):
                        doc_hits.append(
                            SearchHit(
                                document_id=doc.id,
                                file_number=doc.file_number,
                                original_filename=doc.original_filename,
                                document_type=doc.document_type,
                                processing_status=doc.processing_status,
                                matched_field=vf.field_key,
                                matched_value=vf.verified_value,
                                matched_field_tier="HUMAN_VERIFIED",
                                is_verified=True,
                                verified_value=vf.verified_value,
                                source_page=1,
                                confidence_score=100.0,
                                text_snippet=generate_snippet(
                                    vf.verified_value, owner_clean
                                ),
                                score=140.0,
                                created_at=doc.created_at,
                                tags=doc_tags,
                            )
                        )
                        matched_owner = True
                        break
                if not matched_owner and not is_verified_only:
                    for ef, page_num in extracted_by_doc.get(doc_id, []):
                        if (
                            ef.field_key in ("PATTADAR_NAME", "FATHER_HUSBAND_NAME")
                            and owner_clean.lower() in ef.raw_field_value.lower()
                        ):
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field=ef.field_key,
                                    matched_value=ef.raw_field_value,
                                    matched_field_tier="MACHINE_EXTRACTED",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ef.confidence_score,
                                    text_snippet=generate_snippet(
                                        ef.raw_field_value, owner_clean
                                    ),
                                    score=75.0,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_owner = True
                            break
                if not matched_owner:
                    continue

            # D. General Free-Text Query (q)
            if q_clean:
                matched_q = False

                # 1. Check Document Metadata (Filename / File Number)
                if q_clean.lower() in doc.original_filename.lower():
                    doc_hits.append(
                        SearchHit(
                            document_id=doc.id,
                            file_number=doc.file_number,
                            original_filename=doc.original_filename,
                            document_type=doc.document_type,
                            processing_status=doc.processing_status,
                            matched_field="FILENAME",
                            matched_value=doc.original_filename,
                            matched_field_tier="DOCUMENT_METADATA",
                            is_verified=False,
                            verified_value=None,
                            source_page=None,
                            confidence_score=100.0,
                            text_snippet=generate_snippet(
                                doc.original_filename, q_clean
                            ),
                            score=90.0,
                            created_at=doc.created_at,
                            tags=doc_tags,
                        )
                    )
                    matched_q = True

                if doc.file_number and q_clean.lower() in doc.file_number.lower():
                    doc_hits.append(
                        SearchHit(
                            document_id=doc.id,
                            file_number=doc.file_number,
                            original_filename=doc.original_filename,
                            document_type=doc.document_type,
                            processing_status=doc.processing_status,
                            matched_field="FILE_NUMBER",
                            matched_value=doc.file_number,
                            matched_field_tier="DOCUMENT_METADATA",
                            is_verified=False,
                            verified_value=None,
                            source_page=None,
                            confidence_score=100.0,
                            text_snippet=generate_snippet(doc.file_number, q_clean),
                            score=95.0,
                            created_at=doc.created_at,
                            tags=doc_tags,
                        )
                    )
                    matched_q = True

                # 2. Check Human Verified Fields (Highest Priority)
                for vf in verified_by_doc.get(doc_id, []):
                    if q_clean.lower() in vf.verified_value.lower():
                        doc_hits.append(
                            SearchHit(
                                document_id=doc.id,
                                file_number=doc.file_number,
                                original_filename=doc.original_filename,
                                document_type=doc.document_type,
                                processing_status=doc.processing_status,
                                matched_field=vf.field_key,
                                matched_value=vf.verified_value,
                                matched_field_tier="HUMAN_VERIFIED",
                                is_verified=True,
                                verified_value=vf.verified_value,
                                source_page=1,
                                confidence_score=100.0,
                                text_snippet=generate_snippet(
                                    vf.verified_value, q_clean
                                ),
                                score=150.0,
                                created_at=doc.created_at,
                                tags=doc_tags,
                            )
                        )
                        matched_q = True
                        break

                # 3. Check Machine Extracted Fields
                if not matched_q and not is_verified_only:
                    for ef, page_num in extracted_by_doc.get(doc_id, []):
                        if q_clean.lower() in ef.raw_field_value.lower():
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field=ef.field_key,
                                    matched_value=ef.raw_field_value,
                                    matched_field_tier="MACHINE_EXTRACTED",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ef.confidence_score,
                                    text_snippet=generate_snippet(
                                        ef.raw_field_value, q_clean
                                    ),
                                    score=80.0,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_q = True
                            break

                # 4. Check Raw OCR Text Streams (Multi-lingual full text matching)
                if not matched_q and not is_verified_only:
                    for ocr_res, page_num in ocr_by_doc.get(doc_id, []):
                        if (
                            ocr_res.extracted_raw_text
                            and q_clean.lower() in ocr_res.extracted_raw_text.lower()
                        ):
                            doc_hits.append(
                                SearchHit(
                                    document_id=doc.id,
                                    file_number=doc.file_number,
                                    original_filename=doc.original_filename,
                                    document_type=doc.document_type,
                                    processing_status=doc.processing_status,
                                    matched_field="RAW_OCR",
                                    matched_value=q_clean,
                                    matched_field_tier="RAW_OCR",
                                    is_verified=False,
                                    verified_value=None,
                                    source_page=page_num,
                                    confidence_score=ocr_res.average_confidence,
                                    text_snippet=generate_snippet(
                                        ocr_res.extracted_raw_text, q_clean
                                    ),
                                    score=60.0
                                    + (ocr_res.average_confidence or 0.0) * 0.2,
                                    created_at=doc.created_at,
                                    tags=doc_tags,
                                )
                            )
                            matched_q = True
                            break

                if not matched_q:
                    continue  # q was specified but nothing matched

            # If no filters specified at all, return document entry as general hit
            if not doc_hits and not (
                q_clean or survey_clean or village_clean or owner_clean
            ):
                doc_hits.append(
                    SearchHit(
                        document_id=doc.id,
                        file_number=doc.file_number,
                        original_filename=doc.original_filename,
                        document_type=doc.document_type,
                        processing_status=doc.processing_status,
                        matched_field="DOCUMENT",
                        matched_value=doc.original_filename,
                        matched_field_tier="DOCUMENT_METADATA",
                        is_verified=doc.processing_status == "VERIFIED",
                        verified_value=None,
                        source_page=None,
                        confidence_score=None,
                        text_snippet=doc.original_filename,
                        score=50.0,
                        created_at=doc.created_at,
                        tags=doc_tags,
                    )
                )

            if doc_hits:
                hits_by_doc[doc_id] = doc_hits

        # Flatten hits (take the highest scoring hit per document)
        flattened_hits: List[SearchHit] = []
        for d_id, hits in hits_by_doc.items():
            hits.sort(key=lambda h: h.score, reverse=True)
            flattened_hits.append(hits[0])

        # 3. Sort hits
        if sort_by == "created_at_desc":
            flattened_hits.sort(key=lambda h: h.created_at, reverse=True)
        elif sort_by == "created_at_asc":
            flattened_hits.sort(key=lambda h: h.created_at, reverse=False)
        elif sort_by == "filename_asc":
            flattened_hits.sort(
                key=lambda h: h.original_filename.lower(), reverse=False
            )
        elif sort_by == "filename_desc":
            flattened_hits.sort(key=lambda h: h.original_filename.lower(), reverse=True)
        else:  # "relevance"
            flattened_hits.sort(key=lambda h: (h.score, h.created_at), reverse=True)

        total_hits = len(flattened_hits)
        paginated_hits = flattened_hits[skip : skip + limit]

        return paginated_hits, total_hits

    async def get_suggestions(
        self, prefix: str, limit: int = 10
    ) -> List[SearchSuggestionItem]:
        """Generate prefix autocomplete suggestions across survey numbers, villages, owners, and tags."""
        if not prefix or len(prefix.strip()) < 1:
            return []

        clean_p = prefix.strip()
        suggestions: List[SearchSuggestionItem] = []
        seen_texts: Set[str] = set()

        # 1. Survey Numbers (from VerifiedField and ExtractedField)
        vf_survey_stmt = (
            select(VerifiedField.verified_value, func.count(VerifiedField.document_id))
            .where(
                VerifiedField.field_key.in_(
                    [
                        "SURVEY_NUMBER",
                        "SUBDIVISION",
                        "SURVEY_SUBDIVISION",
                        "PATTA_NUMBER",
                    ]
                ),
                VerifiedField.verified_value.ilike(f"{clean_p}%"),
            )
            .group_by(VerifiedField.verified_value)
            .limit(limit)
        )
        vf_surveys = await self.session.execute(vf_survey_stmt)
        for val, cnt in vf_surveys.all():
            if val not in seen_texts:
                seen_texts.add(val)
                suggestions.append(
                    SearchSuggestionItem(
                        text=val, category="SURVEY_NUMBER", document_count=cnt
                    )
                )

        # 2. Villages
        vf_village_stmt = (
            select(VerifiedField.verified_value, func.count(VerifiedField.document_id))
            .where(
                VerifiedField.field_key == "VILLAGE",
                VerifiedField.verified_value.ilike(f"{clean_p}%"),
            )
            .group_by(VerifiedField.verified_value)
            .limit(limit)
        )
        vf_villages = await self.session.execute(vf_village_stmt)
        for val, cnt in vf_villages.all():
            if val not in seen_texts:
                seen_texts.add(val)
                suggestions.append(
                    SearchSuggestionItem(
                        text=val, category="VILLAGE", document_count=cnt
                    )
                )

        # 3. Owner / Pattadar Names
        vf_owner_stmt = (
            select(VerifiedField.verified_value, func.count(VerifiedField.document_id))
            .where(
                VerifiedField.field_key.in_(["PATTADAR_NAME", "FATHER_HUSBAND_NAME"]),
                VerifiedField.verified_value.ilike(f"{clean_p}%"),
            )
            .group_by(VerifiedField.verified_value)
            .limit(limit)
        )
        vf_owners = await self.session.execute(vf_owner_stmt)
        for val, cnt in vf_owners.all():
            if val not in seen_texts:
                seen_texts.add(val)
                suggestions.append(
                    SearchSuggestionItem(
                        text=val, category="OWNER_NAME", document_count=cnt
                    )
                )

        # 4. Tags
        tag_stmt = (
            select(DocumentTag.tag_name, func.count(DocumentTag.document_id))
            .where(DocumentTag.tag_name.ilike(f"{clean_p}%"))
            .group_by(DocumentTag.tag_name)
            .limit(limit)
        )
        tag_res = await self.session.execute(tag_stmt)
        for val, cnt in tag_res.all():
            if val not in seen_texts:
                seen_texts.add(val)
                suggestions.append(
                    SearchSuggestionItem(text=val, category="TAG", document_count=cnt)
                )

        return suggestions[:limit]
