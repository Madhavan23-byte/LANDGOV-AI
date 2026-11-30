"""
LandGov AI — Module 2 Lineage Relationship Engine.

Synthesizes evidence-linked candidate relationship hypotheses connecting parties,
legal instruments, and recorded transactions across a property parcel's history.

Key architectural invariants:
  - Multi-relational separation: Decouples instruments, parties, transactions,
    proposed hypotheses, and reviewed edges.
  - Ownership transfers distinguished from non-transfers: Mortgages are recorded
    as MORTGAGE_CHARGE / MORTGAGE_RELEASE; leases as LEASE_GRANT. Title is NEVER
    transferred via a mortgage or lease.
  - Multi-party branches: Partition allocations and co-ownership sales are supported.
  - Alternative interpretation branches: Competing claims are modeled via distinct
    branch identifiers (MAIN, BRANCH_A, BRANCH_B) without forcing an artificial single chain.
  - Cyclic paths: Reconveyances and buy-backs are represented naturally without forcing
    a Directed Acyclic Graph (DAG).
  - Preserved evidence: Inferred links start strictly as PROPOSED; existing human
    review adjudications (ACCEPTED, REJECTED, DISPUTED) are never overwritten.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-005, FR-M2-006)
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.4)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.7)
"""

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple

from app.models.module2.lineage import LineageRelationship
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.services.lineage_gap_detector import GapFinding, LineageGapDetector
from app.services.recital_clause_parser import RecitalClauseParser


@dataclass
class LineageSynthesizeResult:
    """Summary of lineage relationship synthesis and gap evaluation."""

    property_id: uuid.UUID
    search_window_years: int
    relationships_synthesized: int
    status: str  # COMPLETED, PARTIAL, NO_DATA
    branches: List[str]
    cycles_detected: bool
    undocumented_gaps: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[GapFinding] = field(default_factory=list)


