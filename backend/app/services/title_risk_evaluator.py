"""
LandGov AI — Module 2 TitleRiskEvaluator.

Deterministic, evidence-linked title risk evaluation engine:
- Rule-based heuristic scoring across lineage gaps, encumbrance states, and revenue discrepancies
- Title Integrity Index (0–100) computation with transparent, explainable deduction breakdowns
- Evidence-based analytical classification (5 mandatory non-guarantee classifications)
- Red-flag and documentary defect cataloging

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-017)
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 7)
"""

import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.models.module2.instrument import LegalInstrument
from app.models.module2.lineage import LineageRelationship
from app.models.module2.transaction import RecordedTransaction
from app.schemas.module2.encumbrance import PropertyEncumbranceAnalysisResponse
from app.schemas.module2.reconciliation import PropertyReconciliationResponse
from app.services.lineage_gap_detector import GapFinding
from app.services.lineage_graph import PresumptiveCurrentOwner


@dataclass
class RiskDeduction:
    """An explainable deduction component reducing the Title Integrity Index."""

    category: str  # LINEAGE, ENCUMBRANCE, RECONCILIATION, COVERAGE
    code: str
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW
    points: int
    description: str
    source_reference: Optional[str] = None


@dataclass
class TitleRiskEvaluationResult:
    """Comprehensive evaluation result produced by TitleRiskEvaluator."""

    analytical_classification: str
    title_integrity_index: int
    red_flags: List[Dict[str, Any]]
    deductions: List[RiskDeduction]
    total_deductions: int
    evaluation_notes: str
    score_heuristic_notice: str = (
        "The Title Integrity Index is an institutional rule-based analytical heuristic (scale 0-100) "
        "intended solely for internal documentary triage. It does NOT represent a legal probability "
        "of defect, an actuarial/statistical risk measure, or a judicial certificate of title."
    )


