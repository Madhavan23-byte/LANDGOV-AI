"""
LandGov AI — Module 2 Lineage Service.

Orchestrator for property title lineage analysis:
- Candidate relationship synthesis
- Filtered multi-relational graph generation
- Human reviewer adjudication (ACCEPTED, REJECTED, DISPUTED)
- Gap and discrepancy evaluation

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.4)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.3)
"""

import datetime
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, LandGovError
from app.models.module2.lineage import LineageRelationship
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.services.lineage_engine import LineageRelationshipEngine, LineageSynthesizeResult
from app.services.lineage_gap_detector import GapFinding, LineageGapDetector
from app.services.lineage_graph import LineageGraph, LineageGraphBuilder


class LineageService:
    """High-level application service orchestrating lineage analysis and review."""

    VALID_DECISIONS = frozenset({"ACCEPTED", "REJECTED", "DISPUTED", "PROPOSED", "ALTERNATIVE"})

    def __init__(
        self,
        db: AsyncSession,
        property_repo: PropertyRepository,
        instrument_repo: InstrumentRepository,
        lineage_repo: LineageRepository,
        engine: Optional[LineageRelationshipEngine] = None,
        graph_builder: Optional[LineageGraphBuilder] = None,
        gap_detector: Optional[LineageGapDetector] = None,
    ) -> None:
        self._db = db
        self._property_repo = property_repo
        self._instrument_repo = instrument_repo
        self._lineage_repo = lineage_repo
        self._gap_detector = gap_detector or LineageGapDetector()
        self._graph_builder = graph_builder or LineageGraphBuilder()
        self._engine = engine or LineageRelationshipEngine(
            property_repo=property_repo,
            instrument_repo=instrument_repo,
            lineage_repo=lineage_repo,
            gap_detector=self._gap_detector,
        )

    async def synthesize_lineage(
        self,
        property_id: uuid.UUID,
        search_window_years: int = 30,
        reference_date: Optional[datetime.date] = None,
        extent_discrepancy_threshold: Optional[Decimal] = None,
        proceeding_status: Optional[str] = None,
        proceeding_filing_date: Optional[datetime.date] = None,
        guideline_context: Optional[Dict[str, Any]] = None,
        proceeding_disposal_date: Optional[datetime.date] = None,
        proceeding_evidence: Optional[Dict[str, Any]] = None,
    ) -> LineageSynthesizeResult:
        """
        Synthesize candidate lineage relationships for a property parcel.

        Args:
            property_id: Cadastral land parcel UUID.
            search_window_years: Historical evaluation window in years (default: 30).
            reference_date: Cutoff date for evaluation.
            extent_discrepancy_threshold: Configurable percentage threshold for area discrepancies.
            proceeding_status: BSA Sec 170(2) transitional context (PENDING_IMMEDIATELY_BEFORE_2024_07_01 / INITIATED_ON_OR_AFTER_2024_07_01).
            proceeding_filing_date: Filing date of relevant proceeding.
            guideline_context: Institutional search practice metadata.
            proceeding_disposal_date: Disposal/conclusion date of proceeding if concluded.
            proceeding_evidence: Detailed provenance metadata for proceeding and classification.

        Returns:
            LineageSynthesizeResult with newly created candidate edges and detected gaps.

        Raises:
            EntityNotFoundError: If property_id does not exist.
        """
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        return await self._engine.synthesize_relationships(
            property_id=property_id,
            search_window_years=search_window_years,
            reference_date=reference_date,
            extent_discrepancy_threshold=extent_discrepancy_threshold,
            proceeding_status=proceeding_status,
            proceeding_filing_date=proceeding_filing_date,
            guideline_context=guideline_context,
            proceeding_disposal_date=proceeding_disposal_date,
            proceeding_evidence=proceeding_evidence,
        )

    async def get_lineage_graph(
        self,
        property_id: uuid.UUID,
        search_window_years: int = 30,
        branch_id: str = "ALL",
        include_rejected: bool = False,
    ) -> LineageGraph:
        """
        Retrieve the structured lineage graph for a property parcel.

        Args:
            property_id: Cadastral land parcel UUID.
            search_window_years: Historical evaluation window in years (default: 30).
            branch_id: Filter by branch identifier ("ALL", "MAIN", "BRANCH_A", etc.).
            include_rejected: Whether to include rejected hypotheses.

        Returns:
            LineageGraph data container.

        Raises:
            EntityNotFoundError: If property_id does not exist.
        """
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        transactions = await self._lineage_repo.get_transactions_by_property(property_id)
        instrument_ids = [t.legal_instrument_id for t in transactions]
        parties = await self._lineage_repo.get_parties_by_instrument_ids(instrument_ids)
        relationships = await self._lineage_repo.get_relationships_by_property(property_id)

        return self._graph_builder.build_graph(
            property_id=property_id,
            parties=parties,
            relationships=relationships,
            transactions=transactions,
            search_window_years=search_window_years,
            branch_id=branch_id,
            include_rejected=include_rejected,
        )

    async def adjudicate_relationship(
        self,
        property_id: uuid.UUID,
        relationship_id: uuid.UUID,
        decision: str,
        reviewer_notes: str,
        reviewer_user_id: uuid.UUID,
        interpretation_branch_id: Optional[str] = None,
    ) -> LineageRelationship:
        """
        Adjudicate a proposed lineage relationship edge.

        Args:
            property_id: Cadastral land parcel UUID.
            relationship_id: LineageRelationship UUID to adjudicate.
            decision: Target status (ACCEPTED, REJECTED, DISPUTED, PROPOSED, ALTERNATIVE).
            reviewer_notes: Written justification from the reviewer (mandatory).
            reviewer_user_id: User UUID of the reviewing officer.
            interpretation_branch_id: Optional branch label (e.g. MAIN, BRANCH_A).

        Returns:
            Updated LineageRelationship domain entity.

        Raises:
            EntityNotFoundError: If relationship_id does not exist or does not match property_id.
            LandGovError: If validation fails or reviewer_notes is empty.
        """
        dec = decision.strip().upper()
        if dec not in self.VALID_DECISIONS:
            raise LandGovError(
                code="INVALID_ADJUDICATION_DECISION",
                message=f"Decision '{decision}' is invalid. Allowed: {sorted(self.VALID_DECISIONS)}",
                status_code=400,
            )

        if not reviewer_notes or not reviewer_notes.strip():
            raise LandGovError(
                code="MANDATORY_REVIEWER_NOTES",
                message="Reviewer notes are mandatory when adjudicating lineage relationships.",
                status_code=400,
            )

        rel = await self._lineage_repo.get_relationship_by_id(relationship_id)
        if not rel or rel.property_id != property_id:
            raise EntityNotFoundError(
                entity="LineageRelationship",
                entity_id=str(relationship_id),
            )

        # Update relationship status and reviewer metadata
        rel.hypothesis_status = dec
        if interpretation_branch_id:
            rel.interpretation_branch_id = interpretation_branch_id.strip()
        rel.reviewer_notes = reviewer_notes.strip()
        rel.reviewer_user_id = reviewer_user_id
        rel.reviewed_at = datetime.datetime.now(datetime.timezone.utc)

        return await self._lineage_repo.update_relationship(rel)

    async def get_gap_findings(
        self,
        property_id: uuid.UUID,
        search_window_years: int = 30,
        reference_date: Optional[datetime.date] = None,
        extent_discrepancy_threshold: Optional[Decimal] = None,
        proceeding_status: Optional[str] = None,
        proceeding_filing_date: Optional[datetime.date] = None,
        guideline_context: Optional[Dict[str, Any]] = None,
        proceeding_disposal_date: Optional[datetime.date] = None,
        proceeding_evidence: Optional[Dict[str, Any]] = None,
    ) -> List[GapFinding]:
        """
        Evaluate and return all title gap findings for a property.

        Args:
            property_id: Cadastral land parcel UUID.
            search_window_years: Investigation search window in years (default: 30).
            reference_date: Cutoff date.
            extent_discrepancy_threshold: Configurable percentage threshold for area discrepancies.
            proceeding_status: Legal proceeding status under BSA 2023 Sec 170(2).
            proceeding_filing_date: Filing date of relevant proceeding.
            guideline_context: Institutional search practice metadata.
            proceeding_disposal_date: Disposal/conclusion date of proceeding if concluded.
            proceeding_evidence: Detailed provenance metadata for proceeding and classification.

        Returns:
            List of GapFinding objects.
        """
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        transactions = await self._lineage_repo.get_transactions_by_property(property_id)
        transactions = sorted(transactions, key=lambda t: t.transaction_date)

        instrument_ids = [t.legal_instrument_id for t in transactions]
        parties = await self._lineage_repo.get_parties_by_instrument_ids(instrument_ids)
        party_name_map = {str(p.id): p.full_name for p in parties}
        relationships = await self._lineage_repo.get_relationships_by_property(property_id)

        search_window_findings = self._gap_detector.evaluate_search_window(
            transactions=transactions,
            search_window_years=search_window_years,
            reference_date=reference_date,
            proceeding_status=proceeding_status,
            proceeding_filing_date=proceeding_filing_date,
            guideline_context=guideline_context,
            proceeding_disposal_date=proceeding_disposal_date,
            proceeding_evidence=proceeding_evidence,
        )
        missing_link_findings = self._gap_detector.detect_missing_links(
            transactions=transactions,
            party_name_map=party_name_map,
        )
        tx_by_id = {str(t.id): t for t in transactions}
        chrono_findings = self._gap_detector.detect_chronological_conflicts(
            relationships=relationships,
            transactions_by_id=tx_by_id,
        )
        share_findings = self._gap_detector.detect_share_inconsistencies(
            transactions=transactions,
            party_name_map=party_name_map,
        )
        extent_findings = self._gap_detector.detect_extent_inflation(
            transactions=transactions,
            threshold_percent=extent_discrepancy_threshold,
        )
        cycle_findings = self._gap_detector.detect_cycles_and_competing(
            relationships=relationships,
            party_name_map=party_name_map,
        )

        return (
            search_window_findings
            + missing_link_findings
            + chrono_findings
            + share_findings
            + extent_findings
            + cycle_findings
        )
