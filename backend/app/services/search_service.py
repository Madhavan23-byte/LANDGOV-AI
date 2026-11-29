"""
LandGov AI — Search and Document Organization Service.

Orchestrates:
- Multi-criteria discovery across metadata, OCR full-text, and verified land entities
- Multi-lingual full-text search across English, Tamil, and Hindi Unicode text
- Contextual snippet highlighting with <b>query</b> markers
- Autocomplete search suggestions across surveys, villages, owners, and tags
- Document tagging and organizational collections with immutable audit logging
- Role-Based Access Control (RBAC) ensuring unprivileged actors cannot alter collections

References:
    - Phase 0: docs/phase-0/api_specification.md (Section 5.1)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-015, FR-016)
    - Phase 0: docs/phase-0/database_design.md (Section 3.12)
"""

from datetime import datetime
import math
import re
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, PermissionDeniedError
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.search_repo import SearchRepository, TagRepository
from app.schemas.search import (
    DocumentTagsResponse,
    SearchResponse,
    SearchSuggestionsResponse,
    SystemTagsResponse,
    TagCreateRequest,
)

# Tag naming regex: lowercase alphanumeric, dashes, underscores, spaces
TAG_PATTERN = re.compile(r"^[\w\s-]+$", re.UNICODE)
TAG_WRITE_ROLES = {"ADMIN", "REVENUE_OFFICER", "REVIEWER"}


