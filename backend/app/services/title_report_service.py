"""
LandGov AI — Module 2 Title Report Service.

Orchestrator for evidence-based title risk evaluation and report generation:
- Aggregates property parcels, legal instruments, transactions, and lineage graphs
- Coordinates encumbrance analysis and multi-source cross-verification reconciliation
- Executes deterministic TitleRiskEvaluator to compute Title Integrity Index (0–100)
- Enforces the 5 approved non-guarantee analytical classifications
- Records explicit examination limitations, coverage scope, and statutory disclaimers
- Manages dual-custody supervisory review and approval workflows
- Formats structured exports (Markdown, Plain Text, JSON)

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-017, FR-M2-018)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.6)
"""

import datetime
import json
import logging
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, LandGovError
from app.models.module2.property import Property
from app.models.module2.title_report import TitleExaminationReport
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.title_report_repo import TitleReportRepository
from app.schemas.module2.encumbrance import PropertyEncumbranceAnalysisResponse
from app.schemas.module2.reconciliation import PropertyReconciliationResponse
from app.schemas.module2.title_report import (
    TitleReportExportResponse,
)
from app.services.encumbrance_service import EncumbranceService
from app.services.lineage_gap_detector import GapFinding
from app.services.lineage_graph import LineageGraph
from app.services.lineage_service import LineageService
from app.services.reconciliation_service import ReconciliationService
from app.services.title_risk_evaluator import TitleRiskEvaluationResult, TitleRiskEvaluator

logger = logging.getLogger(__name__)

STATUTORY_DISCLAIMERS_TEMPLATE = (
    "STATUTORY LEGAL NOTICES AND NON-GUARANTEE OF TITLE DISCLAIMER:\n"
    "1. Non-Guarantee of Title (Presumptive Deed Registration System): Under the Indian Registration Act 1908 "
    "(Sections 17 and 49), document registration records the transaction and creates public constructive notice, but does "
    "not confer a State guarantee of indefeasible title (distinction from the Torrens title system). This Title "
    "Examination Report represents an analytical assessment derived strictly from digitized records provided for "
    "examination and does not constitute a legal certification or judicial guarantee of clear title.\n"
    "2. Revenue Register Entries (Fiscal Nature): In accordance with settled Supreme Court precedents "
    "(Sawarni v. Inder Kaur (1996) 6 SCC 223; Bhimabai Mahadeo Kambekar v. Arthur Import & Export Co. (2019) 3 SCC 191; "
    "Jitendra Singh v. State of Madhya Pradesh 2021 SCC OnLine SC 802), mutation entries in administrative revenue registers "
    "(such as Patta, Chitta, Khatauni, Jamabandi, or Pahani) are maintained exclusively for fiscal and land revenue "
    "assessment purposes and do not create, extinguish, or judicially certify title to immovable property.\n"
    "3. Transfer of Property Act Conveyance Requirements: Under Suraj Lamp & Industries Pvt. Ltd. v. State of Haryana "
    "(2012) 1 SCC 656, immovable property can only be legally transferred by a registered conveyance deed. "
    "General Power of Attorney (GPA), Agreement to Sell (ATS), customary Power of Attorney sales, or testamentary instruments "
    "do not convey proprietary title and cannot substitute for registered deeds.\n"
    "4. Evidentiary Presumption & Transitional Law: The evidentiary presumption for 30-year-old documents under "
    "Section 92 of the Bharatiya Sakshya Adhiniyam 2023 (or former Section 90 of the Indian Evidence Act 1872) is a "
    "rebuttable rule of judicial evidence concerning document execution and proper custody. Under BSA Section 170(2), "
    "former IEA provisions are preserved strictly for proceedings pending immediately prior to 1 July 2024, whereas "
    "proceedings initiated thereafter are governed by the BSA 2023. This statutory evidentiary presumption is distinct "
    "from institutional title-search practices (e.g. 30-year bank search guidelines), which are non-statutory diligence "
    "conventions and do not mandate a universal substantive title-search period nor establish conclusive title ownership.\n"
    "5. Limitation Act & Adverse Possession: Under Article 65 of the Limitation Act 1963, suits for possession based on "
    "proprietary title are subject to a 12-year limitation period running from the date defendant possession becomes adverse. "
    "Mere elapsed time alone does not establish adverse possession or invalidate title. Actual site occupancy, physical possession, "
    "and quiet enjoyment cannot be established from registered deeds alone and must be verified via on-site physical inspection."
)