class LineageRelationshipEngine:
    """
    Constructs, connects, and evaluates property lineage graphs from recorded transactions.
    """

    OWNERSHIP_TRANSACTION_TYPES = {
        "CONVEYANCE_SALE",
        "GIFT_TRANSFER",
        "PARTITION_ALLOCATION",
        "FAMILY_SETTLEMENT",
        "TESTAMENTARY_DEVISE",
        "INTESTATE_SUCCESSION",
    }

    def __init__(
        self,
        property_repo: PropertyRepository,
        instrument_repo: InstrumentRepository,
        lineage_repo: LineageRepository,
        gap_detector: Optional[LineageGapDetector] = None,
        recital_parser: Optional[RecitalClauseParser] = None,
    ) -> None:
        self._property_repo = property_repo
        self._instrument_repo = instrument_repo
        self._lineage_repo = lineage_repo
        self._gap_detector = gap_detector or LineageGapDetector()
        self._recital_parser = recital_parser or RecitalClauseParser()

    async def synthesize_relationships(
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
        Synthesize candidate lineage relationships and evaluate title gaps for a property.

        Args:
            property_id: Cadastral parcel UUID.
            search_window_years: Investigation search window in years (default: 30).
            reference_date: Cutoff reference date (defaults to today).
            extent_discrepancy_threshold: Configurable threshold for extent discrepancies.
            proceeding_status: BSA Sec 170(2) transitional context (PENDING_IMMEDIATELY_BEFORE_2024_07_01 / INITIATED_ON_OR_AFTER_2024_07_01).
            proceeding_filing_date: Filing date of proceeding for transitional attribution.
            guideline_context: Institutional search practice metadata.
            proceeding_disposal_date: Disposal/conclusion date of proceeding if concluded.
            proceeding_evidence: Detailed provenance metadata for proceeding and classification.

        Returns:
            LineageSynthesizeResult summarizing newly synthesized edges and gap findings.
        """
        if not reference_date:
            reference_date = datetime.date.today()

        # 1. Fetch transactions for the property
        transactions = await self._lineage_repo.get_transactions_by_property(property_id)
        # Sort chronologically by transaction_date ascending
        transactions = sorted(transactions, key=lambda t: t.transaction_date)

        if not transactions:
            findings = self._gap_detector.evaluate_search_window(
                transactions=[],
                search_window_years=search_window_years,
                reference_date=reference_date,
                proceeding_status=proceeding_status,
                proceeding_filing_date=proceeding_filing_date,
                guideline_context=guideline_context,
                proceeding_disposal_date=proceeding_disposal_date,
                proceeding_evidence=proceeding_evidence,
            )
            return LineageSynthesizeResult(
                property_id=property_id,
                search_window_years=search_window_years,
                relationships_synthesized=0,
                status="NO_DATA",
                branches=["MAIN"],
                cycles_detected=False,
                undocumented_gaps=[
                    {
                        "gap_type": f.gap_type,
                        "title": f.title,
                        "description": f.description,
                        "severity": f.severity,
                    }
                    for f in findings
                ],
                findings=findings,
            )

        # 2. Fetch all parties associated with these transactions
        instrument_ids = {t.legal_instrument_id for t in transactions}
        parties = await self._lineage_repo.get_parties_by_instrument_ids(list(instrument_ids))
        party_map = {str(p.id): p for p in parties}
        party_name_map = {str(p.id): p.full_name for p in parties}

        # 3. Track existing relationships in database to avoid duplicate creation or overwriting reviews
        existing_edges = await self._lineage_repo.get_relationships_by_property(property_id)
        existing_edge_keys = {
            (
                str(e.property_id),
                str(e.source_party_id),
                str(e.target_party_id),
                str(e.transaction_id),
                e.relationship_type,
                e.interpretation_branch_id or "MAIN",
            ): e
            for e in existing_edges
        }

        # 4. Construct candidate edges
        newly_created_count = 0
        all_branches: Set[str] = {"MAIN"}

        # Keep history of title owners over time: claimant_id -> (transaction, share, branch)
        prior_title_holders: List[Tuple[str, Any, Decimal, str]] = []

        for idx, tx in enumerate(transactions):
            tx_type = tx.transaction_type
            inst = tx.legal_instrument
            executant_ids = tx.primary_executant_ids or []
            claimant_ids = tx.primary_claimant_ids or []
            recitals_text = inst.recitals_summary if inst else None

            # Non-ownership transactions: Mortgages and Leases
            if tx_type == "MORTGAGE_CREATION":
                for eid in executant_ids:
                    for cid in claimant_ids:
                        edge_data = {
                            "source_party_id": uuid.UUID(eid),
                            "target_party_id": uuid.UUID(cid),
                            "transaction_id": tx.id,
                            "relationship_type": "MORTGAGE_CHARGE",
                            "hypothesis_status": "PROPOSED",
                            "interpretation_branch_id": "MAIN",
                            "confidence_score": Decimal("1.00"),
                            "is_gap_bridge": False,
                        }
                        if await self._persist_if_new(property_id, edge_data, existing_edge_keys):
                            newly_created_count += 1
                continue

            elif tx_type == "MORTGAGE_DISCHARGE_RELEASE":
                for eid in executant_ids:
                    for cid in claimant_ids:
                        edge_data = {
                            "source_party_id": uuid.UUID(eid),
                            "target_party_id": uuid.UUID(cid),
                            "transaction_id": tx.id,
                            "relationship_type": "MORTGAGE_RELEASE",
                            "hypothesis_status": "PROPOSED",
                            "interpretation_branch_id": "MAIN",
                            "confidence_score": Decimal("1.00"),
                            "is_gap_bridge": False,
                        }
                        if await self._persist_if_new(property_id, edge_data, existing_edge_keys):
                            newly_created_count += 1
                continue

            elif tx_type == "LEASE_GRANT":
                for eid in executant_ids:
                    for cid in claimant_ids:
                        edge_data = {
                            "source_party_id": uuid.UUID(eid),
                            "target_party_id": uuid.UUID(cid),
                            "transaction_id": tx.id,
                            "relationship_type": "LEASE_GRANT",
                            "hypothesis_status": "PROPOSED",
                            "interpretation_branch_id": "MAIN",
                            "confidence_score": Decimal("1.00"),
                            "is_gap_bridge": False,
                        }
                        if await self._persist_if_new(property_id, edge_data, existing_edge_keys):
                            newly_created_count += 1
                continue

            # Ownership Transfers
            rel_type = self._map_tx_to_relationship_type(tx_type)
            branch = "MAIN"

            # Check if this transaction conflicts with another conveyance from the same grantor
            if self._is_competing_conveyance(tx, transactions[:idx], party_name_map):
                branch = "BRANCH_B"
                all_branches.add("BRANCH_B")

            # Case A: First transaction in the examined history
            if idx == 0 or not prior_title_holders:
                for eid in executant_ids:
                    for cid in claimant_ids:
                        edge_data = {
                            "source_party_id": uuid.UUID(eid),
                            "target_party_id": uuid.UUID(cid),
                            "transaction_id": tx.id,
                            "relationship_type": rel_type,
                            "hypothesis_status": "PROPOSED",
                            "interpretation_branch_id": branch,
                            "confidence_score": Decimal("1.00"),
                            "is_gap_bridge": False,
                        }
                        if await self._persist_if_new(property_id, edge_data, existing_edge_keys):
                            newly_created_count += 1
                        prior_title_holders.append((cid, tx, tx.share_affected or Decimal("1.0"), branch))
                continue

            # Case B: Subsequent transactions — link executant to prior claimant
            recital_matched_tx = self._find_recital_match(recitals_text, transactions[:idx])

            for eid in executant_ids:
                ename = party_name_map.get(eid, "")
                matched_source_id: Optional[str] = None
                confidence = Decimal("0.85")

                # Criterion 1: Recital match (direct deed reference)
                if recital_matched_tx:
                    prior_claimants = recital_matched_tx.primary_claimant_ids or []
                    for pcid in prior_claimants:
                        pcname = party_name_map.get(pcid, "")
                        if self._names_match(ename, pcname):
                            matched_source_id = pcid
                            confidence = Decimal("0.95")
                            break
                    if not matched_source_id and prior_claimants:
                        # Even if names differ slightly, recital references document
                        matched_source_id = prior_claimants[0]
                        confidence = Decimal("0.90")

                # Criterion 2: Name match against prior title holders
                if not matched_source_id:
                    for pid, ptx, pshare, pbranch in reversed(prior_title_holders):
                        pname = party_name_map.get(pid, "")
                        if self._names_match(ename, pname):
                            matched_source_id = pid
                            confidence = Decimal("0.90")
                            branch = pbranch
                            break

                # Criterion 3: Canonical party match
                if not matched_source_id:
                    party_obj = party_map.get(eid)
                    if party_obj and party_obj.canonical_party_id:
                        for pid, ptx, pshare, pbranch in reversed(prior_title_holders):
                            other_party = party_map.get(pid)
                            if other_party and other_party.canonical_party_id == party_obj.canonical_party_id:
                                matched_source_id = pid
                                confidence = Decimal("0.95")
                                branch = pbranch
                                break

                # Fallback: link to the latest known claimant on this branch if direct match fails
                is_gap_bridge = False
                if not matched_source_id and prior_title_holders:
                    matched_source_id = prior_title_holders[-1][0]
                    confidence = Decimal("0.60")
                    is_gap_bridge = True

                source_uuid = uuid.UUID(matched_source_id) if matched_source_id else uuid.UUID(eid)

                for cid in claimant_ids:
                    edge_data = {
                        "source_party_id": source_uuid,
                        "target_party_id": uuid.UUID(cid),
                        "transaction_id": tx.id,
                        "relationship_type": "COMPETING_CLAIM" if branch == "BRANCH_B" else rel_type,
                        "hypothesis_status": "ALTERNATIVE" if branch == "BRANCH_B" else "PROPOSED",
                        "interpretation_branch_id": branch,
                        "confidence_score": confidence,
                        "is_gap_bridge": is_gap_bridge,
                    }
                    if await self._persist_if_new(property_id, edge_data, existing_edge_keys):
                        newly_created_count += 1
                    prior_title_holders.append((cid, tx, tx.share_affected or Decimal("1.0"), branch))

        # 5. Fetch all relationships (existing + newly created) to run full gap analysis
        all_rels = await self._lineage_repo.get_relationships_by_property(property_id)

        # 6. Execute Gap & Discrepancy Detector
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
            relationships=all_rels,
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
            relationships=all_rels,
            party_name_map=party_name_map,
        )

        all_findings = (
            search_window_findings
            + missing_link_findings
            + chrono_findings
            + share_findings
            + extent_findings
            + cycle_findings
        )

        has_cycles = any(f.gap_type == "TEMPORAL_CYCLE" for f in all_findings)

        undocumented_gaps = [
            {
                "gap_type": f.gap_type,
                "title": f.title,
                "description": f.description,
                "severity": f.severity,
                "evidence_context": f.evidence_context,
            }
            for f in all_findings
        ]

        return LineageSynthesizeResult(
            property_id=property_id,
            search_window_years=search_window_years,
            relationships_synthesized=newly_created_count,
            status="COMPLETED",
            branches=sorted(all_branches),
            cycles_detected=has_cycles,
            undocumented_gaps=undocumented_gaps,
            findings=all_findings,
        )

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------

    async def _persist_if_new(
        self,
        property_id: uuid.UUID,
        edge_data: Dict[str, Any],
        existing_edge_keys: Dict[Tuple, Any],
    ) -> bool:
        """Persist a LineageRelationship record if an identical edge does not exist."""
        key = (
            str(property_id),
            str(edge_data["source_party_id"]),
            str(edge_data["target_party_id"]),
            str(edge_data["transaction_id"]),
            edge_data["relationship_type"],
            edge_data["interpretation_branch_id"],
        )
        if key in existing_edge_keys:
            return False

        rel = LineageRelationship(
            property_id=property_id,
            source_party_id=edge_data["source_party_id"],
            target_party_id=edge_data["target_party_id"],
            transaction_id=edge_data["transaction_id"],
            relationship_type=edge_data["relationship_type"],
            hypothesis_status=edge_data["hypothesis_status"],
            interpretation_branch_id=edge_data["interpretation_branch_id"],
            confidence_score=edge_data["confidence_score"],
            is_gap_bridge=edge_data["is_gap_bridge"],
        )
        created = await self._lineage_repo.create_relationship(rel)
        existing_edge_keys[key] = created
        return True

    def _find_recital_match(
        self,
        recitals_text: Optional[str],
        prior_transactions: List[Any],
    ) -> Optional[Any]:
        """Match prior document numbers extracted from recitals to a prior transaction."""
        if not recitals_text:
            return None

        references = self._recital_parser.parse_recitals(recitals_text)
        for ref in references:
            clean_ref = ref.prior_doc_number.strip().lower()
            for ptx in prior_transactions:
                inst = getattr(ptx, "legal_instrument", None)
                if inst and inst.document_number:
                    clean_doc = inst.document_number.strip().lower()
                    if clean_ref == clean_doc or clean_ref in clean_doc or clean_doc in clean_ref:
                        return ptx
        return None

    @staticmethod
    def _map_tx_to_relationship_type(tx_type: str) -> str:
        mapping = {
            "CONVEYANCE_SALE": "TITLE_TRANSFER",
            "GIFT_TRANSFER": "TITLE_TRANSFER",
            "PARTITION_ALLOCATION": "TITLE_TRANSFER",
            "FAMILY_SETTLEMENT": "TITLE_TRANSFER",
            "TESTAMENTARY_DEVISE": "TESTAMENTARY_DEVISE",
            "INTESTATE_SUCCESSION": "INTESTATE_DEVOLUTION",
        }
        return mapping.get(tx_type, "TITLE_TRANSFER")

    @staticmethod
    def _is_competing_conveyance(
        current_tx: Any,
        prior_transactions: List[Any],
        party_name_map: Dict[str, str],
    ) -> bool:
        """Check if current transaction represents an adverse competing claim by an already-alienated grantor."""
        curr_executants = {
            party_name_map.get(eid, "").strip().lower()
            for eid in (current_tx.primary_executant_ids or [])
        }
        for ptx in prior_transactions:
            if ptx.transaction_type in ("CONVEYANCE_SALE", "GIFT_TRANSFER"):
                ptx_executants = {
                    party_name_map.get(eid, "").strip().lower()
                    for eid in (ptx.primary_executant_ids or [])
                }
                # If the same grantor sold the entire interest earlier to someone else
                if curr_executants and curr_executants.intersection(ptx_executants):
                    if (ptx.share_affected or Decimal("1.0")) >= Decimal("1.0"):
                        return True
        return False

    @staticmethod
    def _names_match(name1: str, name2: str) -> bool:
        """Loose token match between names."""
        n1 = name1.strip().lower()
        n2 = name2.strip().lower()
        if n1 == n2:
            return True
        t1 = set(n1.split())
        t2 = set(n2.split())
        return bool(t1 and t2 and (t1.issubset(t2) or t2.issubset(t1)))