class SearchService:
    """Business service governing unified search and organizational tagging."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.search_repo = SearchRepository(session)
        self.tag_repo = TagRepository(session)
        self.doc_repo = DocumentRepository(session)
        self.audit_repo = AuditLogRepository(session)

    def _ensure_active_user(self, user: User, action: str = "search") -> None:
        """Validate user active status."""
        if not user.is_active:
            raise PermissionDeniedError(
                role=user.role,
                action=action,
                message="User account is deactivated.",
            )

    def _ensure_tag_write_permission(
        self, user: User, action: str = "manage_tags"
    ) -> None:
        """Validate that user has write privileges for document tags."""
        self._ensure_active_user(user, action)
        if user.role.upper() not in TAG_WRITE_ROLES:
            raise PermissionDeniedError(
                role=user.role,
                action=action,
                message=f"User role '{user.role}' is not authorized to {action}. Allowed roles: ADMIN, REVENUE_OFFICER, REVIEWER.",
            )

    async def search(
        self,
        current_user: User,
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
        page: int = 1,
        page_size: int = 20,
    ) -> SearchResponse:
        """Execute multi-criteria search with evidentiary provenance and pagination."""
        self._ensure_active_user(current_user, action="search")

        page_num = max(1, page)
        limit = min(100, max(1, page_size))
        skip = (page_num - 1) * limit

        hits, total_hits = await self.search_repo.search(
            q=q,
            survey_no=survey_no,
            patta_no=patta_no,
            village=village,
            taluk=taluk,
            district=district,
            state=state,
            owner_name=owner_name,
            status=status,
            document_type=document_type,
            source_id=source_id,
            date_from=date_from,
            date_to=date_to,
            tag=tag,
            is_verified_only=is_verified_only,
            sort_by=sort_by,
            skip=skip,
            limit=limit,
        )

        total_pages = max(1, math.ceil(total_hits / limit)) if total_hits > 0 else 1

        filters_applied: Dict[str, Any] = {}
        if q:
            filters_applied["q"] = q
        if survey_no:
            filters_applied["survey_no"] = survey_no
        if patta_no:
            filters_applied["patta_no"] = patta_no
        if village:
            filters_applied["village"] = village
        if taluk:
            filters_applied["taluk"] = taluk
        if district:
            filters_applied["district"] = district
        if state:
            filters_applied["state"] = state
        if owner_name:
            filters_applied["owner_name"] = owner_name
        if status:
            filters_applied["status"] = status
        if document_type:
            filters_applied["document_type"] = document_type
        if source_id:
            filters_applied["source_id"] = str(source_id)
        if date_from:
            filters_applied["date_from"] = date_from.isoformat()
        if date_to:
            filters_applied["date_to"] = date_to.isoformat()
        if tag:
            filters_applied["tag"] = tag
        if is_verified_only:
            filters_applied["is_verified_only"] = is_verified_only
        filters_applied["sort_by"] = sort_by

        return SearchResponse(
            query=q,
            total_hits=total_hits,
            page=page_num,
            page_size=limit,
            total_pages=total_pages,
            hits=hits,
            filters_applied=filters_applied,
        )

    async def get_suggestions(
        self,
        prefix: str,
        current_user: User,
        limit: int = 10,
    ) -> SearchSuggestionsResponse:
        """Fetch prefix autocomplete suggestions."""
        self._ensure_active_user(current_user, action="get_suggestions")

        suggestions = await self.search_repo.get_suggestions(prefix=prefix, limit=limit)
        return SearchSuggestionsResponse(query=prefix, suggestions=suggestions)

    async def add_document_tags(
        self,
        document_id: uuid.UUID,
        request: TagCreateRequest,
        current_user: User,
    ) -> DocumentTagsResponse:
        """Assign one or more tags to a document idempotently."""
        self._ensure_tag_write_permission(current_user, action="add_tags")

        doc = await self.doc_repo.get_by_id(document_id)
        if not doc:
            raise EntityNotFoundError("Document", str(document_id))

        tags_to_add: List[str] = []
        if request.tag_name:
            tags_to_add.append(request.tag_name)
        if request.tags:
            tags_to_add.extend(request.tags)

        added_tags: List[str] = []
        for t in tags_to_add:
            clean = t.strip().lower()
            if not clean or len(clean) > 50:
                continue
            if not TAG_PATTERN.match(clean):
                continue
            await self.tag_repo.add_tag(
                document_id=document_id, tag_name=clean, user_id=current_user.id
            )
            added_tags.append(clean)

        if added_tags:
            await self.audit_repo.log_event(
                action="DOCUMENT_TAGGED",
                target_entity="document",
                target_entity_id=document_id,
                actor_user_id=current_user.id,
                payload_after={"tags_added": added_tags},
            )

        all_tags = await self.tag_repo.get_tags_for_document(document_id)
        return DocumentTagsResponse(
            document_id=document_id,
            total_tags=len(all_tags),
            tags=all_tags,
        )

    async def remove_document_tag(
        self,
        document_id: uuid.UUID,
        tag_name: str,
        current_user: User,
    ) -> DocumentTagsResponse:
        """Remove a tag from a document."""
        self._ensure_tag_write_permission(current_user, action="remove_tag")

        doc = await self.doc_repo.get_by_id(document_id)
        if not doc:
            raise EntityNotFoundError("Document", str(document_id))

        clean = tag_name.strip().lower()
        removed = await self.tag_repo.remove_tag(
            document_id=document_id, tag_name=clean
        )
        if not removed:
            raise EntityNotFoundError("DocumentTag", f"{document_id}/{clean}")

        await self.audit_repo.log_event(
            action="DOCUMENT_UNTAGGED",
            target_entity="document",
            target_entity_id=document_id,
            actor_user_id=current_user.id,
            payload_after={"tag_removed": clean},
        )

        all_tags = await self.tag_repo.get_tags_for_document(document_id)
        return DocumentTagsResponse(
            document_id=document_id,
            total_tags=len(all_tags),
            tags=all_tags,
        )

    async def get_document_tags(
        self,
        document_id: uuid.UUID,
        current_user: User,
    ) -> DocumentTagsResponse:
        """Retrieve all tags associated with a document."""
        self._ensure_active_user(current_user, action="get_document_tags")

        doc = await self.doc_repo.get_by_id(document_id)
        if not doc:
            raise EntityNotFoundError("Document", str(document_id))

        tags = await self.tag_repo.get_tags_for_document(document_id)
        return DocumentTagsResponse(
            document_id=document_id,
            total_tags=len(tags),
            tags=tags,
        )

    async def get_system_tags(
        self,
        current_user: User,
    ) -> SystemTagsResponse:
        """Retrieve all distinct tags in the registry with usage metrics."""
        self._ensure_active_user(current_user, action="get_system_tags")

        tag_summaries = await self.tag_repo.get_all_system_tags()
        return SystemTagsResponse(
            total_distinct_tags=len(tag_summaries),
            tags=tag_summaries,
        )
