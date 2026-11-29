"""
LandGov AI — Module 2 Instrument Ingestion Service.

Coordinates the creation of LegalInstrument, InstrumentParty, PropertySchedule,
InstrumentProperty and candidate RecordedTransaction records from an
InstrumentLinkRequest submitted by an authorised reviewer.

Design constraints enforced here:
  - document_id must reference an existing Module 1 document.
  - property_id must reference an existing registered property.
  - Canonical party matching is NEVER performed automatically; all parties
    are created with canonical_match_status = "UNLINKED".
  - PII (PAN, Aadhaar) is masked before any persistence.
  - Mortgage, lease and other non-transfer instruments are NEVER recorded as
    ownership transfers.
  - RecordedTransaction.property_id is NOT NULL — at least one resolved property
    must exist.
  - Idempotent: duplicate (document_number, sro_name, execution_date) returns
    the existing instrument rather than raising a conflict error.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.3–4.6)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.2)
"""

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, LandGovError
from app.models.module2.instrument import (
    InstrumentParty,
    InstrumentProperty,
    LegalInstrument,
    PropertySchedule,
)
from app.models.module2.transaction import RecordedTransaction
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.instrument import (
    InstrumentLinkRequest,
    RecitalReferenceSchema,
)
from app.services.area_converter import AreaExtentConverter
from app.services.instrument_classification_service import InstrumentClassificationService
from app.services.pii_masking import PiiMaskingService
from app.services.recital_clause_parser import RecitalClauseParser


# ---------------------------------------------------------------------------
# Result Data Class
# ---------------------------------------------------------------------------