EXAMINATION_LIMITATIONS_TEMPLATE = (
    "SCOPE LIMITATIONS AND UNEXAMINED BOUNDARIES:\n"
    "1. Source Scope: Examination is strictly confined to digitized legal instruments, registered deed memorials, "
    "revenue register extracts, and Encumbrance Certificates uploaded to the LandGov AI system for the designated parcel.\n"
    "2. Unexamined Areas: The following matters are outside the scope of this automated documentary examination:\n"
    "   - Physical demarcations, on-site boundary measurements, and actual boundary wall verifications.\n"
    "   - Current site occupancy, tenancy claims, physical possession, or squatter rights.\n"
    "   - Unregistered oral family arrangements, partitions, or unrecorded inheritances.\n"
    "   - Unnotified court proceedings, lis pendens, or pending injunctions outside SRO Book I / Book II indices.\n"
    "   - Statutory acquisition notices under the RFCTLARR Act 2013 or municipal zoning/master-plan reservation notices.\n"
    "   - Municipal property tax arrears, water/electricity service attachments, or local body betterment charges.\n"
    "3. Mandatory Physical Inspection: A physical inspection of the property and independent local inquiry are "
    "indispensable prerequisites prior to concluding any conveyance, mortgage, or financial transaction."
)


class TitleReportService:
    """Service orchestrating evidence-based title risk evaluation and report lifecycle."""

    def __init__(
        self,
        db: AsyncSession,
        report_repo: TitleReportRepository,
        property_repo: PropertyRepository,
        instrument_repo: InstrumentRepository,
        lineage_repo: LineageRepository,
        encumbrance_repo: EncumbranceRepository,
        reconciliation_repo: ReconciliationRepository,
        lineage_service: Optional[LineageService] = None,
        encumbrance_service: Optional[EncumbranceService] = None,
        reconciliation_service: Optional[ReconciliationService] = None,
        risk_evaluator: Optional[TitleRiskEvaluator] = None,
    ) -> None:
        self.db = db
        self._report_repo = report_repo
        self._property_repo = property_repo
        self._instrument_repo = instrument_repo
        self._lineage_repo = lineage_repo
        self._enc_repo = encumbrance_repo
        self._recon_repo = reconciliation_repo

        self._lineage_service = lineage_service or LineageService(
            db=db,
            property_repo=property_repo,
            instrument_repo=instrument_repo,
            lineage_repo=lineage_repo,
        )
        self._enc_service = encumbrance_service or EncumbranceService(
            db=db,
            encumbrance_repo=encumbrance_repo,
            property_repo=property_repo,
        )
        self._recon_service = reconciliation_service or ReconciliationService(
            db=db,
            reconciliation_repo=reconciliation_repo,
            property_repo=property_repo,
            instrument_repo=instrument_repo,
            lineage_repo=lineage_repo,
            encumbrance_repo=encumbrance_repo,
        )
        self._risk_evaluator = risk_evaluator or TitleRiskEvaluator()

    async def generate_title_report(
        self,
        property_id: uuid.UUID,
        search_period_years: int = 30,
        user_id: Optional[uuid.UUID] = None,
        include_disputed: bool = True,
        extent_variance_threshold: float = 5.0,
    ) -> TitleExaminationReport:
        """
        Generate a comprehensive, evidence-based Title Examination Report for a parcel.
        """
        # 1. Fetch and validate property parcel
        prop: Optional[Property] = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        if not user_id:
            raise LandGovError(
                code="UNAUTHENTICATED_PREPARATION",
                message="A valid user ID is required to generate and audit a Title Examination Report.",
                status_code=400,
            )

        # 2. Establish search examination window
        today = datetime.date.today()
        start_date = today - datetime.timedelta(days=int(search_period_years * 365.25))

        # 3. Fetch primary instruments and transactions
        instruments, total_inst = await self._instrument_repo.find_by_property(property_id, limit=1000)
        transactions = await self._lineage_repo.get_transactions_by_property(property_id)
        relationships = await self._lineage_repo.get_relationships_by_property(property_id)

        # 4. Generate/fetch Lineage Graph and Gaps
        lineage_graph: LineageGraph = await self._lineage_service.get_lineage_graph(
            property_id=property_id,
            search_window_years=search_period_years,
            include_rejected=False,
        )
        lineage_gaps: List[GapFinding] = await self._lineage_service.get_gap_findings(
            property_id=property_id,
            search_window_years=search_period_years,
        )

        # 5. Fetch Encumbrance Analysis
        encumbrance_analysis: Optional[PropertyEncumbranceAnalysisResponse] = None
        try:
            encumbrance_analysis = await self._enc_service.get_property_encumbrance_analysis(property_id)
        except Exception as exc:
            logger.warning("Encumbrance analysis failed or incomplete for property %s: %s", property_id, exc)

        # 6. Fetch Reconciliation Results
        reconciliation_result: Optional[PropertyReconciliationResponse] = None
        try:
            reconciliation_result = await self._recon_service.get_property_reconciliation(property_id)
        except Exception as exc:
            logger.warning("Reconciliation lookup failed for property %s: %s", property_id, exc)

        # 7. Execute deterministic TitleRiskEvaluator
        eval_result: TitleRiskEvaluationResult = self._risk_evaluator.evaluate(
            property_id=property_id,
            search_period_years=search_period_years,
            instruments=instruments,
            transactions=transactions,
            relationships=relationships,
            presumptive_owners=lineage_graph.presumptive_current_owners,
            lineage_gaps=lineage_gaps,
            encumbrance_analysis=encumbrance_analysis,
            reconciliation_result=reconciliation_result,
        )

        # 8. Synthesize Examined Records Coverage
        doc_dates = [inst.execution_date for inst in instruments if inst.execution_date is not None]
        date_range_str = (
            f"{min(doc_dates).isoformat()} to {max(doc_dates).isoformat()}"
            if doc_dates
            else f"{start_date.isoformat()} to {today.isoformat()}"
        )
        record_types = sorted(list({inst.instrument_type for inst in instruments}))

        rev_count = 0
        enc_count = 0
        missing_docs = []
        if reconciliation_result and reconciliation_result.coverage_summary:
            cov = reconciliation_result.coverage_summary
            rev_count = cov.total_revenue_documents_examined
            enc_count = cov.total_encumbrance_records_examined
            missing_docs = list(cov.missing_document_types)
        elif encumbrance_analysis:
            enc_count = len(encumbrance_analysis.charges)

        if not missing_docs:
            if not any(t in {"SALE_DEED", "GIFT_DEED", "PARTITION_DEED"} for t in record_types):
                missing_docs.append("REGISTERED_TITLE_DEED")
            if enc_count == 0:
                missing_docs.append("ENCUMBRANCE_CERTIFICATE")
            if rev_count == 0:
                missing_docs.append("REVENUE_PATTA_PASSBOOK")

        total_docs = len(instruments) + rev_count + enc_count

        coverage_data: Dict[str, Any] = {
            "total_documents_examined": total_docs,
            "total_instruments_count": len(instruments),
            "total_revenue_documents_count": rev_count,
            "total_encumbrance_records_count": enc_count,
            "date_range": date_range_str,
            "examined_record_types": record_types,
            "missing_document_types": missing_docs,
            "unexamined_gaps": [g.description for g in lineage_gaps if g.gap_type in ("BREAK_IN_CHAIN", "MISSING_ROOT_DEED")],
            "search_window_basis": (
                f"CONFIGURABLE_INSTITUTIONAL_SEARCH_PRACTICE ({search_period_years}-year window; "
                "institutional standards e.g. SBI/NHB; non-statutory presumption)"
            ),
            "score_heuristic_notice": eval_result.score_heuristic_notice,
            "evaluation_notes": eval_result.evaluation_notes,
        }

        # 9. Format Presumptive Current Owners
        presumptive_owners_data: List[Dict[str, Any]] = []
        for owner in lineage_graph.presumptive_current_owners:
            p_name = getattr(owner, "party_name", None) or getattr(owner, "name", "Unknown")
            p_share = float(owner.share) if owner.share is not None else 1.0
            p_basis = str(getattr(owner, "basis_transaction", None) or getattr(owner, "root_deed", "N/A"))
            p_acq_date = None
            if hasattr(owner, "acquisition_date") and owner.acquisition_date:
                p_acq_date = owner.acquisition_date.isoformat() if hasattr(owner.acquisition_date, "isoformat") else str(owner.acquisition_date)
            p_disputed = getattr(owner, "is_disputed", False)
            p_disclaimer = getattr(owner, "statutory_disclaimer", None) or (
                "Candidate interest derived solely from examined records; "
                "does not constitute a legal certification or judicial guarantee of title."
            )
            presumptive_owners_data.append({
                "name": p_name,
                "share": p_share,
                "root_deed": p_basis,
                "acquisition_date": p_acq_date,
                "is_disputed": p_disputed,
                "statutory_disclaimer": p_disclaimer,
            })

        # 10. Format Encumbrances Summary
        encumbrance_summary_data: Dict[str, Any] = {
            "active_charges_count": 0,
            "discharged_charges_count": 0,
            "unmatched_charges_count": 0,
            "total_active_secured_amount": 0.0,
            "balance_status": "NO_RECORDED_CHARGES",
            "statutory_disclaimer": "Outstanding liabilities reflect recorded principal charges; unverified against commercial bank ledgers.",
            "charges": [],
        }
        if encumbrance_analysis:
            fls = encumbrance_analysis.financial_liability_summary
            active_sec_amt = 0.0
            bal_status = "BALANCE_UNVERIFIED"
            disclaimer = "Outstanding liabilities reflect recorded principal charges; unverified against commercial bank ledgers."
            if fls:
                active_sec_amt = float(
                    getattr(fls, "estimated_remaining_principal", None)
                    or getattr(fls, "total_encumbered_principal", None)
                    or getattr(fls, "total_active_secured_amount", None)
                    or 0.0
                )
                bal_status = getattr(fls, "balance_status", "BALANCE_UNVERIFIED")
                disclaimer = getattr(fls, "statutory_disclaimer", disclaimer)

            encumbrance_summary_data = {
                "active_charges_count": encumbrance_analysis.active_charges_count,
                "discharged_charges_count": encumbrance_analysis.discharged_charges_count,
                "unmatched_charges_count": encumbrance_analysis.unmatched_charges_count,
                "total_active_secured_amount": active_sec_amt,
                "balance_status": bal_status,
                "statutory_disclaimer": disclaimer,
                "charges": [
                    {
                        "encumbrance_id": str(
                            getattr(c, "id", None) or getattr(c, "encumbrance_id", "")
                        ),
                        "charge_status": c.charge_status,
                        "secured_amount": (
                            float(c.encumbered_amount)
                            if getattr(c, "encumbered_amount", None) is not None
                            else (
                                float(c.secured_amount)
                                if getattr(c, "secured_amount", None) is not None
                                else None
                            )
                        ),
                        "claimant_name": (
                            getattr(c, "claimant_name", None)
                            or getattr(c, "mortgagee_name", None)
                        ),
                        "charge_nature": getattr(c, "charge_nature", None),
                        "entry_date": (
                            c.search_period_start.isoformat()
                            if getattr(c, "search_period_start", None)
                            else (
                                c.entry_date.isoformat()
                                if getattr(c, "entry_date", None)
                                else None
                            )
                        ),
                    }
                    for c in encumbrance_analysis.charges
                ],
            }

        # 11. Format Reconciliation Summary
        reconciliation_summary_data: Dict[str, Any] = {
            "total_discrepancies": 0,
            "unresolved_discrepancies": 0,
            "critical_discrepancies": 0,
            "extent_variance_percentage": 0.0,
            "discrepancy_categories": [],
        }
        if reconciliation_result:
            ext_variances = [
                float(d.variance_percentage)
                for d in reconciliation_result.discrepancies
                if getattr(d, "variance_percentage", None) is not None
            ]
            reconciliation_summary_data = {
                "total_discrepancies": reconciliation_result.total_discrepancies,
                "unresolved_discrepancies": reconciliation_result.unresolved_count,
                "critical_discrepancies": (
                    reconciliation_result.discrepancy_summary.critical
                    if getattr(reconciliation_result, "discrepancy_summary", None)
                    else sum(1 for d in reconciliation_result.discrepancies if d.severity == "CRITICAL")
                ),
                "extent_variance_percentage": max(ext_variances, default=0.0),
                "discrepancy_categories": list({d.discrepancy_category for d in reconciliation_result.discrepancies}),
            }

        # 12. Persist TitleExaminationReport with concurrency collision protection
        created_report: Optional[TitleExaminationReport] = None
        for attempt in range(5):
            ref_no = await self._report_repo.generate_reference_number(attempt=attempt)
            report = TitleExaminationReport(
                id=uuid.uuid4(),
                property_id=property_id,
                report_reference_no=ref_no,
                search_period_years=search_period_years,
                search_start_date=start_date,
                search_end_date=today,
                analytical_classification=eval_result.analytical_classification,
                title_integrity_index=eval_result.title_integrity_index,
                examined_records_coverage=coverage_data,
                examination_limitations=EXAMINATION_LIMITATIONS_TEMPLATE,
                red_flags=eval_result.red_flags,
                current_presumptive_owners=presumptive_owners_data,
                active_encumbrances_summary=encumbrance_summary_data,
                reconciliation_summary=reconciliation_summary_data,
                statutory_disclaimers=STATUTORY_DISCLAIMERS_TEMPLATE,
                prepared_by_user_id=user_id,
                approved_by_user_id=None,
                approved_at=None,
            )
            try:
                async with self.db.begin_nested():
                    self.db.add(report)
                    await self.db.flush()
                created_report = report
                break
            except Exception as exc:
                if "report_reference_no" in str(exc) or "unique constraint" in str(exc).lower():
                    logger.warning(
                        "Collision on reference number %s (attempt %d). Retrying with entropy...",
                        ref_no,
                        attempt,
                    )
                    continue
                raise

        if created_report is None:
            raise LandGovError(
                code="REPORT_GENERATION_FAILED",
                message="Failed to generate unique Title Examination Report reference sequence after retries.",
                status_code=500,
            )
        return created_report

    async def get_report_by_id(self, report_id: uuid.UUID) -> TitleExaminationReport:
        """Fetch a single TitleExaminationReport by UUID."""
        report = await self._report_repo.get_by_id(report_id)
        if not report:
            raise EntityNotFoundError(entity="TitleExaminationReport", entity_id=str(report_id))
        return report

    async def get_report_by_reference_no(self, reference_no: str) -> TitleExaminationReport:
        """Fetch a single report by its unique audit reference number."""
        report = await self._report_repo.get_by_reference_no(reference_no)
        if not report:
            raise EntityNotFoundError(entity="TitleExaminationReport", entity_id=reference_no)
        return report

    async def get_reports_by_property(
        self, property_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> Tuple[List[TitleExaminationReport], int]:
        """Fetch all TitleExaminationReports for a parcel, ordered newest first."""
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        reports = await self._report_repo.get_by_property_id(property_id, limit=limit, offset=offset)
        # Count total reports for parcel
        all_reports = await self._report_repo.get_by_property_id(property_id, limit=1000, offset=0)
        return reports, len(all_reports)

    async def approve_title_report(
        self, report_id: uuid.UUID, supervisor_user_id: uuid.UUID, notes: str
    ) -> TitleExaminationReport:
        """
        Approve a Title Examination Report under dual-custody verification.
        Enforces that the approving supervisor cannot be the preparing officer.
        """
        report = await self._report_repo.get_by_id(report_id, for_update=True)
        if not report:
            raise EntityNotFoundError(entity="TitleExaminationReport", entity_id=str(report_id))

        # Dual-custody enforcement: Preparer cannot approve their own report
        if report.prepared_by_user_id == supervisor_user_id:
            raise LandGovError(
                code="SELF_APPROVAL_PROHIBITED",
                message="Dual custody requirement: An officer cannot approve a Title Examination Report they prepared.",
                status_code=403,
            )

        # Check if already approved (immutability enforcement)
        if report.approved_by_user_id is not None:
            raise LandGovError(
                code="REPORT_ALREADY_APPROVED",
                message=f"Title Examination Report {report.report_reference_no} has already been approved and is legally locked against modification.",
                status_code=409,
            )

        report.approved_by_user_id = supervisor_user_id
        report.approved_at = datetime.datetime.now(datetime.timezone.utc)

        # Append supervisory review notes into examined coverage
        coverage = dict(report.examined_records_coverage or {})
        coverage["supervisory_approval"] = {
            "approved_by": str(supervisor_user_id),
            "approved_at": report.approved_at.isoformat(),
            "notes": notes.strip(),
        }
        report.examined_records_coverage = coverage

        updated = await self._report_repo.update_report(report)
        return updated

    async def export_title_report(
        self, report_id: uuid.UUID, export_format: str = "MARKDOWN"
    ) -> TitleReportExportResponse:
        """
        Export a structured, human-readable Title Examination Report.
        Formats: MARKDOWN, TEXT, JSON.
        """
        report = await self.get_report_by_id(report_id)
        fmt = export_format.upper().strip()

        if fmt == "JSON":
            content_dict = {
                "id": str(report.id),
                "property_id": str(report.property_id),
                "report_reference_no": report.report_reference_no,
                "search_period_years": report.search_period_years,
                "search_start_date": report.search_start_date.isoformat(),
                "search_end_date": report.search_end_date.isoformat(),
                "analytical_classification": report.analytical_classification,
                "title_integrity_index": report.title_integrity_index,
                "score_methodology_notice": report.examined_records_coverage.get(
                    "score_heuristic_notice",
                    "Institutional rule-based analytical heuristic (scale 0-100); not a legal title guarantee.",
                ),
                "examined_records_coverage": report.examined_records_coverage,
                "examination_limitations": report.examination_limitations,
                "red_flags": report.red_flags,
                "current_presumptive_owners": report.current_presumptive_owners,
                "active_encumbrances_summary": report.active_encumbrances_summary,
                "reconciliation_summary": report.reconciliation_summary,
                "statutory_disclaimers": report.statutory_disclaimers,
                "prepared_by_user_id": str(report.prepared_by_user_id),
                "approved_by_user_id": str(report.approved_by_user_id) if report.approved_by_user_id else None,
                "approved_at": report.approved_at.isoformat() if report.approved_at else None,
                "created_at": report.created_at.isoformat(),
            }
            content = json.dumps(content_dict, indent=2)
        elif fmt == "TEXT":
            content = self._format_plain_text(report)
        else:  # Default MARKDOWN
            content = self._format_markdown(report)

        return TitleReportExportResponse(
            report_reference_no=report.report_reference_no,
            property_id=report.property_id,
            export_format=fmt,
            content=content,
            generated_at=datetime.datetime.now(datetime.timezone.utc),
        )

    def _format_markdown(self, report: TitleExaminationReport) -> str:
        """Format report into full GitHub-flavored Markdown audit document."""
        lines: List[str] = []
        lines.append(f"# TITLE EXAMINATION REPORT — {report.report_reference_no}")
        lines.append("")
        lines.append(f"**Cadastral Parcel UUID:** `{report.property_id}`  ")
        lines.append(f"**Examination Date:** {report.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}  ")
        lines.append(f"**Search Period:** {report.search_period_years} Years ({report.search_start_date} to {report.search_end_date})  ")
        status_label = "APPROVED" if report.approved_by_user_id else "PENDING_SUPERVISORY_REVIEW"
        lines.append(f"**Supervisory Status:** `{status_label}`  ")
        lines.append("")
        lines.append("---")
        lines.append("")

        lines.append("## 1. Executive Summary & Analytical Assessment")
        lines.append("")
        lines.append(f"- **Analytical Classification:** `{report.analytical_classification}`")
        lines.append(f"- **Title Integrity Index:** **{report.title_integrity_index} / 100**")
        heuristic_notice = report.examined_records_coverage.get(
            "score_heuristic_notice",
            "Institutional rule-based analytical heuristic (scale 0-100); not a legal title guarantee.",
        )
        lines.append(f"- **Heuristic Notice:** *{heuristic_notice}*")
        eval_notes = report.examined_records_coverage.get("evaluation_notes", "No specific analytical notes recorded.")
        lines.append(f"- **Assessment Rationale:** {eval_notes}")
        lines.append("")

        lines.append("## 2. Presumptive Titleholders (Lineage Derivation)")
        lines.append("")
        if report.current_presumptive_owners:
            for idx, po in enumerate(report.current_presumptive_owners, 1):
                name = po.get("name", "Unknown")
                share = po.get("share", 1.0)
                root_deed = po.get("root_deed", "N/A")
                acq_date = po.get("acquisition_date", "N/A")
                disputed = po.get("is_disputed", False)
                disp_str = " (DISPUTED)" if disputed else ""
                lines.append(f"{idx}. **{name}** — Share: {share * 100:.1f}%{disp_str}")
                lines.append(f"   - Root Acquisition Deed: {root_deed}")
                lines.append(f"   - Acquisition Date: {acq_date}")
        else:
            lines.append("*No candidate titleholders could be derived from examined records.*")
        lines.append("")

        lines.append("## 3. Examined Records Coverage & Scope Boundaries")
        lines.append("")
        cov = report.examined_records_coverage or {}
        lines.append(f"- **Total Documents Examined:** {cov.get('total_documents_examined', 0)}")
        lines.append(f"- **Primary Legal Instruments:** {cov.get('total_instruments_count', 0)}")
        lines.append(f"- **Revenue Records Examined:** {cov.get('total_revenue_documents_count', 0)}")
        lines.append(f"- **Encumbrance Records Examined:** {cov.get('total_encumbrance_records_count', 0)}")
        lines.append(f"- **Record Date Span:** {cov.get('date_range', 'N/A')}")
        lines.append(f"- **Record Types Examined:** {', '.join(cov.get('examined_record_types', [])) or 'None'}")
        if cov.get("missing_document_types"):
            lines.append(f"- **Missing Document Types:** {', '.join(cov.get('missing_document_types', []))}")
        lines.append(f"- **Search Window Methodology:** {cov.get('search_window_basis', 'N/A')}")
        lines.append("")
        lines.append("### Scope Limitations")
        lines.append(report.examination_limitations)
        lines.append("")

        lines.append("## 4. Red Flags & Specific Documentary Defects")
        lines.append("")
        if report.red_flags:
            for idx, rf in enumerate(report.red_flags, 1):
                lines.append(f"### 4.{idx} [{rf.get('severity', 'WARNING')}] {rf.get('code', 'DEFECT')}")
                lines.append(f"- **Description:** {rf.get('description', '')}")
                if rf.get("legal_implication"):
                    lines.append(f"- **Legal Implication:** {rf.get('legal_implication')}")
                lines.append("")
        else:
            lines.append("*Zero material red flags or documentary defects detected in examined records.*")
            lines.append("")

        lines.append("## 5. Active Encumbrances & Financial Liabilities")
        lines.append("")
        enc = report.active_encumbrances_summary or {}
        lines.append(f"- **Active Unreleased Charges:** {enc.get('active_charges_count', 0)}")
        lines.append(f"- **Discharged Charges:** {enc.get('discharged_charges_count', 0)}")
        lines.append(f"- **Total Active Secured Amount:** INR {enc.get('total_active_secured_amount', 0.0):,.2f}")
        lines.append(f"- **Balance Verification Status:** `{enc.get('balance_status', 'N/A')}`")
        if enc.get("statutory_disclaimer"):
            lines.append(f"- **Liability Notice:** {enc.get('statutory_disclaimer')}")
        lines.append("")

        lines.append("## 6. Deed vs Revenue Register Reconciliation")
        lines.append("")
        rec = report.reconciliation_summary or {}
        lines.append(f"- **Total Discrepancies:** {rec.get('total_discrepancies', 0)}")
        lines.append(f"- **Unresolved Discrepancies:** {rec.get('unresolved_discrepancies', 0)}")
        lines.append(f"- **Critical Discrepancies:** {rec.get('critical_discrepancies', 0)}")
        lines.append(f"- **Extent Variance:** {rec.get('extent_variance_percentage', 0.0):.2f}%")
        lines.append("")

        lines.append("## 7. Mandatory Statutory Notices & Non-Guarantee Disclaimers")
        lines.append("")
        lines.append(report.statutory_disclaimers)
        lines.append("")

        lines.append("## 8. Audit Trail & Custody Sign-off")
        lines.append("")
        lines.append(f"- **Prepared By User UUID:** `{report.prepared_by_user_id}`")
        lines.append(f"- **Prepared At:** {report.created_at.isoformat()}")
        if report.approved_by_user_id:
            lines.append(f"- **Approved By Supervisor UUID:** `{report.approved_by_user_id}`")
            lines.append(f"- **Approved At:** {report.approved_at.isoformat() if report.approved_at else 'N/A'}")
            sup_notes = cov.get("supervisory_approval", {}).get("notes", "No notes recorded.")
            lines.append(f"- **Supervisor Review Notes:** {sup_notes}")
        else:
            lines.append("- **Approval Status:** Awaiting supervisory legal review and sign-off.")
        lines.append("")

        return "\n".join(lines)

    def _format_plain_text(self, report: TitleExaminationReport) -> str:
        """Format report into plain text document."""
        md = self._format_markdown(report)
        # Strip simple markdown characters
        text = md.replace("# ", "").replace("## ", "").replace("### ", "").replace("**", "").replace("`", "")
        return text
