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
    """Presumptive title holder derived from the terminal nodes of the lineage graph."""

    party_id: Optional[uuid.UUID]
    party_name: str
    share: float
    basis_transaction: str
    branch_id: str
    confidence: float = 1.0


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
        "Presumptive ownership and lineage relationships are analytical findings based "
        "solely on examined documents. They do not constitute a legal certification or "
        "judicial guarantee of title."
    )


class LineageGraphBuilder:
    """Builds, filters, and traverses property lineage graphs."""

    OWNERSHIP_TRANSFER_RELATIONSHIPS = {
        "TITLE_TRANSFER",
        "CO_OWNERSHIP_SHARE",
        "INTESTATE_DEVOLUTION",
        "TESTAMENTARY_DEVISE",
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

        # Filter only ownership-transferring edges that are not rejected
        valid_edges = [
            e for e in edges
            if e.hypothesis_status != "REJECTED"
            and e.relationship_type in self.OWNERSHIP_TRANSFER_RELATIONSHIPS
        ]

        if not valid_edges:
            # Fallback: if no edges exist yet, take claimants of the latest ownership transfer transaction
            return self._fallback_latest_transaction_owners(transactions, party_map)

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

            # In this branch, find parties who are targets (grantees)
            grantees: Set[uuid.UUID] = {e.target_party_id for e in branch_edges}
            # Parties who are sources (grantors who conveyed their interest)
            grantors: Set[uuid.UUID] = {e.source_party_id for e in branch_edges}

            # Sinks are grantees who have not acted as grantors in subsequent conveyances
            current_holder_ids = grantees - grantors

            # If all are grantors (e.g. in a cycle A -> B -> A), the latest grantee in time holds title
            if not current_holder_ids:
                # Find the latest edge chronologically
                latest_edge = max(
                    branch_edges,
                    key=lambda e: (
                        getattr(tx_map.get(str(e.transaction_id)), "transaction_date", None)
                        or datetime.date.min
                    ),
                )
                current_holder_ids = {latest_edge.target_party_id}

            for holder_id in current_holder_ids:
                party = party_map.get(holder_id)
                party_name = party.full_name if party else f"Party {holder_id}"
                share = float(party.share_fraction) if (party and party.share_fraction) else 1.0

                # Find the basis edge that transferred title to this holder
                basis_edges = [e for e in branch_edges if e.target_party_id == holder_id]
                basis_desc = "Examined Conveyance Deed"
                if basis_edges:
                    latest_basis_edge = basis_edges[-1]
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

                owners.append(
                    PresumptiveCurrentOwner(
                        party_id=holder_id,
                        party_name=party_name,
                        share=share,
                        basis_transaction=basis_desc,
                        branch_id=branch,
                        confidence=1.0,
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