@dataclass
class InstrumentIngestionResult:
    """Result returned by InstrumentIngestionService.ingest_instrument()."""

    instrument: LegalInstrument
    synthesized_transaction_id: Optional[uuid.UUID]
    recital_references: List[RecitalReferenceSchema] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    is_new: bool = True


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class InstrumentIngestionService:
    """
    Orchestrates legal instrument ingestion from a verified Module 1 document.

    Dependencies are injected; no singletons are used.
    """

    def __init__(
        self,
        db: AsyncSession,
        property_repo: PropertyRepository,
        instrument_repo: InstrumentRepository,
        classification_service: InstrumentClassificationService,
        pii_masking_service: PiiMaskingService,
        recital_parser: RecitalClauseParser,
        area_converter: AreaExtentConverter,
    ) -> None:
        self._db = db
        self._property_repo = property_repo
        self._instrument_repo = instrument_repo
        self._classifier = classification_service
        self._pii = pii_masking_service
        self._recital_parser = recital_parser
        self._area_converter = area_converter

    async def ingest_instrument(
        self,
        request: InstrumentLinkRequest,
        actor_user_id: uuid.UUID,
    ) -> InstrumentIngestionResult:
        """
        Ingest a legal instrument from a Module 1 document.

        Steps:
          1. Validate property and document exist.
          2. Check idempotency (duplicate key returns existing).
          3. Classify instrument type.
          4. Create LegalInstrument.
          5. Create InstrumentParty records with PII masking.
          6. Create PropertySchedule (with area unit conversion).
          7. Link additional properties via InstrumentProperty junction.
          8. Synthesise candidate RecordedTransaction (non-transfer types
             are recorded correctly — mortgages as MORTGAGE_CREATION etc.).
          9. Parse recital references.

        Args:
            request: Validated InstrumentLinkRequest.
            actor_user_id: UUID of the authenticated user performing ingestion.

        Returns:
            InstrumentIngestionResult with the persisted instrument and metadata.

        Raises:
            EntityNotFoundError: If property_id or document_id do not exist.
            LandGovError: For other validation failures.
        """
        warnings: List[str] = []

        # ------------------------------------------------------------------
        # Step 1: Validate property and document exist
        # ------------------------------------------------------------------
        primary_property = await self._property_repo.get_by_id(request.property_id)
        if not primary_property:
            raise EntityNotFoundError(
                entity="Property",
                entity_id=str(request.property_id),
            )

        document = await self._validate_document(request.document_id)
        if document is None:
            raise EntityNotFoundError(
                entity="Document",
                entity_id=str(request.document_id),
            )

        # Validate additional properties
        for extra_prop_id in request.additional_property_ids:
            extra_prop = await self._property_repo.get_by_id(extra_prop_id)
            if not extra_prop:
                raise EntityNotFoundError(
                    entity="Property",
                    entity_id=str(extra_prop_id),
                )

        # ------------------------------------------------------------------
        # Step 2: Idempotency check
        # ------------------------------------------------------------------
        existing = await self._instrument_repo.find_by_unique_key(
            document_number=request.document_number,
            sro_name=request.sro_name,
            execution_date=request.execution_date,
        )
        if existing:
            # Return existing without re-creating anything
            tx_id = (
                existing.recorded_transactions[0].id
                if existing.recorded_transactions
                else None
            )
            return InstrumentIngestionResult(
                instrument=existing,
                synthesized_transaction_id=tx_id,
                recital_references=[],
                warnings=["Instrument with this document_number/sro_name/execution_date already exists. Returning existing record."],
                is_new=False,
            )

        # ------------------------------------------------------------------
        # Step 3: Classify instrument
        # ------------------------------------------------------------------
        classification = self._classifier.classify(request.instrument_type)
        if classification.transaction_type is None:
            warnings.append(
                f"Instrument type '{request.instrument_type}' does not produce a "
                f"RecordedTransaction (evidential document only)."
            )

        # ------------------------------------------------------------------
        # Step 4: Create LegalInstrument
        # ------------------------------------------------------------------
        # For multi-property deeds, leave property_id NULL if additional props also listed
        # For single-property deeds, set property_id directly
        primary_prop_id = request.property_id

        instrument = LegalInstrument(
            property_id=primary_prop_id,
            document_id=request.document_id,
            instrument_type=request.instrument_type,
            registration_status=request.registration_status,
            document_number=request.document_number.strip(),
            book_number=request.book_number,
            sro_name=request.sro_name.strip(),
            sro_code=request.sro_code,
            execution_date=request.execution_date,
            registration_date=request.registration_date,
            consideration_amount=request.consideration_amount,
            market_value=request.market_value,
            stamp_duty_paid=request.stamp_duty_paid,
            recitals_summary=request.recitals_summary,
            is_verified=False,
        )
        instrument = await self._instrument_repo.create_instrument(instrument)

        # ------------------------------------------------------------------
        # Step 5: Create InstrumentParty records
        # ------------------------------------------------------------------
        created_parties: List[InstrumentParty] = []
        expected_executant_roles, expected_claimant_roles = (
            classification.expected_executant_roles,
            classification.expected_claimant_roles,
        )
        all_expected = set(expected_executant_roles + expected_claimant_roles)

        for party_req in request.parties:
            # Warn on unexpected party roles (guidance, not error)
            if all_expected and party_req.party_role not in all_expected:
                warnings.append(
                    f"Party role '{party_req.party_role}' is unexpected for "
                    f"instrument type '{request.instrument_type}'. "
                    f"Expected: {all_expected}. Recorded as-is."
                )

            # Mask PII
            id_proof_type, id_proof_masked = self._resolve_pii(party_req)

            party = InstrumentParty(
                legal_instrument_id=instrument.id,
                canonical_party_id=None,
                canonical_match_status="UNLINKED",   # NEVER auto-merge
                canonical_match_basis=None,
                canonical_confidence_score=None,
                canonical_reviewed_by_user_id=None,
                canonical_reviewed_at=None,
                canonical_review_notes=None,
                party_role=party_req.party_role,
                party_order=party_req.party_order,
                full_name=party_req.full_name.strip(),
                alias_names=party_req.alias_names or [],
                relation_type=party_req.relation_type,
                relative_name=party_req.relative_name,
                address=party_req.address,
                id_proof_type=id_proof_type,
                id_proof_masked=id_proof_masked,
                is_minor=party_req.is_minor,
                guardian_name=party_req.guardian_name,
                share_fraction=party_req.share_fraction,
            )
            party = await self._instrument_repo.create_party(party)
            created_parties.append(party)

        # ------------------------------------------------------------------
        # Step 6: Create PropertySchedule
        # ------------------------------------------------------------------
        if request.schedule:
            sched_req = request.schedule
            # Compute sq meters if not provided
            if sched_req.extent_sq_meters is not None:
                sq_m = sched_req.extent_sq_meters
            else:
                try:
                    sq_m = self._area_converter.convert_to_sq_meters(
                        sched_req.extent_stated, sched_req.unit_of_measure
                    )
                except ValueError as exc:
                    raise LandGovError(
                        code="INVALID_AREA_UNIT",
                        message=str(exc),
                        status_code=400,
                    ) from exc

            schedule = PropertySchedule(
                legal_instrument_id=instrument.id,
                property_id=request.property_id,
                schedule_designation=sched_req.schedule_designation,
                extent_stated=sched_req.extent_stated,
                unit_of_measure=sched_req.unit_of_measure,
                extent_sq_meters=sq_m,
                north_boundary=sched_req.north_boundary,
                south_boundary=sched_req.south_boundary,
                east_boundary=sched_req.east_boundary,
                west_boundary=sched_req.west_boundary,
                linear_measurements=sched_req.linear_measurements or {},
            )
            await self._instrument_repo.create_schedule(schedule)

        # ------------------------------------------------------------------
        # Step 7: Link additional properties via InstrumentProperty junction
        # ------------------------------------------------------------------
        # Always create a junction record for the primary property too
        all_property_ids = [request.property_id] + list(request.additional_property_ids)
        seen_prop_ids = set()
        for prop_id in all_property_ids:
            if prop_id in seen_prop_ids:
                continue
            seen_prop_ids.add(prop_id)
            ip = InstrumentProperty(
                legal_instrument_id=instrument.id,
                property_id=prop_id,
            )
            await self._instrument_repo.create_instrument_property(ip)

        # ------------------------------------------------------------------
        # Step 8: Synthesise candidate RecordedTransaction
        # ------------------------------------------------------------------
        tx_id: Optional[uuid.UUID] = None
        if classification.transaction_type:
            # Determine executant and claimant party UUIDs
            executant_ids = [
                str(p.id)
                for p in created_parties
                if p.party_role in classification.expected_executant_roles
            ]
            claimant_ids = [
                str(p.id)
                for p in created_parties
                if p.party_role in classification.expected_claimant_roles
            ]

            # Fallback: if roles don't map cleanly, treat first party as executant
            if not executant_ids and created_parties:
                executant_ids = [str(created_parties[0].id)]
                warnings.append(
                    "No parties matched expected executant roles; first party used as executant in transaction."
                )

            # Determine transaction date (prefer execution_date)
            tx_date = request.execution_date

            # Determine share_affected: sum of executant shares, capped at 1.0
            executant_share = sum(
                p.share_fraction
                for p in created_parties
                if p.party_role in classification.expected_executant_roles
            )
            if executant_share <= 0 or executant_share > 1:
                executant_share = Decimal("1.0000")

            tx = RecordedTransaction(
                property_id=request.property_id,
                legal_instrument_id=instrument.id,
                transaction_type=classification.transaction_type,
                transaction_date=tx_date,
                primary_executant_ids=executant_ids,
                primary_claimant_ids=claimant_ids,
                share_affected=executant_share,
                consideration_amount=request.consideration_amount,
                transaction_status="EFFECTIVE",
            )
            tx = await self._instrument_repo.create_transaction(tx)
            tx_id = tx.id

        # ------------------------------------------------------------------
        # Step 9: Parse recital references
        # ------------------------------------------------------------------
        recital_refs: List[RecitalReferenceSchema] = []
        if request.recitals_summary:
            parsed = self._recital_parser.parse_recitals(request.recitals_summary)
            recital_refs = [
                RecitalReferenceSchema(
                    prior_doc_number=r.prior_doc_number,
                    prior_doc_type=r.prior_doc_type,
                    prior_sro=r.prior_sro,
                    prior_year=r.prior_year,
                    prior_date=r.prior_date,
                    raw_clause=r.raw_clause,
                    confidence=r.confidence,
                )
                for r in parsed
            ]

        # Reload instrument with fresh relationships
        reloaded = await self._instrument_repo.get_by_id(instrument.id)
        final_instrument = reloaded or instrument

        return InstrumentIngestionResult(
            instrument=final_instrument,
            synthesized_transaction_id=tx_id,
            recital_references=recital_refs,
            warnings=warnings,
            is_new=True,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _validate_document(self, document_id: uuid.UUID):
        """
        Verify the document exists in the Module 1 documents table.

        Returns the Document ORM entity or None.
        """
        from sqlalchemy import select as sa_select

        from app.models.document import Document

        stmt = sa_select(Document).where(Document.id == document_id)
        result = await self._db.execute(stmt)
        return result.scalars().first()

    def _resolve_pii(self, party_req) -> tuple:
        """
        Resolve and mask PII for a party.

        Returns (id_proof_type, id_proof_masked).
        Raw values are discarded after masking.
        """
        if not party_req.id_proof_value:
            # Try auto-detect from full_name or address (unlikely but defensive)
            return (party_req.id_proof_type, None)

        id_proof_type = party_req.id_proof_type
        raw_value = party_req.id_proof_value

        if id_proof_type:
            try:
                masked = self._pii.mask_id_proof_value(id_proof_type, raw_value)
                return (id_proof_type, masked)
            except ValueError:
                # If masking fails (bad format), store type only with no masked value
                return (id_proof_type, None)
        else:
            # Auto-detect type
            detected_type, masked = self._pii.detect_and_mask_id_proof(raw_value)
            return (detected_type, masked)