class TitleRiskEvaluator:
    """
    Deterministic rule-based evaluator computing the Title Integrity Index (0–100)
    and synthesizing evidence-based analytical classifications.
    """

    # The 5 approved, mandatory analytical classifications (strictly no "CLEAR_TITLE" or "FATAL_DEFECT")
    CLASS_NO_MATERIAL_ISSUES = "NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS"
    CLASS_POTENTIAL_ISSUES = "POTENTIAL_ISSUES_REQUIRING_REVIEW"
    CLASS_SIGNIFICANT_DISCREPANCIES = "SIGNIFICANT_DOCUMENTARY_DISCREPANCIES"
    CLASS_INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CLASS_UNRESOLVED_CONFLICTS = "UNRESOLVED_CONFLICTS"

    VALID_CLASSIFICATIONS = frozenset({
        CLASS_NO_MATERIAL_ISSUES,
        CLASS_POTENTIAL_ISSUES,
        CLASS_SIGNIFICANT_DISCREPANCIES,
        CLASS_INSUFFICIENT_EVIDENCE,
        CLASS_UNRESOLVED_CONFLICTS,
    })

    def evaluate(
        self,
        property_id: uuid.UUID,
        search_period_years: int,
        instruments: List[LegalInstrument],
        transactions: List[RecordedTransaction],
        relationships: List[LineageRelationship],
        presumptive_owners: List[PresumptiveCurrentOwner],
        lineage_gaps: List[GapFinding],
        encumbrance_analysis: Optional[PropertyEncumbranceAnalysisResponse],
        reconciliation_result: Optional[PropertyReconciliationResponse],
    ) -> TitleRiskEvaluationResult:
        """
        Evaluate all documentary evidence, compute Title Integrity Index, and assign classification.
        """
        deductions: List[RiskDeduction] = []
        red_flags: List[Dict[str, Any]] = []

        # Flags for classification triggers
        has_insufficient_evidence = False
        has_unresolved_conflicts = False
        has_significant_discrepancies = False
        has_potential_issues = False

        # ----------------------------------------------------------------------
        # 1. Documentary Evidence Coverage & Baseline Sufficiency
        # ----------------------------------------------------------------------
        title_deed_types = {"SALE_DEED", "GIFT_DEED", "PARTITION_DEED", "SETTLEMENT_DEED"}
        examined_deed_types = {inst.instrument_type for inst in instruments}
        has_primary_deed = bool(title_deed_types.intersection(examined_deed_types))

        total_docs_count = len(instruments)
        if reconciliation_result and reconciliation_result.coverage_summary:
            cov = reconciliation_result.coverage_summary
            total_docs_count = (
                cov.total_instruments_examined
                + cov.total_revenue_documents_examined
                + cov.total_encumbrance_records_examined
            )

        # Check for missing primary title deed
        if not has_primary_deed:
            has_insufficient_evidence = True
            deductions.append(
                RiskDeduction(
                    category="COVERAGE",
                    code="MISSING_REGISTERED_TITLE_DEED",
                    severity="CRITICAL",
                    points=35,
                    description="Zero registered conveyance, gift, or partition title deeds available in examined records.",
                    source_reference=str(property_id),
                )
            )
            red_flags.append({
                "severity": "CRITICAL",
                "code": "MISSING_REGISTERED_TITLE_DEED",
                "description": "No primary title deed of acquisition (Sale, Gift, Partition) present in repository.",
                "legal_implication": "Title cannot be established without primary registered instruments of conveyance (Section 17, Registration Act 1908).",
            })

        # Check for missing Encumbrance Certificate
        has_ec = False
        if encumbrance_analysis is not None:
            has_ec = True
        elif reconciliation_result and reconciliation_result.coverage_summary:
            has_ec = "ENCUMBRANCE_CERTIFICATE" not in reconciliation_result.coverage_summary.missing_document_types

        if not has_ec:
            has_insufficient_evidence = True
            deductions.append(
                RiskDeduction(
                    category="COVERAGE",
                    code="MISSING_ENCUMBRANCE_CERTIFICATE",
                    severity="HIGH",
                    points=25,
                    description=f"No certified Encumbrance Certificate uploaded for {search_period_years}-year examination window.",
                    source_reference=str(property_id),
                )
            )
            red_flags.append({
                "severity": "HIGH",
                "code": "MISSING_ENCUMBRANCE_CERTIFICATE",
                "description": "Encumbrance state unverified against SRO Book II registers due to missing Encumbrance Certificate.",
                "legal_implication": "Risk of undetected registered mortgages, court attachments, or long-term lease burdens.",
            })

        if total_docs_count < 2 and not has_primary_deed:
            has_insufficient_evidence = True

        # Check for missing revenue Patta / Passbook
        if reconciliation_result and reconciliation_result.coverage_summary:
            if "REVENUE_PATTA_PASSBOOK" in reconciliation_result.coverage_summary.missing_document_types:
                has_potential_issues = True
                deductions.append(
                    RiskDeduction(
                        category="COVERAGE",
                        code="MISSING_REVENUE_PATTA",
                        severity="MEDIUM",
                        points=10,
                        description="Administrative Patta/Chitta or Khatauni record not uploaded for parcel.",
                        source_reference=str(property_id),
                    )
                )

            if "FMB_SURVEY_SKETCH" in reconciliation_result.coverage_summary.missing_document_types:
                deductions.append(
                    RiskDeduction(
                        category="COVERAGE",
                        code="MISSING_FMB_SKETCH",
                        severity="LOW",
                        points=5,
                        description="Cadastral Field Measurement Book (FMB) survey sketch not uploaded.",
                        source_reference=str(property_id),
                    )
                )

        # ----------------------------------------------------------------------
        # 2. Lineage Gaps, Chronology, and Rival Claims
        # ----------------------------------------------------------------------
        # A. Lineage Gap Findings (with deduplication and deduction caps)
        rival_points = 0
        chrono_points = 0
        chain_break_points = 0
        disputed_points = 0

        for gap in lineage_gaps:
            if gap.gap_type in ("SHARE_OVER_ALIENATION", "RIVAL_CLAIM"):
                has_unresolved_conflicts = True
                if rival_points < 60:
                    pts = min(30, 60 - rival_points)
                    rival_points += pts
                    deductions.append(
                        RiskDeduction(
                            category="LINEAGE",
                            code="RIVAL_CLAIM_OVER_ALIENATION",
                            severity="CRITICAL",
                            points=pts,
                            description=gap.description or "Grantor alienated aggregate share exceeding 100% across multiple conveyances.",
                        )
                    )
                if not any(rf.get("code") == "RIVAL_CLAIM_OVER_ALIENATION" for rf in red_flags):
                    red_flags.append({
                        "severity": "CRITICAL",
                        "code": "RIVAL_CLAIM_OVER_ALIENATION",
                        "description": gap.description,
                        "legal_implication": "Under TPA Section 48 and Registration Act Section 47, rival transfers create competing claims requiring civil adjudication.",
                    })
            elif gap.gap_type in ("CHRONOLOGICAL_CONFLICT", "CHRONOLOGY_ANOMALY"):
                has_unresolved_conflicts = True
                if chrono_points < 50:
                    pts = min(25, 50 - chrono_points)
                    chrono_points += pts
                    deductions.append(
                        RiskDeduction(
                            category="LINEAGE",
                            code="CHRONOLOGICAL_INVERSION",
                            severity="CRITICAL",
                            points=pts,
                            description=gap.description or "Transaction antedates grantor acquisition date.",
                        )
                    )
                if not any(rf.get("code") == "CHRONOLOGICAL_INVERSION" for rf in red_flags):
                    red_flags.append({
                        "severity": "CRITICAL",
                        "code": "CHRONOLOGICAL_INVERSION",
                        "description": gap.description,
                        "legal_implication": "Under nemo dat quod non habet (TPA Sections 7 and 8), chronological inversion represents a candidate title chain anomaly.",
                    })
            elif gap.gap_type in ("BREAK_IN_CHAIN", "MISSING_ROOT_DEED"):
                has_potential_issues = True
                if chain_break_points < 40:
                    pts = min(20, 40 - chain_break_points)
                    chain_break_points += pts
                    deductions.append(
                        RiskDeduction(
                            category="LINEAGE",
                            code="BREAK_IN_TITLE_CHAIN",
                            severity="HIGH",
                            points=pts,
                            description=gap.description or "Unlinked transaction or gap preceding verified root of title.",
                        )
                    )
                if not any(rf.get("code") == "BREAK_IN_TITLE_CHAIN" for rf in red_flags):
                    red_flags.append({
                        "severity": "HIGH",
                        "code": "BREAK_IN_TITLE_CHAIN",
                        "description": gap.description,
                        "legal_implication": "Break in continuous derivation of title over the examination period.",
                    })
            elif gap.gap_type == "UNRESOLVED_DISPUTE":
                has_unresolved_conflicts = True
                if disputed_points == 0:
                    disputed_points = 20
                    deductions.append(
                        RiskDeduction(
                            category="LINEAGE",
                            code="DISPUTED_LINEAGE_EDGE",
                            severity="HIGH",
                            points=20,
                            description=gap.description or "Lineage transfer relationship is explicitly flagged as DISPUTED.",
                        )
                    )
                if not any(rf.get("code") == "DISPUTED_LINEAGE_EDGE" for rf in red_flags):
                    red_flags.append({
                        "severity": "HIGH",
                        "code": "DISPUTED_LINEAGE_EDGE",
                        "description": gap.description,
                        "legal_implication": "Rival or disputed chain of title edge undergoing adjudication.",
                    })

        # B. Check for active disputed edges or pending unreviewed edges in relationships
        has_disputed_edge = any(r.hypothesis_status == "DISPUTED" for r in relationships)
        if has_disputed_edge and not any(d.code == "DISPUTED_LINEAGE_EDGE" for d in deductions):
            has_unresolved_conflicts = True
            deductions.append(
                RiskDeduction(
                    category="LINEAGE",
                    code="DISPUTED_LINEAGE_EDGE",
                    severity="HIGH",
                    points=20,
                    description="One or more lineage relationship hypotheses are marked DISPUTED by reviewers.",
                )
            )

        has_unreviewed_proposed = any(r.hypothesis_status == "PROPOSED" for r in relationships)
        if has_unreviewed_proposed:
            has_potential_issues = True
            deductions.append(
                RiskDeduction(
                    category="LINEAGE",
                    code="UNREVIEWED_LINEAGE_HYPOTHESIS",
                    severity="MEDIUM",
                    points=8,
                    description="Algorithmic candidate lineage links remain in PROPOSED state pending human verification.",
                )
            )

        # ----------------------------------------------------------------------
        # 3. Encumbrance Liabilities & Unreleased Mortgages
        # ----------------------------------------------------------------------
        if encumbrance_analysis:
            active_count = encumbrance_analysis.active_charges_count
            if active_count > 0:
                has_significant_discrepancies = True
                pts = min(40, active_count * 20)
                deductions.append(
                    RiskDeduction(
                        category="ENCUMBRANCE",
                        code="ACTIVE_UNRELEASED_MORTGAGE",
                        severity="HIGH",
                        points=pts,
                        description=f"{active_count} active mortgage charge(s) remain unreleased against parcel.",
                    )
                )
                red_flags.append({
                    "severity": "HIGH",
                    "code": "ACTIVE_UNRELEASED_MORTGAGE",
                    "description": f"{active_count} active mortgage charge(s) remain unreleased against property.",
                    "legal_implication": "Under Section 55(1)(g) of the Transfer of Property Act 1882, the property remains encumbered by outstanding debt.",
                })

            if encumbrance_analysis.unmatched_charges_count > 0:
                has_potential_issues = True
                deductions.append(
                    RiskDeduction(
                        category="ENCUMBRANCE",
                        code="UNMATCHED_ENCUMBRANCE_CHARGE",
                        severity="MEDIUM",
                        points=12,
                        description=f"{encumbrance_analysis.unmatched_charges_count} charge(s) on EC cannot be matched to primary deed instruments.",
                    )
                )

            bal_status = getattr(encumbrance_analysis.financial_liability_summary, "balance_status", "BALANCE_UNVERIFIED")
            if active_count > 0 and bal_status == "BALANCE_UNVERIFIED":
                deductions.append(
                    RiskDeduction(
                        category="ENCUMBRANCE",
                        code="UNVERIFIED_MORTGAGE_BALANCE",
                        severity="MEDIUM",
                        points=10,
                        description="Outstanding mortgage balance cannot be verified due to incomplete principal/repayment evidence.",
                    )
                )

        # ----------------------------------------------------------------------
        # 4. Multi-Record Reconciliation & Discrepancies (Deduplicated)
        # ----------------------------------------------------------------------
        if reconciliation_result and reconciliation_result.discrepancies:
            unresolved_discs = [
                d for d in reconciliation_result.discrepancies
                if d.status not in ("RESOLVED", "WAIVED", "EXPLAINED")
            ]

            # 4A. Extent Disparity: Evaluate worst-case variance once to prevent double-penalization
            extent_discs = [d for d in unresolved_discs if d.discrepancy_category == "EXTENT_VARIANCE"]
            if extent_discs:
                worst_extent = max(extent_discs, key=lambda d: d.variance_percentage or 0.0)
                var = worst_extent.variance_percentage or 0.0
                if worst_extent.severity == "CRITICAL" or var > 20.0:
                    has_significant_discrepancies = True
                    deductions.append(
                        RiskDeduction(
                            category="RECONCILIATION",
                            code="CRITICAL_EXTENT_DISPARITY",
                            severity="CRITICAL",
                            points=25,
                            description=f"Critical extent variance of {var:.2f}% exceeds institutional critical threshold.",
                            source_reference=str(worst_extent.id),
                        )
                    )
                    red_flags.append({
                        "severity": "CRITICAL",
                        "code": "CRITICAL_EXTENT_DISPARITY",
                        "description": f"Extent disparity of {var:.2f}% between registered deed schedule and cadastral parcel.",
                        "legal_implication": worst_extent.legal_implication,
                    })
                elif worst_extent.severity == "HIGH" or var > 10.0:
                    has_significant_discrepancies = True
                    deductions.append(
                        RiskDeduction(
                            category="RECONCILIATION",
                            code="HIGH_EXTENT_DISPARITY",
                            severity="HIGH",
                            points=15,
                            description=f"Substantial extent variance of {var:.2f}% between deed and revenue records.",
                            source_reference=str(worst_extent.id),
                        )
                    )
                    red_flags.append({
                        "severity": "HIGH",
                        "code": "HIGH_EXTENT_DISPARITY",
                        "description": f"Extent disparity of {var:.2f}% between deed and revenue records.",
                        "legal_implication": worst_extent.legal_implication,
                    })
                else:
                    has_potential_issues = True
                    deductions.append(
                        RiskDeduction(
                            category="RECONCILIATION",
                            code="MEDIUM_EXTENT_DISPARITY",
                            severity="MEDIUM",
                            points=8,
                            description=f"Moderate extent variance of {var:.2f}% between deed schedule and revenue measurement.",
                            source_reference=str(worst_extent.id),
                        )
                    )

            # 4B. Other Reconciliation Discrepancies (deduplicated per parcel)
            for disc in unresolved_discs:
                if disc.discrepancy_category == "OWNER_MISMATCH":
                    if not any(d.code == "UNMUTATED_REVENUE_PATTA" for d in deductions):
                        has_potential_issues = True
                        deductions.append(
                            RiskDeduction(
                                category="RECONCILIATION",
                                code="UNMUTATED_REVENUE_PATTA",
                                severity="MEDIUM",
                                points=10,
                                description=f"Patta/Khatauni stands in name of '{disc.revenue_value}' rather than presumptive owner '{disc.registered_value}'.",
                                source_reference=str(disc.id),
                            )
                        )
                    if not any(rf.get("code") == "UNMUTATED_REVENUE_PATTA" for rf in red_flags):
                        red_flags.append({
                            "severity": "MEDIUM",
                            "code": "UNMUTATED_REVENUE_PATTA",
                            "description": f"Administrative revenue record lists landholder as '{disc.revenue_value}' whereas registered deed indicates presumptive interest in '{disc.registered_value}'.",
                            "legal_implication": (
                                "Under Supreme Court doctrine (Sawarni v. Inder Kaur, 1996; Bhimabai, 2019), mutation entries "
                                "do not confer legal title, but an unmutated conveyance creates fiscal ambiguity and exposure to rival revenue claims."
                            ),
                        })

                elif disc.discrepancy_category == "BOUNDARY_DRIFT":
                    if not any(d.code == "BOUNDARY_DRIFT_DETECTED" for d in deductions):
                        has_significant_discrepancies = True
                        deductions.append(
                            RiskDeduction(
                                category="RECONCILIATION",
                                code="BOUNDARY_DRIFT_DETECTED",
                                severity="MEDIUM",
                                points=10,
                                description="Boundary landmark shifts detected across successive deeds in title chain.",
                                source_reference=str(disc.id),
                            )
                        )
                    if not any(rf.get("code") == "BOUNDARY_DRIFT_DETECTED" for rf in red_flags):
                        red_flags.append({
                            "severity": "MEDIUM",
                            "code": "BOUNDARY_DRIFT_DETECTED",
                            "description": "Boundary drift detected across successive instruments in title chain.",
                            "legal_implication": disc.legal_implication,
                        })

                elif disc.discrepancy_category == "SURVEY_NUMBER_DISPARITY":
                    if not any(d.code == "SURVEY_NUMBER_DISPARITY" for d in deductions):
                        has_significant_discrepancies = True
                        deductions.append(
                            RiskDeduction(
                                category="RECONCILIATION",
                                code="SURVEY_NUMBER_DISPARITY",
                                severity="HIGH",
                                points=15,
                                description=f"Deed refers to unmapped survey number '{disc.registered_value}' not in master parcel records.",
                                source_reference=str(disc.id),
                            )
                        )
                    if not any(rf.get("code") == "SURVEY_NUMBER_DISPARITY" for rf in red_flags):
                        red_flags.append({
                            "severity": "HIGH",
                            "code": "SURVEY_NUMBER_DISPARITY",
                            "description": f"Deed references unmapped survey/subdivision identifier '{disc.registered_value}'.",
                            "legal_implication": disc.legal_implication,
                        })

        # ----------------------------------------------------------------------
        # 5. Compute Title Integrity Index (0–100) & Enforce Subordination to Defect Evidence
        # ----------------------------------------------------------------------
        total_deduction_points = sum(d.points for d in deductions)
        raw_score = max(0, min(100, 100 - total_deduction_points))
        title_integrity_index = raw_score

        # Rule: Missing core evidence and critical conflicts cannot be masked by a high numerical score.
        # Cap score below the institutional critical threshold (max 49) when core evidence is absent or conflicted.
        if has_insufficient_evidence:
            title_integrity_index = min(title_integrity_index, 49)
        elif has_unresolved_conflicts:
            title_integrity_index = min(title_integrity_index, 49)

        # ----------------------------------------------------------------------
        # 6. Assign Evidence-Based Analytical Classification (Strict Precedence)
        # ----------------------------------------------------------------------
        if has_insufficient_evidence:
            classification = self.CLASS_INSUFFICIENT_EVIDENCE
            conflict_suffix = " Critical rival or antedated transfer conflicts were also identified in available records." if has_unresolved_conflicts else ""
            notes = (
                "Classification: INSUFFICIENT_EVIDENCE. The repository lacks core evidentiary records "
                "(such as primary registered title deeds of acquisition or certified Encumbrance Certificates) "
                "necessary to conduct a substantive title search across the examination window."
                + conflict_suffix
            )
        elif has_unresolved_conflicts:
            classification = self.CLASS_UNRESOLVED_CONFLICTS
            notes = (
                "Classification: UNRESOLVED_CONFLICTS. Critical title anomalies (such as rival conveyances "
                "exceeding 100% alienated share, chronological inversions, or active disputed relationships) "
                "were detected, representing competing or inconsistent title chains requiring judicial adjudication."
            )
        elif has_significant_discrepancies or title_integrity_index < 70:
            classification = self.CLASS_SIGNIFICANT_DISCREPANCIES
            notes = (
                "Classification: SIGNIFICANT_DOCUMENTARY_DISCREPANCIES. Material documentary variances "
                "(such as unreleased active mortgages, substantial extent disparities exceeding 10%, "
                "unmapped survey numbers, or cumulative documentary variances) were identified between registered deeds and official records."
            )
        elif has_potential_issues or red_flags or title_integrity_index < 90:
            classification = self.CLASS_POTENTIAL_ISSUES
            notes = (
                "Classification: POTENTIAL_ISSUES_REQUIRING_REVIEW. The primary title chain is established, "
                "but specific administrative or minor documentary variances (such as un-mutated revenue Patta, "
                "moderate extent variance, unreviewed proposed edges, or missing ancillary sketches) warrant verification."
            )
        else:
            classification = self.CLASS_NO_MATERIAL_ISSUES
            notes = (
                "Classification: NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS. Within the specific scope "
                "of digitized records examined, the chain of title appears continuous, encumbrances are correlated "
                "with registered discharges, and revenue records reconcile without material discrepancy."
            )

        return TitleRiskEvaluationResult(
            analytical_classification=classification,
            title_integrity_index=title_integrity_index,
            red_flags=red_flags,
            deductions=deductions,
            total_deductions=total_deduction_points,
            evaluation_notes=notes,
        )
