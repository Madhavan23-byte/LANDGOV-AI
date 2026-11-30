"""
LandGov AI — Module 2 Lineage Gap & Discrepancy Detector.

Evaluates documentary completeness, chronological integrity, share arithmetic,
spatial extent inflation, and search-window compliance for a property's recorded
transaction history.

Key findings detected:
  - GAP_IN_EXAMINED_CHAIN: Root of title missing or temporal gap exceeding threshold.
  - MISSING_DOCUMENTARY_LINK: Executant appears without prior acquisition instrument.
  - CHRONOLOGICAL_INCONSISTENCY: Transaction date precedes grantor's acquisition date.
  - SHARE_OVER_ALIENATION: Cumulative conveyed shares exceed total available share (> 1.0).
  - LAND_EXTENT_INFLATION: Conveyed parcel area exceeds prior acquisition area.
  - TEMPORAL_CYCLE: Cyclic transfer detected (e.g. reconveyance, buy-back).
  - COMPETING_CLAIMS: Multiple conflicting transfers from the same grantor.
  - INSUFFICIENT_SEARCH_WINDOW: Examined chain does not span requested search window.

Legal foundations incorporated:
  - Limitation Act, 1963 Article 65 (12-year adverse possession limitation horizon).
  - Indian Evidence Act Section 90 / Bharatiya Sakshya Adhiniyam, 2023 Section 92
    (rebuttable presumption for 30-year-old ancient documents from proper custody).
  - Conveyancing customary norms (30-year and 44-year search standards).

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-005, FR-M2-006)
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.5)
"""

import datetime
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class GapFinding:
    """A single documentary gap, inconsistency, or risk finding."""

    gap_type: str
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW, INFO
    title: str
    description: str
    evidence_context: Dict[str, Any] = field(default_factory=dict)
    recommendation: str = ""


