"""
LandGov AI — Module 2 Lineage Graph Representation & Traversal.

Provides graph representations, node/edge models, and presumptive ownership
traversal for title lineage analysis.

Key architectural rules:
  - Multi-relational graph: separates parties, instruments, and substantive transactions.
  - Non-DAG representation: cycles (reconveyances/buy-backs) and branches (partitions,
    competing claims) are natively represented.
  - Presumptive owners: computed across accepted (and proposed when unreviewed) title
    transfers without legal guarantee. Disclaims conclusive title certification.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.7)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.3.2)
"""

import datetime
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


@dataclass
class LineageNode:
    """A party node within the lineage graph."""

    id: uuid.UUID
    full_name: str
    party_role: str
    canonical_party_id: Optional[uuid.UUID] = None
    alias_names: List[str] = field(default_factory=list)
    id_proof_masked: Optional[str] = None
    share_fraction: Optional[float] = None


@dataclass
class LineageEdge:
    """A directed relationship edge within the lineage graph."""

    id: uuid.UUID
    source_party_id: uuid.UUID
    target_party_id: uuid.UUID
    transaction_id: uuid.UUID
    relationship_type: str
    hypothesis_status: str
    interpretation_branch_id: str
    confidence_score: float
    is_gap_bridge: bool
    reviewed_by_user_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[str] = None
    reviewer_notes: Optional[str] = None
    transaction_date: Optional[str] = None
    document_number: Optional[str] = None
    instrument_type: Optional[str] = None


@dataclass
class PresumptiveCurrentOwner:
    """Candidate/presumptive title interest holder derived from lineage analysis (not legal title)."""

    party_id: Optional[uuid.UUID]
    party_name: str
    share: float
    basis_transaction: str
    branch_id: str
    confidence: float = 1.0
    is_disputed: bool = False
    evidence_status: str = "PROPOSED"
    statutory_disclaimer: str = (
        "Candidate interest derived solely from examined records; "
        "does not constitute a legal certification or judicial guarantee of title."
    )


# Alias for explicit candidate semantics
CandidateCurrentHolder = PresumptiveCurrentOwner


@dataclass
class LineageGraph:
    """Complete graph view for a property parcel."""

    property_id: uuid.UUID
    search_window_years: int
    parties: List[LineageNode]
    relationships: List[LineageEdge]
    presumptive_current_owners: List[PresumptiveCurrentOwner]
    branches: List[str]
    has_cycles: bool = False
    disclaimer: str = (
        "IMPORTANT STATUTORY NOTICE: Antigravity LandGov AI is a document review and decision-support tool. "
        "Candidate ownership interests and lineage relationships are analytical findings based solely on examined "
        "documentary records. Under the Registration Act, 1908 and established Indian jurisprudence, India maintains "
        "a presumptive deed-registration system rather than a guaranteed Torrens title system. This output does not "
        "constitute a legal certification, judicial declaration, guarantee of ownership, or title insurance."
    )
    evidence_coverage_notes: str = (
        "Analysis reflects only digitized instruments and recorded transactions provided for examination. "
        "Physical title deed custody, revenue mutation actuals, unrecorded equitable mortgages, and local court lis pendens "
        "must be independently verified by an enrolled advocate."
    )


