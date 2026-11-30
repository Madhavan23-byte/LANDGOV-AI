"""
LandGov AI — Module 2 Multi-Record Reconciliation Subsystem.

Implements the cross-verification and reconciliation engine for Phase 6:
- Deed vs. Revenue (Patta/Khatauni) ownership matching (enforcing Sawarni / Bhimabai principles)
- Extent reconciliation across deed schedules, cadastral survey, and revenue registers
- Boundary consistency checking across successive instruments
- Property identifier disparity detection
- Lineage integrity and rival conveyance detection
- Encumbrance liability cross-checks against subsequent transfers
- Evidence coverage and missing documentary evidence analysis
- Reviewer adjudication, explanations, and immutable audit trails

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.5)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.14)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.5)
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError
from app.models.document import Document
from app.models.module2.encumbrance import EncumbranceRecord
from app.models.module2.instrument import LegalInstrument
from app.models.module2.property import Property
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.module2.transaction import RecordedTransaction
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.schemas.module2.reconciliation import (
    EvidenceCoverageSummary,
    PropertyReconciliationResponse,
    ReconciliationCrossVerifyRequest,
    ReconciliationDiscrepancySummary,
    ReconciliationRecordResponse,
    ReconciliationResolveRequest,
    ReconciliationResolveResponse,
)
from app.services.lineage_graph import LineageGraphBuilder


class ReconciliationService:
    """Core domain service for multi-record reconciliation and cross-verification."""

    def __init__(
        self,
        db: AsyncSession,
        reconciliation_repo: ReconciliationRepository,
        property_repo: PropertyRepository,
        instrument_repo: InstrumentRepository,
        lineage_repo: LineageRepository,
        encumbrance_repo: EncumbranceRepository,
    ) -> None:
        self.db = db
        self._recon_repo = reconciliation_repo
        self._property_repo = property_repo
        self._instrument_repo = instrument_repo
        self._lineage_repo = lineage_repo
        self._encumbrance_repo = encumbrance_repo

    async def cross_verify_property(
        self, property_id: uuid.UUID, request: ReconciliationCrossVerifyRequest
    ) -> PropertyReconciliationResponse:
        """
        Execute comprehensive multi-record cross-verification across deed records,
        administrative revenue registers, cadastral surveys, and encumbrance certificates.
        """
        prop = await self._property_repo.get_by_id(property_id, for_update=True)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        # 1. Fetch domain evidence
        instruments = await self._recon_repo.get_instruments_for_property(property_id)
        revenue_docs = await self._recon_repo.get_revenue_documents_for_property(property_id)
        transactions = await self._lineage_repo.get_transactions_by_property(property_id)
        relationships = await self._lineage_repo.get_relationships_by_property(property_id)
        encumbrances = await self._encumbrance_repo.get_encumbrances_by_property(property_id)

        # 2. Extract parties across instruments for lineage builder
        parties = []
        for inst in instruments:
            parties.extend(inst.parties)

        # 3. Compute presumptive current owners from lineage graph
        graph_builder = LineageGraphBuilder()
        presumptive_owners = graph_builder.compute_presumptive_owners(
            edges=relationships, parties=parties, transactions=transactions
        )

        # 4. In-flight findings collector
        discrepancy_records: List[ReconciliationRecord] = []

        # ----------------------------------------------------------------------
        # A. Deed vs. Revenue (Patta/Khatauni) Ownership Matching
        # ----------------------------------------------------------------------
        if request.check_patta_mutation:
            await self._reconcile_deed_vs_revenue_patta(
                property_id=property_id,
                prop=prop,
                presumptive_owners=presumptive_owners,
                revenue_docs=revenue_docs,
                instruments=instruments,
                collector=discrepancy_records,
            )

        # ----------------------------------------------------------------------
        # B. Extent Reconciliation (Deed vs Cadastral Survey vs Revenue)
        # ----------------------------------------------------------------------
        if request.check_extent:
            await self._reconcile_extents(
                property_id=property_id,
                prop=prop,
                instruments=instruments,
                revenue_docs=revenue_docs,
                threshold=Decimal(str(request.extent_variance_threshold)),
                high_threshold=Decimal(str(request.extent_high_threshold)),
                critical_threshold=Decimal(str(request.extent_critical_threshold)),
                collector=discrepancy_records,
            )

        # ----------------------------------------------------------------------
        # C. Boundary Drift Across Successive Deeds
        # ----------------------------------------------------------------------
        if request.check_boundaries:
            self._reconcile_boundary_drift(
                property_id=property_id,
                instruments=instruments,
                collector=discrepancy_records,
            )

        # ----------------------------------------------------------------------
        # D. Property Identifier / Survey Number Disparities
        # ----------------------------------------------------------------------
        if request.check_identifiers:
            self._reconcile_property_identifiers(
                property_id=property_id,
                prop=prop,
                instruments=instruments,
                collector=discrepancy_records,
            )

        # ----------------------------------------------------------------------
        # E. Lineage Integrity & Rival Conveyance Claims
        # ----------------------------------------------------------------------
        self._reconcile_lineage_integrity(
            property_id=property_id,
            transactions=transactions,
            relationships=relationships,
            instruments=instruments,
            collector=discrepancy_records,
        )

        # ----------------------------------------------------------------------
        # F. Encumbrance Liability Cross-Checks Against Subsequent Transfers
        # ----------------------------------------------------------------------
        if request.check_encumbrances:
            self._reconcile_encumbrance_liabilities(
                property_id=property_id,
                encumbrances=encumbrances,
                transactions=transactions,
                collector=discrepancy_records,
            )

        # ----------------------------------------------------------------------
        # G. Evidence Coverage Analysis
        # ----------------------------------------------------------------------
        coverage_summary = self._analyze_evidence_coverage(
            property_id=property_id,
            instruments=instruments,
            revenue_docs=revenue_docs,
            encumbrances=encumbrances,
            search_window_years=request.search_window_years,
            collector=discrepancy_records,
        )

        # 5. Persist / Update findings idempotently
        persisted_records: List[ReconciliationRecord] = []
        for candidate in discrepancy_records:
            record = await self._persist_or_update_record(candidate)
            persisted_records.append(record)

        # 6. Fetch all current records for property to include historically resolved ones
        all_records = await self._recon_repo.get_by_property(property_id)

        # 7. Build summary metrics
        summary = ReconciliationDiscrepancySummary()
        summary.total = len(all_records)
        for r in all_records:
            sev = r.severity.upper()
            st = r.status.upper()
            if sev == "CRITICAL":
                summary.critical += 1
            elif sev == "HIGH":
                summary.high += 1
            elif sev == "MEDIUM":
                summary.medium += 1
            elif sev == "LOW":
                summary.low += 1

            if st == "UNRESOLVED":
                summary.unresolved += 1
            elif st == "RESOLVED":
                summary.resolved += 1
            elif st == "WAIVED":
                summary.waived += 1
            elif st == "EXPLAINED":
                summary.resolved += 1

            if r.reconciliation_type == "EVIDENCE_COVERAGE":
                summary.missing_evidence_count += 1
            else:
                summary.contradictory_discrepancy_count += 1

        statutory_disclaimers = (
            "STATUTORY RECONCILIATION NOTICE: Cross-verification findings are derived by automated deterministic "
            "comparison between registered instruments, administrative revenue registers, cadastral survey extents, "
            "and encumbrance certificates. Supreme Court doctrine (*Sawarni v. Inder Kaur*, 1996 6 SCC 223; *Bhimabai "
            "Mahadeo Kambekar*, 2019 5 SCC 219) establishes that administrative revenue entries (Patta/Khatauni) do not "
            "confer, extinguish, or alter legal title, but serve purely fiscal purposes for land revenue assessment. "
            "These findings do not constitute legal certification of title, judicial determination of ownership, or "
            "guarantee of boundary accuracy without ground survey (FMB) and legal practitioner examination."
        )

        return PropertyReconciliationResponse(
            property_id=property_id,
            total_discrepancies=summary.total,
            unresolved_count=summary.unresolved,
            resolved_count=summary.resolved,
            waived_count=summary.waived,
            discrepancies=[self._to_record_response(r) for r in all_records],
            discrepancy_summary=summary,
            coverage_summary=coverage_summary,
            statutory_disclaimers=statutory_disclaimers,
        )

    async def get_property_discrepancies(
        self, property_id: uuid.UUID, status: Optional[str] = None
    ) -> List[ReconciliationRecordResponse]:
        """Fetch all reconciliation discrepancy records for a property parcel."""
        records = await self._recon_repo.get_by_property(property_id, status=status)
        return [self._to_record_response(r) for r in records]

    async def get_property_reconciliation(
        self, property_id: uuid.UUID, status: Optional[str] = None
    ) -> PropertyReconciliationResponse:
        """Fetch full reconciliation analysis, discrepancy counts, and coverage for a property parcel."""
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        all_records = await self._recon_repo.get_by_property(property_id)
        instruments = await self._recon_repo.get_instruments_for_property(property_id)
        revenue_docs = await self._recon_repo.get_revenue_documents_for_property(property_id)
        encumbrances = await self._encumbrance_repo.get_encumbrances_by_property(property_id)

        coverage_summary = self._analyze_evidence_coverage(
            property_id=property_id,
            instruments=instruments,
            revenue_docs=revenue_docs,
            encumbrances=encumbrances,
            search_window_years=30,
            collector=[],
        )

        summary = ReconciliationDiscrepancySummary()
        summary.total = len(all_records)
        for r in all_records:
            sev = r.severity.upper()
            st = r.status.upper()
            if sev == "CRITICAL":
                summary.critical += 1
            elif sev == "HIGH":
                summary.high += 1
            elif sev == "MEDIUM":
                summary.medium += 1
            elif sev == "LOW":
                summary.low += 1

            if st == "UNRESOLVED":
                summary.unresolved += 1
            elif st == "RESOLVED":
                summary.resolved += 1
            elif st == "WAIVED":
                summary.waived += 1
            elif st == "EXPLAINED":
                summary.resolved += 1

            if r.reconciliation_type == "EVIDENCE_COVERAGE":
                summary.missing_evidence_count += 1
            else:
                summary.contradictory_discrepancy_count += 1

        filtered = all_records
        if status:
            st_clean = status.strip().upper()
            filtered = [r for r in all_records if r.status.upper() == st_clean]

        statutory_disclaimers = (
            "STATUTORY RECONCILIATION NOTICE: Cross-verification findings are derived by automated deterministic "
            "comparison between registered instruments, administrative revenue registers, cadastral survey extents, "
            "and encumbrance certificates. Supreme Court doctrine (*Sawarni v. Inder Kaur*, 1996 6 SCC 223; *Bhimabai "
            "Mahadeo Kambekar*, 2019 5 SCC 219) establishes that administrative revenue entries (Patta/Khatauni) do not "
            "confer, extinguish, or alter legal title, but serve purely fiscal purposes for land revenue assessment. "
            "These findings do not constitute legal certification of title, judicial determination of ownership, or "
            "guarantee of boundary accuracy without ground survey (FMB) and legal practitioner examination."
        )

        return PropertyReconciliationResponse(
            property_id=property_id,
            total_discrepancies=summary.total,
            unresolved_count=summary.unresolved,
            resolved_count=summary.resolved,
            waived_count=summary.waived,
            discrepancies=[self._to_record_response(r) for r in filtered],
            discrepancy_summary=summary,
            coverage_summary=coverage_summary,
            statutory_disclaimers=statutory_disclaimers,
        )

    async def get_discrepancy_by_id(
        self, discrepancy_id: uuid.UUID
    ) -> ReconciliationRecordResponse:
        """Fetch a specific reconciliation record by ID."""
        record = await self._recon_repo.get_by_id(discrepancy_id)
        if not record:
            raise EntityNotFoundError(entity="ReconciliationRecord", entity_id=str(discrepancy_id))
        return self._to_record_response(record)

    async def resolve_discrepancy(
        self,
        discrepancy_id: uuid.UUID,
        request: ReconciliationResolveRequest,
        reviewer_user_id: uuid.UUID,
    ) -> ReconciliationResolveResponse:
        """
        Adjudicate, explain, or waive a reconciliation discrepancy with mandatory written explanation.
        """
        record = await self._recon_repo.get_by_id(discrepancy_id, for_update=True)
        if not record:
            raise EntityNotFoundError(entity="ReconciliationRecord", entity_id=str(discrepancy_id))

        record.status = request.status
        record.explanation = request.explanation.strip()
        record.resolved_by_user_id = reviewer_user_id
        record.resolved_at = datetime.now(timezone.utc)

        updated = await self._recon_repo.update_record(record)
        return ReconciliationResolveResponse(
            record=self._to_record_response(updated),
            message=f"Discrepancy marked as {request.status} with audit explanation.",
        )

    # ==========================================================================
    # Internal Reconciler Engines
    # ==========================================================================

    async def _reconcile_deed_vs_revenue_patta(
        self,
        property_id: uuid.UUID,
        prop: Property,
        presumptive_owners,
        revenue_docs: List[Document],
        instruments: List[LegalInstrument],
        collector: List[ReconciliationRecord],
    ) -> None:
        """
        DeedRevenueMatcher: Compare registered deed ownership vs. Patta/Khatauni landholders.
        Enforces Sawarni / Bhimabai principles: unmutated transfer flags administrative revenue gap.
        """
        latest_deed = instruments[-1] if instruments else None

        patta_docs = [
            d for d in revenue_docs if d.document_type in ("PATTA_CHITTA", "SETTLEMENT_REGISTER", "REVENUE_MUTATION_ORDER")
        ]

        if not patta_docs:
            return

        for p_doc in patta_docs:
            v_fields = await self._recon_repo.get_verified_fields_for_document(p_doc.id)
            field_map = {f.field_key.lower(): f.verified_value for f in v_fields}

            pattadar = (
                field_map.get("pattadar_name")
                or field_map.get("owner_name")
                or field_map.get("holder_name")
                or field_map.get("khatedar_name")
            )

            if not pattadar:
                continue

            pattadar_norm = pattadar.strip().upper()

            # Compare against presumptive owners from registered title chain
            if presumptive_owners:
                owner_names = [o.party_name.strip().upper() for o in presumptive_owners]
                # Check for match (exact, substring, or token overlap)
                matched = any(
                    self._names_match(pattadar_norm, o_name)
                    for o_name in owner_names
                )

                if not matched:
                    has_disputed = any(getattr(o, "is_disputed", False) for o in presumptive_owners)
                    owner_desc = ", ".join(
                        f"{o.party_name} (share: {getattr(o, 'share', 1.0):.2f}{', DISPUTED' if getattr(o, 'is_disputed', False) else ''})"
                        for o in presumptive_owners
                    )
                    disputed_note = " (including disputed candidate interests)" if has_disputed else ""

                    collector.append(
                        ReconciliationRecord(
                            property_id=property_id,
                            reconciliation_type="DEED_VS_REVENUE_PATTA",
                            discrepancy_category="OWNER_MISMATCH",
                            severity="HIGH",
                            status="UNRESOLVED",
                            legal_instrument_id=latest_deed.id if latest_deed else None,
                            revenue_document_id=p_doc.id,
                            registered_value=owner_desc,
                            revenue_value=pattadar,
                            legal_implication=(
                                f"Candidate lineage analysis identifies presumptive ownership interest in '{owner_desc}'{disputed_note}, "
                                f"whereas administrative Patta/Khatauni record (Doc ID: {p_doc.id}) lists landholder as '{pattadar}'. "
                                "Under settled Supreme Court jurisprudence (*Sawarni v. Inder Kaur*, 1996 6 SCC 223; *Bhimabai Mahadeo Kambekar*, 2019 5 SCC 219), "
                                "administrative revenue mutation entries do not confer or extinguish legal title, and do not judicially establish ownership, "
                                "serving strictly fiscal purposes for land revenue assessment. This variance represents an administrative "
                                "record divergence requiring revenue mutation verification rather than conclusive evidence of title invalidity."
                            ),
                        )
                    )

    async def _reconcile_extents(
        self,
        property_id: uuid.UUID,
        prop: Property,
        instruments: List[LegalInstrument],
        revenue_docs: List[Document],
        threshold: Decimal,
        collector: List[ReconciliationRecord],
        high_threshold: Decimal = Decimal("10.0"),
        critical_threshold: Decimal = Decimal("20.0"),
    ) -> None:
        """
        ExtentReconciler: Calculate percentage variance between deed extent, revenue extent,
        and cadastral master parcel extent using configurable institutional heuristics.
        """
        cadastral_extent = prop.total_extent_sq_meters

        # Check latest registered deed extent
        deed_extent: Optional[Decimal] = None
        deed_inst: Optional[LegalInstrument] = None
        for inst in reversed(instruments):
            if inst.schedules:
                sched = inst.schedules[0]
                if sched.extent_sq_meters and sched.extent_sq_meters > 0:
                    deed_extent = sched.extent_sq_meters
                    deed_inst = inst
                    break

        if not deed_extent:
            return

        # 1. Compare Deed Extent vs Cadastral Master Parcel Extent
        if cadastral_extent and cadastral_extent > 0:
            diff = abs(deed_extent - cadastral_extent)
            var_pct = (diff / deed_extent) * Decimal("100.0")

            if var_pct > threshold:
                severity = "CRITICAL" if var_pct > critical_threshold else ("HIGH" if var_pct > high_threshold else "MEDIUM")
                collector.append(
                    ReconciliationRecord(
                        property_id=property_id,
                        reconciliation_type="DEED_VS_SURVEY_EXTENT",
                        discrepancy_category="EXTENT_VARIANCE",
                        severity=severity,
                        status="UNRESOLVED",
                        legal_instrument_id=deed_inst.id if deed_inst else None,
                        registered_value=f"{deed_extent:,.2f} sq.m",
                        revenue_value=f"{cadastral_extent:,.2f} sq.m",
                        variance_percentage=round(var_pct, 2),
                        legal_implication=(
                            f"Extent disparity between registered deed schedule ({deed_extent:,.2f} sq.m) and master "
                            f"cadastral parcel ({cadastral_extent:,.2f} sq.m) is {var_pct:.2f}%, exceeding the configured institutional "
                            f"examination threshold of {threshold}%. Disparities reflect potential area variations that warrant verification "
                            "of resurvey records, private subdivisions, rounding margins, or customary unit conversion differences; "
                            "this finding is an institutional risk heuristic and does not imply proven boundary encroachment or invalidity of title."
                        ),
                    )
                )

        # 2. Compare Deed Extent vs Patta Revenue Extent
        for p_doc in revenue_docs:
            if p_doc.document_type in ("PATTA_CHITTA", "SETTLEMENT_REGISTER"):
                v_fields = await self._recon_repo.get_verified_fields_for_document(p_doc.id)
                field_map = {f.field_key.lower(): f.verified_value for f in v_fields}
                rev_extent_raw = field_map.get("extent_sq_meters") or field_map.get("extent")
                if rev_extent_raw:
                    try:
                        rev_extent = Decimal(str(rev_extent_raw))
                        if rev_extent > 0:
                            diff = abs(deed_extent - rev_extent)
                            var_pct = (diff / deed_extent) * Decimal("100.0")
                            if var_pct > threshold:
                                severity = "CRITICAL" if var_pct > critical_threshold else ("HIGH" if var_pct > high_threshold else "MEDIUM")
                                collector.append(
                                    ReconciliationRecord(
                                        property_id=property_id,
                                        reconciliation_type="DEED_VS_REVENUE_PATTA",
                                        discrepancy_category="EXTENT_VARIANCE",
                                        severity=severity,
                                        status="UNRESOLVED",
                                        legal_instrument_id=deed_inst.id if deed_inst else None,
                                        revenue_document_id=p_doc.id,
                                        registered_value=f"{deed_extent:,.2f} sq.m",
                                        revenue_value=f"{rev_extent:,.2f} sq.m",
                                        variance_percentage=round(var_pct, 2),
                                        legal_implication=(
                                            f"Conveyance deed conveys {deed_extent:,.2f} sq.m, whereas revenue Patta "
                                            f"records {rev_extent:,.2f} sq.m ({var_pct:.2f}% variance under institutional threshold {threshold}%). "
                                            "Indicates possible area variation between registered conveyance and revenue records, "
                                            "warranting mutation measurement verification rather than presumptive defect of title."
                                        ),
                                    )
                                )
                    except Exception:
                        pass

    def _reconcile_boundary_drift(
        self,
        property_id: uuid.UUID,
        instruments: List[LegalInstrument],
        collector: List[ReconciliationRecord],
    ) -> None:
        """
        BoundaryConsistencyChecker: Detect boundary drift across successive instruments in the title chain.
        """
        if len(instruments) < 2:
            return

        for i in range(len(instruments) - 1):
            curr_inst = instruments[i]
            next_inst = instruments[i + 1]

            if not curr_inst.schedules or not next_inst.schedules:
                continue

            s_curr = curr_inst.schedules[0]
            s_next = next_inst.schedules[0]

            drifts = []
            if s_curr.north_boundary and s_next.north_boundary and not self._boundaries_compatible(s_curr.north_boundary, s_next.north_boundary):
                drifts.append(f"North: '{s_curr.north_boundary}' -> '{s_next.north_boundary}'")
            if s_curr.south_boundary and s_next.south_boundary and not self._boundaries_compatible(s_curr.south_boundary, s_next.south_boundary):
                drifts.append(f"South: '{s_curr.south_boundary}' -> '{s_next.south_boundary}'")
            if s_curr.east_boundary and s_next.east_boundary and not self._boundaries_compatible(s_curr.east_boundary, s_next.east_boundary):
                drifts.append(f"East: '{s_curr.east_boundary}' -> '{s_next.east_boundary}'")
            if s_curr.west_boundary and s_next.west_boundary and not self._boundaries_compatible(s_curr.west_boundary, s_next.west_boundary):
                drifts.append(f"West: '{s_curr.west_boundary}' -> '{s_next.west_boundary}'")

            if len(drifts) >= 2:
                collector.append(
                    ReconciliationRecord(
                        property_id=property_id,
                        reconciliation_type="BOUNDARY_DRIFT",
                        discrepancy_category="BOUNDARY_DRIFT",
                        severity="MEDIUM",
                        status="UNRESOLVED",
                        legal_instrument_id=next_inst.id,
                        registered_value=f"Doc {curr_inst.document_number} boundaries",
                        revenue_value=f"Doc {next_inst.document_number} boundaries",
                        legal_implication=(
                            f"Boundary drift detected between Deed {curr_inst.document_number} ({curr_inst.execution_date}) "
                            f"and subsequent Deed {next_inst.document_number} ({next_inst.execution_date}): {'; '.join(drifts)}. "
                            "Significant shifts in physical abutting landmarks may reflect intervening resurvey, neighbor parcel renumbering, "
                            "private subdivisions, or customary identifier evolution. This represents an investigative discrepancy trigger "
                            "requiring on-ground Field Measurement Book (FMB) survey verification rather than an automatic finding of boundary encroachment."
                        ),
                    )
                )

    def _reconcile_property_identifiers(
        self,
        property_id: uuid.UUID,
        prop: Property,
        instruments: List[LegalInstrument],
        collector: List[ReconciliationRecord],
    ) -> None:
        """
        PropertyIdentityReconciler: Reconcile survey numbers stated in deeds against master parcel and aliases.
        """
        known_surveys: Set[str] = {prop.survey_number.strip().upper()}
        for alias in getattr(prop, "identifiers", []):
            known_surveys.add(alias.identifier_value.strip().upper())

        for inst in instruments:
            # Check instrument_properties junction and notes for survey/subdivision discrepancies
            for assoc in getattr(inst, "instrument_properties", []):
                if assoc.property_id == property_id and assoc.notes:
                    for word in assoc.notes.split():
                        clean_word = word.strip().strip(",.;:()").upper()
                        if "/" in clean_word and clean_word not in known_surveys:
                            collector.append(
                                ReconciliationRecord(
                                    property_id=property_id,
                                    reconciliation_type="PROPERTY_IDENTITY",
                                    discrepancy_category="SURVEY_NUMBER_DISPARITY",
                                    severity="HIGH",
                                    status="UNRESOLVED",
                                    legal_instrument_id=inst.id,
                                    registered_value=clean_word,
                                    revenue_value=prop.survey_number,
                                    legal_implication=(
                                        f"Deed {inst.document_number} refers to survey/subdivision '{clean_word}' which does not "
                                        f"match the master parcel survey number '{prop.survey_number}' or registered aliases. "
                                        "Subdivision mutation or parent survey split must be reconciled with village survey records."
                                    ),
                                )
                            )

    def _reconcile_lineage_integrity(
        self,
        property_id: uuid.UUID,
        transactions: List[RecordedTransaction],
        relationships,
        instruments: List[LegalInstrument],
        collector: List[ReconciliationRecord],
    ) -> None:
        """
        LineageTransactionReconciler: Detect rival claims, chronological anomalies, and competing deeds.
        """
        # 1. Rival Claims: Same grantor conveying same parcel or >100% share to multiple parties
        grantor_conveyances: Dict[str, List[RecordedTransaction]] = {}
        for tx in transactions:
            if tx.transaction_type in ("CONVEYANCE_SALE", "GIFT_TRANSFER", "SETTLEMENT_DEED"):
                for eid in tx.primary_executant_ids:
                    grantor_conveyances.setdefault(eid, []).append(tx)

        for grantor_id, tx_list in grantor_conveyances.items():
            if len(tx_list) > 1:
                # Check if cumulative share alienated exceeds 1.0 (100%)
                total_share = sum((t.share_affected or Decimal("1.0")) for t in tx_list)
                if total_share > Decimal("1.0001"):
                    doc_refs = [
                        getattr(t.legal_instrument, "document_number", str(t.id))
                        for t in tx_list
                    ]
                    collector.append(
                        ReconciliationRecord(
                            property_id=property_id,
                            reconciliation_type="LINEAGE_GAP",
                            discrepancy_category="RIVAL_CLAIM",
                            severity="CRITICAL",
                            status="UNRESOLVED",
                            legal_instrument_id=tx_list[-1].legal_instrument_id,
                            registered_value=f"Cumulative share alienated: {total_share:.2f}",
                            revenue_value="Maximum permissible share: 1.00",
                            variance_percentage=round((total_share - Decimal("1.0")) * Decimal("100.0"), 2),
                            legal_implication=(
                                f"Rival conveyances detected: Grantor alienated an aggregate share of {total_share:.2f} "
                                f"(>100%) across deeds: {', '.join(doc_refs)}. Under Section 48 of the Transfer of Property "
                                "Act 1882 (priority of rights created by transfer) read with Section 47 of the Registration "
                                "Act 1908 (effect of registration relating back to date of execution), an earlier-executed "
                                "registered transfer takes priority over subsequent transfers by the same grantor. "
                                "This creates competing and inconsistent claims requiring civil title adjudication; "
                                "subsequent transfers are not automatically declared void or invalid by automated analysis."
                            ),
                        )
                    )

        # 2. Chronological Inconsistencies
        acq_dates: Dict[str, datetime.date] = {}
        for tx in transactions:
            for cid in (tx.primary_claimant_ids or []):
                if cid not in acq_dates or tx.transaction_date < acq_dates[cid]:
                    acq_dates[cid] = tx.transaction_date

        for tx in transactions:
            for eid in (tx.primary_executant_ids or []):
                if eid in acq_dates and tx.transaction_date < acq_dates[eid]:
                    doc_num = getattr(tx.legal_instrument, "document_number", str(tx.id))
                    collector.append(
                        ReconciliationRecord(
                            property_id=property_id,
                            reconciliation_type="LINEAGE_GAP",
                            discrepancy_category="CHRONOLOGY_ANOMALY",
                            severity="CRITICAL",
                            status="UNRESOLVED",
                            legal_instrument_id=tx.legal_instrument_id,
                            registered_value=f"Conveyance date: {tx.transaction_date}",
                            revenue_value=f"Grantor acquisition date: {acq_dates[eid]}",
                            legal_implication=(
                                f"Chronological inversion detected: Transaction {doc_num} is dated {tx.transaction_date}, "
                                f"which antedates grantor acquisition date {acq_dates[eid]}. Under the general legal doctrine "
                                "of *nemo dat quod non habet*, supported by statutory principles under Sections 7 (competence "
                                "to transfer) and 8 (operation of transfer and interest capable of passing) of the Transfer of "
                                "Property Act 1882, a transferor can convey only that interest which they are competent and "
                                "capable of passing at the time of transfer. This detected chronology represents a candidate "
                                "lineage anomaly requiring chain-of-title investigation (such as verifying execution dates, "
                                "prior agreements, or feeding the grant principles) rather than an automated judicial declaration "
                                "that the transaction is void or invalid."
                            ),
                        )
                    )

        for inst in instruments:
            if inst.execution_date and inst.registration_date and inst.registration_date < inst.execution_date:
                collector.append(
                    ReconciliationRecord(
                        property_id=property_id,
                        reconciliation_type="LINEAGE_GAP",
                        discrepancy_category="CHRONOLOGY_ANOMALY",
                        severity="CRITICAL",
                        status="UNRESOLVED",
                        legal_instrument_id=inst.id,
                        registered_value=f"Registration date: {inst.registration_date}",
                        revenue_value=f"Execution date: {inst.execution_date}",
                        legal_implication=(
                            f"Instrument {inst.document_number} registration date ({inst.registration_date}) precedes "
                            f"its stated execution date ({inst.execution_date}), representing a facial chronological impossibility."
                        ),
                    )
                )

    def _reconcile_encumbrance_liabilities(
        self,
        property_id: uuid.UUID,
        encumbrances: List[EncumbranceRecord],
        transactions: List[RecordedTransaction],
        collector: List[ReconciliationRecord],
    ) -> None:
        """
        EncumbranceReconciliationBridge: Detect unreleased active mortgages preceding subsequent conveyances.
        """
        active_charges = [
            e for e in encumbrances if e.charge_status in ("ACTIVE", "PARTIALLY_DISCHARGED")
        ]

        if not active_charges:
            return

        # Check if conveyance sales occurred after mortgage without release recital
        conveyances = [
            t for t in transactions if t.transaction_type in ("CONVEYANCE_SALE", "GIFT_TRANSFER")
        ]

        for charge in active_charges:
            c_date = charge.search_period_start
            for conv in conveyances:
                if conv.transaction_date >= c_date:
                    doc_num = getattr(conv.legal_instrument, "document_number", "N/A")
                    recitals = (getattr(conv.legal_instrument, "recitals_summary", "") or "").upper()
                    # Check if deed recites assumption of mortgage
                    if "MORTGAGE" not in recitals and "LOAN" not in recitals:
                        collector.append(
                            ReconciliationRecord(
                                property_id=property_id,
                                reconciliation_type="ENCUMBRANCE_VS_EC",
                                discrepancy_category="UNRELEASED_MORTGAGE_ON_TRANSFER",
                                severity="HIGH",
                                status="UNRESOLVED",
                                legal_instrument_id=conv.legal_instrument_id,
                                registered_value=f"Active mortgage: Rs {charge.encumbered_amount or 0:,.2f} ({charge.claimant_name})",
                                revenue_value=f"Conveyance {doc_num} dated {conv.transaction_date}",
                                legal_implication=(
                                    f"Conveyance Deed {doc_num} was executed on {conv.transaction_date} while an active mortgage "
                                    f"of Rs {charge.encumbered_amount or 0:,.2f} in favor of {charge.claimant_name} remained unreleased. "
                                    "Under Section 55(1)(g) of the Transfer of Property Act 1882, the seller is subject to a statutory "
                                    "covenant to discharge all encumbrances existing on the property at the date of sale, unless expressly "
                                    "sold subject thereto. In the absence of discharge or assumption recitals, the mortgage burden remains "
                                    "attached to the property."
                                ),
                            )
                        )
                        break

    def _analyze_evidence_coverage(
        self,
        property_id: uuid.UUID,
        instruments: List[LegalInstrument],
        revenue_docs: List[Document],
        encumbrances: List[EncumbranceRecord],
        search_window_years: int,
        collector: List[ReconciliationRecord],
    ) -> EvidenceCoverageSummary:
        """
        EvidenceCoverageAnalyzer: Audit completeness of examined records and flag missing essential documents.
        """
        missing: List[str] = []

        has_title_deed = any(
            inst.instrument_type in ("SALE_DEED", "GIFT_DEED", "PARTITION_DEED", "SETTLEMENT_DEED")
            for inst in instruments
        )
        if not has_title_deed:
            missing.append("REGISTERED_TITLE_DEED")
            collector.append(
                ReconciliationRecord(
                    property_id=property_id,
                    reconciliation_type="EVIDENCE_COVERAGE",
                    discrepancy_category="MISSING_TITLE_DEED",
                    severity="CRITICAL",
                    status="UNRESOLVED",
                    legal_implication=(
                        "Zero registered title deeds (Sale, Gift, Partition) available in repository for this parcel. "
                        "Title integrity cannot be assessed without examining the primary instruments of acquisition."
                    ),
                )
            )

        has_ec = len(encumbrances) > 0
        if not has_ec:
            missing.append("ENCUMBRANCE_CERTIFICATE")
            collector.append(
                ReconciliationRecord(
                    property_id=property_id,
                    reconciliation_type="EVIDENCE_COVERAGE",
                    discrepancy_category="MISSING_ENCUMBRANCE_CERTIFICATE",
                    severity="HIGH",
                    status="UNRESOLVED",
                    legal_implication=(
                        f"No certified Encumbrance Certificate (Form 15/16) uploaded for configured institutional "
                        f"{search_window_years}-year title examination window. Encumbrance state is completely unverified "
                        "against SRO Book II registers."
                    ),
                )
            )

        has_patta = any(
            d.document_type in ("PATTA_CHITTA", "SETTLEMENT_REGISTER", "REVENUE_MUTATION_ORDER")
            for d in revenue_docs
        )
        if not has_patta:
            missing.append("REVENUE_PATTA_PASSBOOK")
            collector.append(
                ReconciliationRecord(
                    property_id=property_id,
                    reconciliation_type="EVIDENCE_COVERAGE",
                    discrepancy_category="MISSING_REVENUE_PATTA",
                    severity="MEDIUM",
                    status="UNRESOLVED",
                    legal_implication=(
                        "No administrative Patta / Chitta or settlement register uploaded. Current fiscal landholder "
                        "mutation status cannot be verified."
                    ),
                )
            )

        has_fmb = any(d.document_type == "FMB_SKETCH" for d in revenue_docs)
        if not has_fmb:
            missing.append("FMB_SURVEY_SKETCH")
            collector.append(
                ReconciliationRecord(
                    property_id=property_id,
                    reconciliation_type="EVIDENCE_COVERAGE",
                    discrepancy_category="MISSING_FMB_SKETCH",
                    severity="LOW",
                    status="UNRESOLVED",
                    legal_implication=(
                        "No Field Measurement Book (FMB) or village cadastral survey sketch uploaded. Physical boundary "
                        "measurements and parcel geometry cannot be confirmed without field survey data."
                    ),
                )
            )

        # Date spans
        dates = [inst.execution_date for inst in instruments if inst.execution_date]
        start_date = min(dates) if dates else None
        end_date = max(dates) if dates else None

        notes = (
            f"Examined {len(instruments)} legal instruments, {len(revenue_docs)} revenue documents, and {len(encumbrances)} "
            f"encumbrance records spanning configured institutional {search_window_years}-year examination window. "
            f"{'Missing key record types: ' + ', '.join(missing) if missing else 'All standard title record categories examined.'}"
        )

        return EvidenceCoverageSummary(
            total_instruments_examined=len(instruments),
            total_revenue_documents_examined=len(revenue_docs),
            total_encumbrance_records_examined=len(encumbrances),
            search_window_years=search_window_years,
            search_window_basis="CONFIGURABLE_INSTITUTIONAL_SEARCH_PRACTICE",
            search_start_date=start_date,
            search_end_date=end_date,
            missing_document_types=missing,
            coverage_notes=notes,
        )

    async def _persist_or_update_record(
        self, candidate: ReconciliationRecord
    ) -> ReconciliationRecord:
        """
        Persist a discrepancy finding idempotently:
        - If an identical unresolved record exists, update details.
        - If already resolved/waived by human reviewer with unchanged evidence, preserve resolution and audit trail!
        - If already resolved/waived but new contradictory evidence has emerged, preserve the historical adjudication
          untouched and create a separate active finding.
        - If new, insert.
        """
        existing = await self._recon_repo.get_existing_unresolved(
            property_id=candidate.property_id,
            recon_type=candidate.reconciliation_type,
            category=candidate.discrepancy_category,
            legal_instrument_id=candidate.legal_instrument_id,
        )
        if existing:
            # Update existing unresolved record
            existing.severity = candidate.severity
            existing.registered_value = candidate.registered_value
            existing.revenue_value = candidate.revenue_value
            existing.variance_percentage = candidate.variance_percentage
            existing.legal_implication = candidate.legal_implication
            existing.revenue_document_id = candidate.revenue_document_id
            return await self._recon_repo.update_record(existing)

        # Check if record was already resolved/waived by reviewer to avoid re-raising
        resolved_records = await self._recon_repo.get_by_property(candidate.property_id)
        prior_adjudicated: Optional[ReconciliationRecord] = None
        for r in resolved_records:
            if (
                r.reconciliation_type == candidate.reconciliation_type
                and r.discrepancy_category == candidate.discrepancy_category
                and r.legal_instrument_id == candidate.legal_instrument_id
                and r.status in ("RESOLVED", "WAIVED", "EXPLAINED")
            ):
                # Check whether underlying evidence is unchanged
                evidence_unchanged = (
                    r.registered_value == candidate.registered_value
                    and r.revenue_value == candidate.revenue_value
                    and (
                        (r.variance_percentage is None and candidate.variance_percentage is None)
                        or (
                            r.variance_percentage is not None
                            and candidate.variance_percentage is not None
                            and abs(Decimal(str(r.variance_percentage)) - Decimal(str(candidate.variance_percentage))) < Decimal("0.01")
                        )
                    )
                )
                if evidence_unchanged:
                    # Preserved in audit history
                    return r
                prior_adjudicated = r

        if prior_adjudicated:
            # New contradictory evidence has emerged!
            # Preserve historical adjudication (do not alter prior_adjudicated) and create a separate active finding
            candidate.legal_implication = (
                f"{candidate.legal_implication} [Audit Trail Notice: Prior finding {prior_adjudicated.id} was adjudicated "
                f"as '{prior_adjudicated.status}' on registered='{prior_adjudicated.registered_value}', "
                f"revenue='{prior_adjudicated.revenue_value}'. New contradictory evidence detected; "
                "separate active finding initiated while preserving historical adjudication record]."
            )
            return await self._recon_repo.create_record(candidate)

        return await self._recon_repo.create_record(candidate)

    @staticmethod
    def _names_match(name1: str, name2: str) -> bool:
        """Fuzzy token and substring match for Indian names."""
        n1 = name1.strip().upper()
        n2 = name2.strip().upper()
        if n1 == n2 or n1 in n2 or n2 in n1:
            return True
        tokens1 = {t for t in n1.split() if len(t) > 2}
        tokens2 = {t for t in n2.split() if len(t) > 2}
        return bool(tokens1 and tokens2 and (tokens1.intersection(tokens2)))

    @staticmethod
    def _boundaries_compatible(b1: str, b2: str) -> bool:
        """Compare two boundary descriptions for semantic consistency."""
        clean1 = b1.strip().upper()
        clean2 = b2.strip().upper()
        if clean1 == clean2:
            return True
        # Shared distinctive tokens
        tok1 = {t for t in clean1.split() if len(t) > 3}
        tok2 = {t for t in clean2.split() if len(t) > 3}
        return bool(tok1 and tok2 and (tok1.intersection(tok2)))

    @staticmethod
    def _to_record_response(r: ReconciliationRecord) -> ReconciliationRecordResponse:
        """Convert ORM ReconciliationRecord to Pydantic schema."""
        return ReconciliationRecordResponse(
            id=r.id,
            property_id=r.property_id,
            reconciliation_type=r.reconciliation_type,
            discrepancy_category=r.discrepancy_category,
            severity=r.severity,
            status=r.status,
            legal_instrument_id=r.legal_instrument_id,
            revenue_document_id=r.revenue_document_id,
            registered_value=r.registered_value,
            revenue_value=r.revenue_value,
            variance_percentage=float(r.variance_percentage) if r.variance_percentage is not None else None,
            legal_implication=r.legal_implication,
            explanation=r.explanation,
            resolved_by_user_id=r.resolved_by_user_id,
            resolved_at=r.resolved_at,
            created_at=r.created_at,
        )