class LineageGapDetector:
    """
    Analyzes recorded transactions and lineage relationships to detect gaps,
    chronological conflicts, share over-alienation, extent discrepancies, and cycles.
    """

    # Area discrepancy threshold (configurable, defaults to 5.0% margin)
    DEFAULT_EXTENT_DISCREPANCY_THRESHOLD_PERCENT = Decimal("5.0")
    EXTENT_INFLATION_THRESHOLD_PERCENT = DEFAULT_EXTENT_DISCREPANCY_THRESHOLD_PERCENT

    # Statutory reference horizon under Limitation Act 1963 Art 65
    LIMITATION_YEARS_ARTICLE_65 = 12

    # Ancient document presumption under IEA Sec 90 / BSA Sec 92
    ANCIENT_DOCUMENT_YEARS = 30

    # Bharatiya Sakshya Adhiniyam, 2023 transitional cutoff date (Section 170(2) savings)
    BSA_TRANSITIONAL_CUTOFF = datetime.date(2024, 7, 1)

    # Baseline provenance metadata for non-statutory institutional search practices
    DEFAULT_GUIDELINE_METADATA = {
        "guideline_source": "CUSTOMARY_CONVEYANCING_PRACTICE",
        "issuing_authority": "NON_STATUTORY_CONVEYANCING_STANDARD",
        "version": "2026.1",
        "effective_date": "CUSTOMARY",
        "applicability": (
            "Customary institutional risk-management practice for title investigation. "
            "Specific lending policies vary across institutions and do not constitute universal statutory mandates."
        ),
        "is_statutory_mandate": False,
    }

    def __init__(
        self,
        extent_threshold_percent: Decimal = DEFAULT_EXTENT_DISCREPANCY_THRESHOLD_PERCENT,
    ) -> None:
        self.extent_threshold_percent = Decimal(str(extent_threshold_percent))

    def evaluate_search_window(
        self,
        transactions: List[Any],
        search_window_years: int = 30,
        reference_date: Optional[datetime.date] = None,
        proceeding_status: Optional[str] = None,
        proceeding_filing_date: Optional[datetime.date] = None,
        guideline_context: Optional[Dict[str, Any]] = None,
    ) -> List[GapFinding]:
        """
        Evaluate whether the documentary chain covers the requested search window.

        Args:
            transactions: List of RecordedTransaction entities sorted chronologically.
            search_window_years: Number of years to investigate (default: 30).
            reference_date: Reference end date (defaults to today).
            proceeding_status: Legal proceeding status under BSA 2023 Sec 170(2)
                ("PENDING_PRE_JULY_2024", "INITIATED_ON_OR_AFTER_JULY_2024", or None).
            proceeding_filing_date: Filing date of relevant proceeding.
            guideline_context: Metadata for institutional search guidelines.

        Returns:
            List of GapFinding objects related to window coverage and gaps.
        """
        findings: List[GapFinding] = []
        if not reference_date:
            reference_date = datetime.date.today()

        window_start_date = reference_date.replace(
            year=reference_date.year - search_window_years
        )

        guideline_meta = dict(self.DEFAULT_GUIDELINE_METADATA)
        if guideline_context:
            for k, v in guideline_context.items():
                if v is not None:
                    guideline_meta[k] = v
        guideline_meta["search_window_years"] = search_window_years
        guideline_meta["is_statutory_mandate"] = False

        # Determine evidentiary regime under BSA 2023 Section 170(2) transitional provisions:
        # Section 170(2) preserves IEA 1872 strictly for applications, trials, inquiries, investigations,
        # proceedings or appeals pending immediately before 1 July 2024.
        # It does NOT make instrument execution date the rule for choosing between IEA Sec 90 and BSA Sec 92.
        # If transitional proceeding context is absent, the system does not guess, returning LEGAL_REGIME_REQUIRES_REVIEW.
        if proceeding_status == "PENDING_PRE_JULY_2024" or (
            proceeding_filing_date and proceeding_filing_date < self.BSA_TRANSITIONAL_CUTOFF
        ):
            applicable_regime = "IEA_1872_SEC_90"
            regime_desc = (
                "Section 90 IEA (Indian Evidence Act, 1872) applies by virtue of Section 170(2) BSA savings "
                "because this matter relates to a proceeding pending immediately before 1 July 2024."
            )
        elif proceeding_status == "INITIATED_ON_OR_AFTER_JULY_2024" or (
            proceeding_filing_date and proceeding_filing_date >= self.BSA_TRANSITIONAL_CUTOFF
        ):
            applicable_regime = "BSA_2023_SEC_92"
            regime_desc = (
                "Section 92 BSA (Bharatiya Sakshya Adhiniyam, 2023) applies as the general evidentiary statute "
                "for matters/proceedings instituted on or after 1 July 2024."
            )
        else:
            applicable_regime = "LEGAL_REGIME_REQUIRES_REVIEW"
            regime_desc = (
                "LEGAL_REGIME_REQUIRES_REVIEW: Under Section 170(2) BSA 2023, Section 90 IEA applies if an application, "
                "inquiry, proceeding, or appeal was pending immediately before 1 July 2024; otherwise Section 92 BSA applies. "
                "The applicable regime cannot be determined from instrument execution date alone without proceeding facts."
            )

        if not transactions:
            findings.append(
                GapFinding(
                    gap_type="INSUFFICIENT_SEARCH_WINDOW",
                    severity="CRITICAL",
                    title="No Recorded Transactions Examined",
                    description=(
                        f"Zero recorded transactions found for the requested "
                        f"{search_window_years}-year search window "
                        f"({window_start_date.year}–{reference_date.year})."
                    ),
                    evidence_context={
                        "search_window_years": search_window_years,
                        "window_start": str(window_start_date),
                        "window_end": str(reference_date),
                        "institutional_search_metadata": guideline_meta,
                        "evidentiary_regime": applicable_regime,
                    },
                    recommendation="Procure certified copies of registered deeds and SRO Encumbrance Certificates.",
                )
            )
            return findings

        # Check earliest transaction against window start
        earliest_tx = transactions[0]
        if earliest_tx.transaction_date > window_start_date:
            uncovered_years = (
                earliest_tx.transaction_date - window_start_date
            ).days // 365
            if uncovered_years > 0:
                findings.append(
                    GapFinding(
                        gap_type="GAP_IN_EXAMINED_CHAIN",
                        severity="HIGH" if uncovered_years >= self.LIMITATION_YEARS_ARTICLE_65 else "MEDIUM",
                        title=f"Root of Title Gap ({uncovered_years} Years Uncovered)",
                        description=(
                            f"The earliest examined transaction is dated {earliest_tx.transaction_date}, "
                            f"leaving {uncovered_years} years uncovered within the requested "
                            f"{search_window_years}-year examination window ({window_start_date.year}–{reference_date.year}). "
                            f"The {search_window_years}-year window reflects an institutional conveyancing practice "
                            f"({guideline_meta['guideline_source']}) rather than a universal statutory title-search requirement. "
                            f"Institutional guidelines are voluntary risk-management standards and do not constitute universal statutory mandates. "
                            f"Evidentiary context: Under Section 90 IEA / Section 92 BSA (regime determination: {applicable_regime}), "
                            f"a rebuttable presumption of proper custody, execution, and attestation applies to documents 30 years old. "
                            f"{regime_desc} "
                            f"Note: This is a judicial rule of proof, not a statutory conveyancing search mandate."
                        ),
                        evidence_context={
                            "earliest_transaction_date": str(earliest_tx.transaction_date),
                            "window_start_date": str(window_start_date),
                            "uncovered_years": uncovered_years,
                            "earliest_document_number": getattr(
                                earliest_tx.legal_instrument, "document_number", None
                            ),
                            "search_window_basis": "INSTITUTIONAL_CONVEYANCING_PRACTICE",
                            "institutional_search_metadata": guideline_meta,
                            "applicable_evidence_statute": applicable_regime,
                            "evidentiary_regime": applicable_regime,
                            "evidentiary_regime_status": (
                                "CONFIRMED"
                                if applicable_regime != "LEGAL_REGIME_REQUIRES_REVIEW"
                                else "REQUIRES_REVIEW"
                            ),
                            "evidentiary_statute_context": regime_desc,
                            "statutory_rule_distinction": (
                                "Section 92 BSA / former Section 90 IEA establishes an evidentiary presumption of proof "
                                "for documents 30 years old produced from proper custody; it does not mandate a 30-year search window."
                            ),
                            "transitional_provisions_note": (
                                "Under Section 170(2) of BSA 2023, pending proceedings immediately before 1 July 2024 continue under IEA 1872; "
                                "subsequent matters are governed by BSA 2023. Document execution date alone does not determine the regime."
                            ),
                        },
                        recommendation=(
                            f"Investigate prior title root instruments preceding {earliest_tx.transaction_date} "
                            f"if required by institutional lending or customary title standards to establish an unbroken chain of title."
                        ),
                    )
                )

        # Check for temporal gaps between successive transactions > 12 years (Limitation Act Art 65)
        for i in range(len(transactions) - 1):
            t1 = transactions[i]
            t2 = transactions[i + 1]
            gap_days = (t2.transaction_date - t1.transaction_date).days
            gap_years = gap_days // 365
            if gap_years >= self.LIMITATION_YEARS_ARTICLE_65:
                findings.append(
                    GapFinding(
                        gap_type="GAP_IN_EXAMINED_CHAIN",
                        severity="MEDIUM",
                        title=f"Substantial Temporal Interval ({gap_years} Years)",
                        description=(
                            f"An interval of {gap_years} years exists between recorded transactions on "
                            f"{t1.transaction_date} (Doc: {getattr(t1.legal_instrument, 'document_number', 'N/A')}) "
                            f"and {t2.transaction_date} (Doc: {getattr(t2.legal_instrument, 'document_number', 'N/A')}). "
                            f"While Article 65 Limitation Act 1963 provides a 12-year limitation period for a suit for possession "
                            f"based on title, limitation commences ONLY when the possession of the defendant becomes adverse to the plaintiff. "
                            f"Elapsed time between registered instruments alone does NOT prove adverse possession or invalidate legal title."
                        ),
                        evidence_context={
                            "prior_transaction_date": str(t1.transaction_date),
                            "subsequent_transaction_date": str(t2.transaction_date),
                            "gap_years": gap_years,
                            "legal_basis": "Limitation Act 1963 Schedule Article 65",
                            "legal_qualification": (
                                "Limitation clock begins only when defendant possession becomes adverse with animus possidendi; "
                                "lapse of time alone between deeds does not establish adverse possession or destroy title."
                            ),
                            "adverse_possession_established": False,
                        },
                        recommendation=(
                            "Verify intermediate revenue records (Patta / Khatauni / RTC continuity), property tax receipts, "
                            "and municipal entries to confirm uninterrupted possession and negate third-party adverse possession claims."
                        ),
                    )
                )

        return findings

    def detect_missing_links(
        self,
        transactions: List[Any],
        party_name_map: Dict[str, str],
    ) -> List[GapFinding]:
        """
        Detect executants who transfer property without an examined prior acquisition.

        Args:
            transactions: List of RecordedTransaction entities sorted chronologically.
            party_name_map: Map of party UUID string to full name.

        Returns:
            List of GapFinding objects for missing documentary links.
        """
        findings: List[GapFinding] = []
        if len(transactions) <= 1:
            return findings

        # Track set of all parties who have acquired ownership in examined transactions
        prior_claimant_names: Set[str] = set()

        for idx, tx in enumerate(transactions):
            # Check executants
            executant_ids = tx.primary_executant_ids or []
            is_first_tx = (idx == 0)

            if not is_first_tx:
                for eid in executant_ids:
                    ename = party_name_map.get(eid, "").strip().lower()
                    if not ename:
                        continue

                    # Check if this executant was a claimant in any prior transaction
                    found = False
                    for prior_name in prior_claimant_names:
                        if self._names_match(ename, prior_name):
                            found = True
                            break

                    # Check if instrument recitals explain transmission (e.g. inheritance or prior deed)
                    recital_text = getattr(
                        tx.legal_instrument, "recitals_summary", ""
                    ) or ""
                    has_recital_explanation = bool(
                        recital_text and any(
                            kw in recital_text.lower()
                            for kw in ["purchased", "inherited", "vide doc", "doc no", "gift", "will", "heir"]
                        )
                    )

                    if not found:
                        severity = "HIGH" if not has_recital_explanation else "MEDIUM"
                        findings.append(
                            GapFinding(
                                gap_type="MISSING_DOCUMENTARY_LINK",
                                severity=severity,
                                title=f"Missing Acquisition Deed for Vendor '{party_name_map.get(eid, eid)}'",
                                description=(
                                    f"Vendor '{party_name_map.get(eid, eid)}' executed transaction on {tx.transaction_date} "
                                    f"(Doc: {getattr(tx.legal_instrument, 'document_number', 'N/A')}), but no prior "
                                    f"examined conveyance or settlement transfers title to this party."
                                    + (
                                        " Recitals contain a transmission statement requiring documentary verification."
                                        if has_recital_explanation
                                        else " No recital explanation of prior title is stated."
                                    )
                                ),
                                evidence_context={
                                    "executant_id": eid,
                                    "executant_name": party_name_map.get(eid, ""),
                                    "transaction_id": str(tx.id),
                                    "transaction_date": str(tx.transaction_date),
                                    "document_number": getattr(tx.legal_instrument, "document_number", None),
                                    "has_recital_explanation": has_recital_explanation,
                                },
                                recommendation=(
                                    "Request root deed referenced in recitals or certified copy of vendor's purchase/inheritance document."
                                ),
                            )
                        )

            # Record claimants of this transaction as prospective future grantors
            # Only ownership transfers confer title to claimants
            ownership_transfer_types = {
                "CONVEYANCE_SALE",
                "GIFT_TRANSFER",
                "PARTITION_ALLOCATION",
                "FAMILY_SETTLEMENT",
                "TESTAMENTARY_DEVISE",
                "INTESTATE_SUCCESSION",
            }
            if tx.transaction_type in ownership_transfer_types:
                claimant_ids = tx.primary_claimant_ids or []
                for cid in claimant_ids:
                    cname = party_name_map.get(cid, "").strip().lower()
                    if cname:
                        prior_claimant_names.add(cname)

        return findings

    def detect_chronological_conflicts(
        self,
        relationships: List[Any],
        transactions_by_id: Dict[str, Any],
    ) -> List[GapFinding]:
        """
        Detect chronological anomalies where a subsequent transaction predates its source.

        Args:
            relationships: List of LineageRelationship entities.
            transactions_by_id: Map of transaction UUID string to RecordedTransaction.

        Returns:
            List of GapFinding objects for chronological inconsistencies.
        """
        findings: List[GapFinding] = []

        for rel in relationships:
            tx = transactions_by_id.get(str(rel.transaction_id))
            if not tx:
                continue

            # Check if source party acquired title in a known transaction
            source_tx = None
            for other_tx in transactions_by_id.values():
                if str(other_tx.id) != str(tx.id):
                    claimant_ids = other_tx.primary_claimant_ids or []
                    if str(rel.source_party_id) in claimant_ids:
                        source_tx = other_tx
                        break

            if source_tx and tx.transaction_date < source_tx.transaction_date:
                findings.append(
                    GapFinding(
                        gap_type="CHRONOLOGICAL_INCONSISTENCY",
                        severity="CRITICAL",
                        title="Chronological Order Inversion",
                        description=(
                            f"Transaction on {tx.transaction_date} (Doc: {getattr(tx.legal_instrument, 'document_number', 'N/A')}) "
                            f"is dated prior to the source acquisition transaction on {source_tx.transaction_date} "
                            f"(Doc: {getattr(source_tx.legal_instrument, 'document_number', 'N/A')}). "
                            f"A grantor cannot convey an interest before acquiring it."
                        ),
                        evidence_context={
                            "relationship_id": str(rel.id),
                            "subsequent_tx_date": str(tx.transaction_date),
                            "prior_tx_date": str(source_tx.transaction_date),
                            "source_party_id": str(rel.source_party_id),
                        },
                        recommendation="Inspect original registered deed dates for clerical error or antedated documentation.",
                    )
                )

        return findings

    def detect_share_inconsistencies(
        self,
        transactions: List[Any],
        party_name_map: Dict[str, str],
    ) -> List[GapFinding]:
        """
        Detect share over-alienation where cumulative transferred shares exceed 1.0.

        Args:
            transactions: List of RecordedTransaction entities sorted chronologically.
            party_name_map: Map of party UUID string to full name.

        Returns:
            List of GapFinding objects for share discrepancies.
        """
        findings: List[GapFinding] = []
        ownership_transfer_types = {
            "CONVEYANCE_SALE",
            "GIFT_TRANSFER",
            "PARTITION_ALLOCATION",
            "FAMILY_SETTLEMENT",
        }

        # Track cumulative share transferred by each grantor
        cumulative_grantor_shares: Dict[str, Decimal] = {}

        for tx in transactions:
            if tx.transaction_type not in ownership_transfer_types:
                continue

            share = tx.share_affected or Decimal("1.0000")
            executant_ids = tx.primary_executant_ids or []

            for eid in executant_ids:
                ename = party_name_map.get(eid, eid)
                current_total = cumulative_grantor_shares.get(ename, Decimal("0.0"))
                new_total = current_total + share
                cumulative_grantor_shares[ename] = new_total

                if new_total > Decimal("1.0001"):
                    findings.append(
                        GapFinding(
                            gap_type="SHARE_OVER_ALIENATION",
                            severity="HIGH",
                            title=f"Potential Share Over-Alienation by '{ename}'",
                            description=(
                                f"Grantor '{ename}' has cumulatively conveyed a {new_total * 100:.2f}% share "
                                f"across transactions, which exceeds 100% of the single property parcel."
                            ),
                            evidence_context={
                                "grantor_name": ename,
                                "cumulative_share": float(new_total),
                                "latest_transaction_id": str(tx.id),
                                "latest_transaction_date": str(tx.transaction_date),
                            },
                            recommendation="Review prior deeds to confirm whether grantor held an undivided share or if double-sale occurred.",
                        )
                    )

        return findings

    def detect_extent_inflation(
        self,
        transactions: List[Any],
        threshold_percent: Optional[Decimal] = None,
    ) -> List[GapFinding]:
        """
        Detect whether a subsequent conveyance states a larger land extent than the prior root deed.

        Args:
            transactions: List of RecordedTransaction entities sorted chronologically.
            threshold_percent: Configurable discrepancy threshold percentage (defaults to configured threshold, standard 5.0%).

        Returns:
            List of GapFinding objects for potential extent discrepancies.
        """
        threshold = threshold_percent if threshold_percent is not None else self.extent_threshold_percent
        findings: List[GapFinding] = []
        ownership_transfer_types = {
            "CONVEYANCE_SALE",
            "GIFT_TRANSFER",
            "PARTITION_ALLOCATION",
            "FAMILY_SETTLEMENT",
        }

        prior_extents: List[Tuple[datetime.date, str, Decimal]] = []

        for tx in transactions:
            if tx.transaction_type not in ownership_transfer_types:
                continue

            inst = getattr(tx, "legal_instrument", None)
            if not inst:
                continue

            schedules = getattr(inst, "schedules", [])
            if not schedules:
                continue

            total_sq_meters = sum(
                (s.extent_sq_meters for s in schedules if s.extent_sq_meters),
                Decimal("0.0"),
            )
            if total_sq_meters <= Decimal("0"):
                continue

            doc_num = inst.document_number or "N/A"

            # Compare against the immediately preceding conveyance extent
            if prior_extents:
                prev_date, prev_doc, prev_extent = prior_extents[-1]
                if prev_extent > Decimal("0"):
                    diff_percent = ((total_sq_meters - prev_extent) / prev_extent) * Decimal("100")
                    if diff_percent > threshold:
                        severity = "HIGH" if diff_percent > Decimal("15.0") else "MEDIUM"
                        findings.append(
                            GapFinding(
                                gap_type="LAND_EXTENT_INFLATION",
                                severity=severity,
                                title=f"Potential Land Extent Discrepancy (+{diff_percent:.1f}%)",
                                description=(
                                    f"Conveyance on {tx.transaction_date} (Doc: {doc_num}) recites an extent of {total_sq_meters:.2f} sq.m, "
                                    f"reflecting a potential discrepancy of +{diff_percent:.1f}% over the prior recorded extent of {prev_extent:.2f} sq.m "
                                    f"in deed dated {prev_date} (Doc: {prev_doc}). "
                                    f"Extent variations across historical deeds may arise from unit conversions, customary rounding, "
                                    f"resurvey/FMB corrections, or unrecorded parcel amalgamations/subdivisions and require spatial/revenue "
                                    f"verification rather than indicating an automatic title defect."
                                ),
                                evidence_context={
                                    "current_doc": doc_num,
                                    "current_extent_sq_m": float(total_sq_meters),
                                    "prior_doc": prev_doc,
                                    "prior_extent_sq_m": float(prev_extent),
                                    "discrepancy_percent": float(diff_percent),
                                    "inflation_percent": float(diff_percent),
                                    "threshold_percent": float(threshold),
                                    "potential_causes": [
                                        "UNIT_CONVERSION_VARIANCE",
                                        "CUSTOMARY_ROUNDING",
                                        "GOVERNMENT_RESURVEY_CORRECTION",
                                        "UNRECORDED_SUBDIVISION_OR_AMALGAMATION",
                                    ],
                                    "analytical_note": "Requires boundary verification and cadastral comparison before concluding title risk",
                                },
                                recommendation=(
                                    "Inspect cadastral survey records (FMB / Tippan / Bhu-Naksha), resurvey revision registers, "
                                    "and boundary descriptions (four boundaries) to reconcile extent."
                                ),
                            )
                        )

            prior_extents.append((tx.transaction_date, doc_num, total_sq_meters))

        return findings

    def detect_cycles_and_competing(
        self,
        relationships: List[Any],
        party_name_map: Dict[str, str],
    ) -> List[GapFinding]:
        """
        Detect cyclic title paths (reconveyances/buy-backs) and competing claim branches.

        Args:
            relationships: List of LineageRelationship entities.
            party_name_map: Map of party UUID string to full name.

        Returns:
            List of GapFinding objects for cycles and competing claims.
        """
        findings: List[GapFinding] = []

        # Map party IDs to their canonical identity (normalized name if available, otherwise UUID)
        identity_display_map: Dict[str, str] = {}

        def get_party_identity(pid_str: str) -> str:
            name = party_name_map.get(pid_str)
            if name and name.strip():
                ident = " ".join(name.strip().upper().split())
                identity_display_map.setdefault(ident, name.strip())
                return ident
            identity_display_map.setdefault(pid_str, pid_str)
            return pid_str

        # Build adjacency list: identity of source_party_id -> list of (identity of target_party_id, rel)
        adj: Dict[str, List[Tuple[str, Any]]] = {}
        for rel in relationships:
            # Exclude non-ownership charge and tenancy relationships
            if getattr(rel, "relationship_type", None) in (
                "MORTGAGE_CHARGE",
                "MORTGAGE_RELEASE",
                "LEASE_GRANT",
            ):
                continue
            sid = get_party_identity(str(rel.source_party_id))
            tid = get_party_identity(str(rel.target_party_id))
            adj.setdefault(sid, []).append((tid, rel))

        # Detect cycles using DFS
        visited: Set[str] = set()
        rec_stack: Set[str] = set()
        reported_cycles: Set[Tuple[str, ...]] = set()

        def dfs(node: str, path: List[str]) -> None:
            visited.add(node)
            rec_stack.add(node)

            for neighbor, rel in adj.get(node, []):
                if neighbor not in visited:
                    dfs(neighbor, path + [neighbor])
                elif neighbor in rec_stack:
                    # Cycle detected! Extract the cycle segment from path
                    try:
                        start_idx = path.index(neighbor)
                        cycle_subpath = tuple(path[start_idx:] + [neighbor])
                    except ValueError:
                        cycle_subpath = tuple(path + [neighbor])

                    if cycle_subpath not in reported_cycles:
                        reported_cycles.add(cycle_subpath)
                        cycle_names = [identity_display_map.get(ident, ident) for ident in cycle_subpath]
                        findings.append(
                            GapFinding(
                                gap_type="TEMPORAL_CYCLE",
                                severity="MEDIUM",
                                title="Cyclic Lineage Relationship (Reconveyance / Buy-Back)",
                                description=(
                                    f"A cyclic chain was detected: {' -> '.join(cycle_names)}. "
                                    f"In Indian conveyancing, cycles frequently represent legitimate reconveyances, "
                                    f"conditional sale redemptions, or familial buy-backs. "
                                    f"Verify that each link represents a distinct, genuine registered conveyance."
                                ),
                                evidence_context={
                                    "cycle_path": list(cycle_subpath),
                                    "relationship_id": str(rel.id),
                                },
                                recommendation="Review consideration amounts and recitals to distinguish bona fide reconveyance from fraudulent circular transactions.",
                            )
                        )

            rec_stack.remove(node)

        for node in list(adj.keys()):
            if node not in visited:
                dfs(node, [node])

        # Detect competing claims: same grantor conveying to multiple distinct grantees under different branches
        grantor_branches: Dict[str, Set[str]] = {}
        for rel in relationships:
            if rel.relationship_type == "COMPETING_CLAIM" or rel.hypothesis_status in ("DISPUTED", "ALTERNATIVE"):
                sid = str(rel.source_party_id)
                grantor_branches.setdefault(sid, set()).add(rel.interpretation_branch_id)

        for sid, branches in grantor_branches.items():
            if len(branches) > 1:
                sname = party_name_map.get(sid, sid)
                findings.append(
                    GapFinding(
                        gap_type="COMPETING_CLAIMS",
                        severity="CRITICAL",
                        title=f"Competing Claim Branches from Grantor '{sname}'",
                        description=(
                            f"Multiple conflicting relationship branches ({', '.join(sorted(branches))}) "
                            f"originate from grantor '{sname}'. Competing deeds for the same property interest "
                            f"represent adverse claims requiring judicial or legal officer adjudication."
                        ),
                        evidence_context={
                            "grantor_id": sid,
                            "grantor_name": sname,
                            "branches": list(branches),
                        },
                        recommendation="Review registration dates, Section 47/48 Registration Act priority, and pending litigation in e-Courts.",
                    )
                )

        return findings

    @staticmethod
    def _names_match(name1: str, name2: str) -> bool:
        """Heuristic loose matching between party names."""
        n1 = name1.strip().lower()
        n2 = name2.strip().lower()
        if n1 == n2:
            return True
        # Check subset of tokens (e.g. "Ramasamy Gounder" vs "Ramasamy")
        t1 = set(n1.split())
        t2 = set(n2.split())
        if t1 and t2 and (t1.issubset(t2) or t2.issubset(t1)):
            return True
        return False