class LineageGraphBuilder:
    """Builds, filters, and traverses property lineage graphs."""

    OWNERSHIP_TRANSFER_RELATIONSHIPS = {
        "TITLE_TRANSFER",
        "CO_OWNERSHIP_SHARE",
        "INTESTATE_DEVOLUTION",
        "TESTAMENTARY_DEVISE",
        "COMPETING_CLAIM",
    }

    def build_graph(
        self,
        property_id: uuid.UUID,
        parties: List[Any],
        relationships: List[Any],
        transactions: List[Any],
        search_window_years: int = 30,
        branch_id: str = "ALL",
        include_rejected: bool = False,
    ) -> LineageGraph:
        """
        Assemble a filtered LineageGraph from database entities.

        Args:
            property_id: Target property parcel UUID.
            parties: List of InstrumentParty entities.
            relationships: List of LineageRelationship entities.
            transactions: List of RecordedTransaction entities.
            search_window_years: Evaluation search window duration.
            branch_id: Filter by branch ("ALL", "MAIN", "BRANCH_A", etc.).
            include_rejected: Whether to include REJECTED hypotheses.

        Returns:
            LineageGraph data container.
        """
        # Map transactions by ID for edge metadata
        tx_map = {str(t.id): t for t in transactions}

        # Filter relationships
        filtered_rels: List[Any] = []
        all_branches: Set[str] = set()

        for r in relationships:
            all_branches.add(r.interpretation_branch_id or "MAIN")
            if not include_rejected and r.hypothesis_status == "REJECTED":
                continue
            if branch_id.upper() != "ALL" and (r.interpretation_branch_id or "MAIN").upper() != branch_id.upper():
                continue
            filtered_rels.append(r)

        # Build nodes for all parties involved in the filtered edges or transactions
        active_party_ids: Set[uuid.UUID] = set()
        for r in filtered_rels:
            active_party_ids.add(r.source_party_id)
            active_party_ids.add(r.target_party_id)

        # Also include parties directly from transactions for completeness
        party_nodes_map: Dict[uuid.UUID, LineageNode] = {}
        for p in parties:
            if p.id in active_party_ids or branch_id.upper() == "ALL":
                party_nodes_map[p.id] = LineageNode(
                    id=p.id,
                    full_name=p.full_name,
                    party_role=p.party_role,
                    canonical_party_id=p.canonical_party_id,
                    alias_names=p.alias_names or [],
                    id_proof_masked=p.id_proof_masked,
                    share_fraction=float(p.share_fraction) if p.share_fraction else None,
                )

        # Convert relationships to LineageEdge
        edges: List[LineageEdge] = []
        for r in filtered_rels:
            tx = tx_map.get(str(r.transaction_id))
            inst = getattr(tx, "legal_instrument", None) if tx else None

            edges.append(
                LineageEdge(
                    id=r.id,
                    source_party_id=r.source_party_id,
                    target_party_id=r.target_party_id,
                    transaction_id=r.transaction_id,
                    relationship_type=r.relationship_type,
                    hypothesis_status=r.hypothesis_status,
                    interpretation_branch_id=r.interpretation_branch_id or "MAIN",
                    confidence_score=float(r.confidence_score) if r.confidence_score else 1.0,
                    is_gap_bridge=bool(r.is_gap_bridge),
                    reviewed_by_user_id=r.reviewer_user_id,
                    reviewed_at=r.reviewed_at.isoformat() if r.reviewed_at else None,
                    reviewer_notes=r.reviewer_notes,
                    transaction_date=str(tx.transaction_date) if tx else None,
                    document_number=getattr(inst, "document_number", None),
                    instrument_type=getattr(inst, "instrument_type", None),
                )
            )

        # Check for cycles
        has_cycles = self._check_cycles(edges)

        # Compute presumptive current owners
        presumptive_owners = self.compute_presumptive_owners(
            edges=filtered_rels,
            parties=parties,
            transactions=transactions,
            branch_id=branch_id,
        )

        return LineageGraph(
            property_id=property_id,
            search_window_years=search_window_years,
            parties=list(party_nodes_map.values()),
            relationships=edges,
            presumptive_current_owners=presumptive_owners,
            branches=sorted(all_branches) if all_branches else ["MAIN"],
            has_cycles=has_cycles,
        )

    def compute_presumptive_owners(
        self,
        edges: List[Any],
        parties: List[Any],
        transactions: List[Any],
        branch_id: str = "ALL",
    ) -> List[PresumptiveCurrentOwner]:
        """
        Traverse ownership relationships to identify presumptive current title holders.

        Terminal nodes (parties who acquired title and never subsequently conveyed it)
        are identified as presumptive current owners, along with remaining co-owners.
        """
        party_map = {p.id: p for p in parties}
        tx_map = {str(t.id): t for t in transactions}

        # CRITICAL INTEGRITY CHECK:
        # If relationships exist, but all are REJECTED, NEVER fall back to raw transaction claimants!
        # Fallback to latest transaction is strictly reserved for when NO relationship synthesis has ever occurred (edges is empty).
        if not edges:
            return self._fallback_latest_transaction_owners(transactions, party_map)

        # Filter only ownership-transferring edges that are not rejected
        valid_edges = [
            e for e in edges
            if e.hypothesis_status != "REJECTED"
            and e.relationship_type in self.OWNERSHIP_TRANSFER_RELATIONSHIPS
        ]

        if not valid_edges:
            # All relationships were rejected or non-ownership: no candidate owners!
            return []

        # Group edges by branch
        branches_to_evaluate: Set[str] = set()
        if branch_id.upper() != "ALL":
            branches_to_evaluate.add(branch_id.upper())
        else:
            for e in valid_edges:
                branches_to_evaluate.add((e.interpretation_branch_id or "MAIN").upper())

        if not branches_to_evaluate:
            branches_to_evaluate.add("MAIN")

        owners: List[PresumptiveCurrentOwner] = []

        for branch in sorted(branches_to_evaluate):
            branch_edges = [
                e for e in valid_edges
                if (e.interpretation_branch_id or "MAIN").upper() == branch
            ]
            if not branch_edges:
                continue

            sorted_branch_edges = sorted(
                branch_edges,
                key=lambda e: (
                    getattr(tx_map.get(str(e.transaction_id)), "transaction_date", None)
                    or datetime.date.min
                ),
            )

            # Sinks are grantees who have not acted as grantors in subsequent conveyances
            grantees: Set[uuid.UUID] = {e.target_party_id for e in sorted_branch_edges}
            grantors: Set[uuid.UUID] = {e.source_party_id for e in sorted_branch_edges}

            # Track cumulative conveyed share per grantor to detect partial retentions
            grantor_conveyed_shares: Dict[uuid.UUID, float] = {}
            for e in sorted_branch_edges:
                tx = tx_map.get(str(e.transaction_id))
                share_val = (
                    float(getattr(tx, "share_affected", 1.0))
                    if (tx and getattr(tx, "share_affected", None) is not None)
                    else 1.0
                )
                grantor_conveyed_shares[e.source_party_id] = (
                    grantor_conveyed_shares.get(e.source_party_id, 0.0) + share_val
                )

            current_holder_ids = set(grantees - grantors)

            # Check if any grantor retained a partial share (> 0.001 remaining out of initial share)
            for g_id, conveyed in grantor_conveyed_shares.items():
                party = party_map.get(g_id)
                initial_share = (
                    float(party.share_fraction)
                    if (party and party.share_fraction is not None)
                    else 1.0
                )
                if initial_share - conveyed > 0.001:
                    current_holder_ids.add(g_id)

            # If all are grantors (e.g. in a cycle A -> B -> A), the latest grantee in time holds title
            if not current_holder_ids:
                latest_edge = max(
                    sorted_branch_edges,
                    key=lambda e: (
                        getattr(tx_map.get(str(e.transaction_id)), "transaction_date", None)
                        or datetime.date.min
                    ),
                )
                current_holder_ids = {latest_edge.target_party_id}

            for holder_id in sorted(current_holder_ids, key=lambda u: str(u)):
                party = party_map.get(holder_id)
                party_name = party.full_name if party else f"Party {holder_id}"

                # Calculate share: if retained co-owner, use remaining share; else party share
                if holder_id in grantor_conveyed_shares and holder_id not in grantees:
                    initial_s = float(party.share_fraction) if (party and party.share_fraction) else 1.0
                    share = max(0.0, initial_s - grantor_conveyed_shares[holder_id])
                else:
                    share = float(party.share_fraction) if (party and party.share_fraction) else 1.0

                # Find the basis edge that transferred title to this holder (or latest conveyance)
                basis_edges = [e for e in sorted_branch_edges if e.target_party_id == holder_id]
                basis_desc = "Examined Conveyance Deed"
                is_disputed = False
                confidence = 1.0

                if basis_edges:
                    latest_basis_edge = basis_edges[-1]
                    if (
                        latest_basis_edge.hypothesis_status in ("DISPUTED", "ALTERNATIVE")
                        or latest_basis_edge.relationship_type == "COMPETING_CLAIM"
                        or branch != "MAIN"
                    ):
                        is_disputed = True
                        confidence = 0.70

                    basis_tx = tx_map.get(str(latest_basis_edge.transaction_id))
                    if basis_tx:
                        inst = getattr(basis_tx, "legal_instrument", None)
                        if inst:
                            inst_type = getattr(inst, "instrument_type", "DEED")
                            doc_num = getattr(inst, "document_number", "N/A")
                            basis_desc = (
                                f"{inst_type} Doc No. {doc_num} "
                                f"dated {basis_tx.transaction_date}"
                            )
                elif holder_id in grantor_conveyed_shares:
                    # Retained share basis
                    basis_desc = f"Retained co-ownership share ({share * 100:.1f}%) after partial conveyance"

                owners.append(
                    PresumptiveCurrentOwner(
                        party_id=holder_id,
                        party_name=party_name,
                        share=round(share, 4),
                        basis_transaction=basis_desc,
                        branch_id=branch,
                        confidence=confidence,
                        is_disputed=is_disputed,
                        evidence_status="DISPUTED" if is_disputed else "PROPOSED",
                        statutory_disclaimer=(
                            "Candidate interest derived solely from examined records; "
                            "does not constitute a legal certification or judicial guarantee of title."
                        ),
                    )
                )

        return owners

    def _fallback_latest_transaction_owners(
        self,
        transactions: List[Any],
        party_map: Dict[uuid.UUID, Any],
    ) -> List[PresumptiveCurrentOwner]:
        """Fallback when no relationships exist: use claimants of the most recent ownership conveyance."""
        ownership_types = {
            "CONVEYANCE_SALE",
            "GIFT_TRANSFER",
            "PARTITION_ALLOCATION",
            "FAMILY_SETTLEMENT",
            "TESTAMENTARY_DEVISE",
        }
        ownership_txs = [t for t in transactions if t.transaction_type in ownership_types]
        if not ownership_txs:
            return []

        latest_tx = max(ownership_txs, key=lambda t: t.transaction_date)
        inst = getattr(latest_tx, "legal_instrument", None)
        if inst:
            inst_type = getattr(inst, "instrument_type", "DEED")
            doc_num = getattr(inst, "document_number", "N/A")
            basis_desc = f"{inst_type} Doc No. {doc_num} dated {latest_tx.transaction_date}"
        else:
            basis_desc = f"Transaction dated {latest_tx.transaction_date}"

        owners: List[PresumptiveCurrentOwner] = []
        claimant_ids = latest_tx.primary_claimant_ids or []
        for cid in claimant_ids:
            try:
                pid = uuid.UUID(cid)
                party = party_map.get(pid)
                pname = party.full_name if party else cid
                share = float(party.share_fraction) if (party and party.share_fraction) else 1.0
                owners.append(
                    PresumptiveCurrentOwner(
                        party_id=pid,
                        party_name=pname,
                        share=share,
                        basis_transaction=basis_desc,
                        branch_id="MAIN",
                        confidence=0.8,
                        is_disputed=False,
                        evidence_status="UNSYNTHESIZED_RAW_DEED",
                        statutory_disclaimer=(
                            "Preliminary candidate interest derived solely from un-synthesized recorded deed; "
                            "does not constitute a legal certification or judicial guarantee of title."
                        ),
                    )
                )
            except ValueError:
                continue
        return owners

    @staticmethod
    def _check_cycles(edges: List[LineageEdge]) -> bool:
        """Check if the edge list contains any cycles."""
        adj: Dict[uuid.UUID, List[uuid.UUID]] = {}
        for e in edges:
            adj.setdefault(e.source_party_id, []).append(e.target_party_id)

        visited: Set[uuid.UUID] = set()
        rec_stack: Set[uuid.UUID] = set()

        def dfs(node: uuid.UUID) -> bool:
            visited.add(node)
            rec_stack.add(node)
            for neighbor in adj.get(node, []):
                if neighbor not in visited:
                    if dfs(neighbor):
                        return True
                elif neighbor in rec_stack:
                    return True
            rec_stack.remove(node)
            return False

        for node in list(adj.keys()):
            if node not in visited:
                if dfs(node):
                    return True
        return False
