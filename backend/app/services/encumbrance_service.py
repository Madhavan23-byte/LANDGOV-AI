"""
LandGov AI — Module 2 Encumbrance Matching & Liability Analysis Service.

Implements the business logic and analytical engine for Phase 5:
- Ingesting Form 15 and Form 16 Encumbrance Certificates
- Automatic and manual correlation of mortgage creation with discharge instruments
- Parcel-specific release tracking on multi-property mortgages
- Reconciliation between registered deeds and EC indexation records
- Detection of coverage gaps, duplicate entries, chronology conflicts, and Nil EC contradictions
- Financial liability summary with mandatory BALANCE_UNVERIFIED disclaimer

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Phase 5)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.8, 4.13)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.4)
"""

import re
import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, LandGovError
from app.models.document import Document
from app.models.module2.encumbrance import EncumbranceProperty, EncumbranceRecord
from app.models.module2.transaction import RecordedTransaction
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.property_repo import PropertyRepository
from app.schemas.module2.encumbrance import (
    CorrelateDischargeRequest,
    CorrelateDischargeResponse,
    ECLinkRequest,
    ECLinkResponse,
    EncumbranceAdjudicateRequest,
    EncumbranceDiscrepancyFinding,
    EncumbrancePropertyResponse,
    EncumbranceRecordResponse,
    FinancialLiabilitySummary,
    PropertyEncumbranceAnalysisResponse,
)


class EncumbranceService:
    """Service for encumbrance matching, EC ingestion, and liability analysis."""

    def __init__(
        self,
        db: AsyncSession,
        encumbrance_repo: EncumbranceRepository,
        property_repo: PropertyRepository,
    ) -> None:
        self.db = db
        self._enc_repo = encumbrance_repo
        self._property_repo = property_repo

    @staticmethod
    def _normalize_doc_ref(doc_ref: Optional[str]) -> str:
        """Extract core digits and year from document reference string."""
        if not doc_ref:
            return ""
        # Match patterns like 890/2010 or 890 of 2010
        match = re.search(r"(\d+)\s*(?:/|of|-)\s*(\d{4})", doc_ref, re.IGNORECASE)
        if match:
            return f"{match.group(1)}/{match.group(2)}"
        return doc_ref.strip().upper()

    @staticmethod
    def _doc_numbers_match(ref1: Optional[str], ref2: Optional[str]) -> bool:
        """Check if two document references match either verbatim or normalized."""
        if not ref1 or not ref2:
            return False
        r1, r2 = ref1.strip().upper(), ref2.strip().upper()
        if r1 == r2:
            return True
        norm1 = EncumbranceService._normalize_doc_ref(r1)
        norm2 = EncumbranceService._normalize_doc_ref(r2)
        return bool(norm1 and norm2 and norm1 == norm2)

    async def link_encumbrance_certificate(
        self, payload: ECLinkRequest
    ) -> ECLinkResponse:
        """
        Ingest an Encumbrance Certificate (Form 15 or Form 16) and link entries to property.
        Auto-correlates entries with recorded deeds and detects reconciliation discrepancies.
        """
        prop = await self._property_repo.get_by_id(payload.property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(payload.property_id))

        # Verify source document exists
        doc_stmt = select(Document).where(Document.id == payload.ec_source_document_id)
        doc_res = await self.db.execute(doc_stmt)
        ec_doc = doc_res.scalars().first()
        if not ec_doc:
            raise EntityNotFoundError(
                entity="Document", entity_id=str(payload.ec_source_document_id)
            )

        if payload.search_period_start > payload.search_period_end:
            raise LandGovError(
                code="INVALID_SEARCH_PERIOD",
                message=f"Start date {payload.search_period_start} cannot succeed end date {payload.search_period_end}",
                status_code=400,
            )

        transactions = await self._enc_repo.get_transactions_by_property(payload.property_id)
        discrepancies: List[EncumbranceDiscrepancyFinding] = []
        created_records: List[EncumbranceRecord] = []
        auto_correlated_count = 0
        unmatched_entries_count = 0

        # ----------------------------------------------------------------------
        # Form 16 (Nil Encumbrance Certificate) Handling
        # ----------------------------------------------------------------------
        if payload.ec_type == "FORM_16":
            if payload.entries:
                raise LandGovError(
                    code="NIL_EC_ENTRIES_INVALID",
                    message="Form 16 Nil Encumbrance Certificate cannot contain encumbrance entries.",
                    status_code=400,
                )

            # Check if any registered mortgages exist within the Nil EC period or prior undischarged
            for tx in transactions:
                if tx.transaction_type == "MORTGAGE_CREATION":
                    tx_sro = getattr(tx.legal_instrument, "sro_name", "") or ""
                    doc_num = getattr(tx.legal_instrument, "document_number", "N/A")
                    if payload.search_period_start <= tx.transaction_date <= payload.search_period_end:
                        # Verify SRO jurisdiction compatibility
                        if payload.sro_name and tx_sro and payload.sro_name.strip().upper() != tx_sro.strip().upper():
                            discrepancies.append(
                                EncumbranceDiscrepancyFinding(
                                    category="CROSS_JURISDICTION_UNCOVERED_MORTGAGE",
                                    severity="HIGH",
                                    title=f"Cross-Jurisdiction Mortgage Uncovered by Nil EC ({doc_num})",
                                    description=(
                                        f"Mortgage Deed (Doc No: {doc_num}) dated {tx.transaction_date} was registered "
                                        f"at SRO {tx_sro}, which differs from the Form 16 issuing SRO ({payload.sro_name}). "
                                        f"Form 16 from SRO {payload.sro_name} does not certify search across other SRO jurisdictions."
                                    ),
                                    evidence_context={
                                        "ec_document_id": str(payload.ec_source_document_id),
                                        "contradictory_transaction_id": str(tx.id),
                                        "document_number": doc_num,
                                        "mortgage_sro": tx_sro,
                                        "ec_sro": payload.sro_name,
                                        "transaction_date": str(tx.transaction_date),
                                    },
                                    recommendation=f"Obtain a certified Form 15 Encumbrance Certificate from SRO {tx_sro}.",
                                )
                            )
                        else:
                            discrepancies.append(
                                EncumbranceDiscrepancyFinding(
                                    category="CRITICAL_NIL_EC_CONTRADICTION",
                                    severity="CRITICAL",
                                    title="Nil EC Contradicted by Registered Mortgage",
                                    description=(
                                        f"A Form 16 Nil Encumbrance Certificate was issued for period "
                                        f"{payload.search_period_start} to {payload.search_period_end}, "
                                        f"yet registered Mortgage Deed (Doc No: {doc_num}) dated "
                                        f"{tx.transaction_date} exists within this search window."
                                    ),
                                    evidence_context={
                                        "ec_document_id": str(payload.ec_source_document_id),
                                        "contradictory_transaction_id": str(tx.id),
                                        "contradictory_document_number": doc_num,
                                        "transaction_date": str(tx.transaction_date),
                                        "search_period": f"{payload.search_period_start} to {payload.search_period_end}",
                                    },
                                    recommendation=(
                                        "Immediate manual verification at Sub-Registrar Office required. "
                                        "Check SRO Index II registers for indexation omissions or fraud."
                                    ),
                                )
                            )
                    elif tx.transaction_date < payload.search_period_start:
                        # Check whether this prior mortgage was already discharged
                        is_discharged = any(
                            dtx.transaction_date >= tx.transaction_date
                            and (
                                doc_num.upper() in (getattr(dtx.legal_instrument, "recitals_summary", "") or "").upper()
                                or self._normalize_doc_ref(doc_num) in (getattr(dtx.legal_instrument, "recitals_summary", "") or "")
                            )
                            for dtx in transactions
                            if dtx.transaction_type in ("MORTGAGE_DISCHARGE_RELEASE", "RECEIPT_OF_DISCHARGE")
                        )
                        if not is_discharged:
                            discrepancies.append(
                                EncumbranceDiscrepancyFinding(
                                    category="ACTIVE_MORTGAGE_OUTSIDE_NIL_EC_WINDOW",
                                    severity="HIGH",
                                    title=f"Active Prior Mortgage Outside Nil EC Window ({doc_num})",
                                    description=(
                                        f"Active Mortgage Deed (Doc No: {doc_num}) dated {tx.transaction_date} precedes "
                                        f"the Nil EC search period ({payload.search_period_start} to {payload.search_period_end}). "
                                        f"The Nil EC has incomplete temporal coverage and does not certify or extinguish prior liabilities."
                                    ),
                                    evidence_context={
                                        "document_number": doc_num,
                                        "transaction_date": str(tx.transaction_date),
                                        "search_period": f"{payload.search_period_start} to {payload.search_period_end}",
                                    },
                                    recommendation=f"Obtain an extended search Nil EC or Form 15 covering from year {tx.transaction_date.year}.",
                                )
                            )

            msg = (
                f"Form 16 Nil EC linked with {len(discrepancies)} coverage discrepancies detected: does not certify clear title."
                if discrepancies
                else "Form 16 Nil EC successfully linked for examined search window."
            )
            return ECLinkResponse(
                property_id=payload.property_id,
                ec_source_document_id=payload.ec_source_document_id,
                ec_type="FORM_16",
                records_created=0,
                auto_correlated_discharges=0,
                unmatched_entries_count=0,
                discrepancies_detected=len(discrepancies),
                charges=[],
                discrepancies=discrepancies,
                message=msg,
            )

        # ----------------------------------------------------------------------
        # Form 15 (Statement of Encumbrances) Handling
        # ----------------------------------------------------------------------
        seen_ec_entries: Set[Tuple[str, date, str, Optional[Decimal]]] = set()
        matched_tx_ids: Set[uuid.UUID] = set()

        # Separate transactions into mortgage creation vs discharge/release
        mortgage_txs = [
            t for t in transactions if t.transaction_type in ("MORTGAGE_CREATION", "COURT_ATTACHMENT", "LIS_PENDENS_NOTICE")
        ]
        discharge_txs = [
            t for t in transactions if t.transaction_type in ("MORTGAGE_DISCHARGE_RELEASE", "RECEIPT_OF_DISCHARGE")
        ]

        for entry in payload.entries:
            # Check for duplicate EC entries
            claimant_clean = entry.claimant_name.strip().upper()
            amt_dec = Decimal(str(entry.encumbered_amount)) if entry.encumbered_amount is not None else None
            entry_key = (
                self._normalize_doc_ref(entry.originating_doc_ref),
                entry.entry_date,
                claimant_clean,
                amt_dec,
            )
            if entry_key in seen_ec_entries:
                discrepancies.append(
                    EncumbranceDiscrepancyFinding(
                        category="DUPLICATE_EC_ENTRY",
                        severity="MEDIUM",
                        title=f"Duplicate EC Entry ({entry.originating_doc_ref or 'Unnumbered'})",
                        description=(
                            f"Identical charge entry appearing multiple times in the Encumbrance Certificate: "
                            f"Doc Ref: {entry.originating_doc_ref}, Date: {entry.entry_date}, Claimant: {entry.claimant_name}."
                        ),
                        evidence_context={
                            "doc_ref": entry.originating_doc_ref,
                            "entry_date": str(entry.entry_date),
                            "claimant_name": entry.claimant_name,
                        },
                        recommendation="Verify whether duplicate entries represent multiple loan tranches or SRO clerical repetition.",
                    )
                )
            seen_ec_entries.add(entry_key)

            # Match against recorded mortgage transactions with ambiguity preservation
            matched_tx: Optional[RecordedTransaction] = None
            candidate_matches: List[RecordedTransaction] = []

            for mtx in mortgage_txs:
                inst = mtx.legal_instrument
                inst_doc = getattr(inst, "document_number", "")
                if entry.originating_doc_ref and self._doc_numbers_match(entry.originating_doc_ref, inst_doc):
                    candidate_matches.append(mtx)
                elif not entry.originating_doc_ref:
                    # Secondary matching requires:
                    # 1. Matching transaction date
                    # 2. Claimant/Mortgagee verification against instrument parties
                    if mtx.transaction_date == entry.entry_date:
                        claimant_norm = entry.claimant_name.strip().upper()
                        inst_parties = [p.full_name.strip().upper() for p in getattr(inst, "parties", [])]
                        generic_words = {
                            "BANK", "LTD", "LIMITED", "CORP", "CORPORATION", "FINANCE", "FINANCIAL",
                            "HOUSING", "OF", "THE", "AND", "CO", "CO-OP", "COOPERATIVE", "SOCIETY",
                            "TRUST", "SERVICES", "INDIA", "PVT", "PRIVATE"
                        }
                        # Verbatim match or distinctive non-generic token match
                        distinctive_tokens = [
                            tok for tok in claimant_norm.split()
                            if tok not in generic_words and len(tok) >= 3
                        ]
                        name_matched = any(
                            claimant_norm in p_name or p_name in claimant_norm
                            or (distinctive_tokens and any(tok in p_name for tok in distinctive_tokens))
                            for p_name in inst_parties
                        )
                        if name_matched:
                            candidate_matches.append(mtx)

            orig_tx_id: Optional[uuid.UUID] = None
            charge_status = "ACTIVE"
            notes_text = f"EC Ref: {entry.originating_doc_ref or 'N/A'}."

            if len(candidate_matches) == 1:
                matched_tx = candidate_matches[0]
                orig_tx_id = matched_tx.id
                matched_tx_ids.add(matched_tx.id)
                # Check for amount inconsistency between deed consideration and EC amount
                if (
                    amt_dec is not None
                    and matched_tx.consideration_amount is not None
                    and amt_dec != matched_tx.consideration_amount
                ):
                    discrepancies.append(
                        EncumbranceDiscrepancyFinding(
                            category="AMOUNT_INCONSISTENCY",
                            severity="HIGH",
                            title="Discrepancy Between Deed and EC Encumbrance Amount",
                            description=(
                                f"EC reports encumbrance amount of Rs {amt_dec:,.2f}, but registered Mortgage Deed "
                                f"(Doc No: {getattr(matched_tx.legal_instrument, 'document_number', 'N/A')}) records "
                                f"consideration of Rs {matched_tx.consideration_amount:,.2f}."
                            ),
                            evidence_context={
                                "ec_amount": float(amt_dec),
                                "deed_amount": float(matched_tx.consideration_amount),
                                "document_number": getattr(matched_tx.legal_instrument, "document_number", None),
                            },
                            recommendation="Inspect mortgage deed covenant to confirm whether stamp duty or principal was misstated in EC.",
                        )
                    )
            elif len(candidate_matches) > 1:
                # Ambiguous match: multiple candidates match the same entry
                unmatched_entries_count += 1
                charge_status = "AMBIGUOUS"
                notes_text += f" Multiple candidate deeds ({len(candidate_matches)}) matched on date/criteria. Requires reviewer resolution."
                discrepancies.append(
                    EncumbranceDiscrepancyFinding(
                        category="AMBIGUOUS_EC_MATCH",
                        severity="HIGH",
                        title=f"Multiple Candidate Deeds for EC Entry ({entry.originating_doc_ref or 'Unnumbered'})",
                        description=(
                            f"The EC entry on {entry.entry_date} for claimant '{entry.claimant_name}' matches "
                            f"{len(candidate_matches)} distinct registered transactions. Ambiguity preserved for officer review."
                        ),
                        evidence_context={
                            "doc_ref": entry.originating_doc_ref,
                            "entry_date": str(entry.entry_date),
                            "claimant_name": entry.claimant_name,
                            "candidate_transaction_ids": [str(c.id) for c in candidate_matches],
                        },
                        recommendation="Review registration details and party schedules to correlate to the correct deed.",
                    )
                )
            else:
                unmatched_entries_count += 1
                charge_status = "UNMATCHED"
                notes_text += " Unmatched against registered deeds in repository."
                discrepancies.append(
                    EncumbranceDiscrepancyFinding(
                        category="UNMATCHED_EC_MORTGAGE",
                        severity="HIGH",
                        title=f"EC Mortgage Missing from Deed Repository ({entry.originating_doc_ref or 'Unnumbered'})",
                        description=(
                            f"The Encumbrance Certificate records a charge ({entry.charge_nature}) on {entry.entry_date} "
                            f"in favor of {entry.claimant_name} (Ref: {entry.originating_doc_ref}), but no registered "
                            f"deed for this transaction was uploaded or digitized."
                        ),
                        evidence_context={
                            "doc_ref": entry.originating_doc_ref,
                            "entry_date": str(entry.entry_date),
                            "claimant_name": entry.claimant_name,
                            "charge_nature": entry.charge_nature,
                        },
                        recommendation="Procure certified copy of the missing mortgage deed from jurisdictional SRO.",
                    )
                )

            # Auto-correlate with discharge transactions
            discharge_tx_id: Optional[uuid.UUID] = None
            discharge_date: Optional[date] = None
            released_amt: Optional[Decimal] = None
            remaining_amt: Optional[Decimal] = amt_dec

            for dtx in discharge_txs:
                dinst = dtx.legal_instrument
                drecitals = getattr(dinst, "recitals_summary", "") or ""
                ddoc_num = getattr(dinst, "document_number", "") or ""

                # Check if discharge mentions the originating mortgage reference
                is_match = False
                if entry.originating_doc_ref and (
                    entry.originating_doc_ref.upper() in drecitals.upper()
                    or self._normalize_doc_ref(entry.originating_doc_ref) in drecitals
                ):
                    is_match = True
                elif matched_tx and getattr(matched_tx.legal_instrument, "document_number", ""):
                    m_num = matched_tx.legal_instrument.document_number
                    if m_num.upper() in drecitals.upper() or self._normalize_doc_ref(m_num) in drecitals:
                        is_match = True

                if is_match:
                    # Chronology check: discharge cannot precede creation
                    if dtx.transaction_date < entry.entry_date:
                        discrepancies.append(
                            EncumbranceDiscrepancyFinding(
                                category="CHRONOLOGICAL_DISCHARGE_CONFLICT",
                                severity="CRITICAL",
                                title="Chronological Inconsistency in Discharge",
                                description=(
                                    f"Discharge deed (Doc: {ddoc_num}) is dated {dtx.transaction_date}, "
                                    f"which precedes the originating mortgage date {entry.entry_date}."
                                ),
                                evidence_context={
                                    "mortgage_date": str(entry.entry_date),
                                    "discharge_date": str(dtx.transaction_date),
                                    "discharge_doc": ddoc_num,
                                },
                                recommendation="Review registration stamps; discharge instrument cannot legally antedate mortgage creation.",
                            )
                        )
                        continue

                    # Safeguard: Never assume full discharge from a partial release
                    d_amount = dtx.consideration_amount
                    is_partial = (
                        "PARTIAL" in drecitals.upper()
                        or (d_amount is not None and amt_dec is not None and d_amount < amt_dec)
                    )
                    if is_partial:
                        # Partial release must be correlated explicitly or with partial amounts; do not auto-close as DISCHARGED
                        continue

                    # Correlate full discharge
                    discharge_tx_id = dtx.id
                    discharge_date = dtx.transaction_date
                    charge_status = "DISCHARGED"
                    released_amt = amt_dec
                    remaining_amt = Decimal("0.00") if amt_dec is not None else None
                    auto_correlated_count += 1
                    notes_text += f" Auto-correlated with discharge deed {ddoc_num}."
                    break

            # If still active, record missing release finding
            if charge_status == "ACTIVE":
                discrepancies.append(
                    EncumbranceDiscrepancyFinding(
                        category="MISSING_DISCHARGE_RELEASE",
                        severity="HIGH",
                        title=f"Active Mortgage without Discharge Record ({entry.originating_doc_ref or 'Active'})",
                        description=(
                            f"Mortgage created on {entry.entry_date} in favor of {entry.claimant_name} "
                            f"(Doc: {entry.originating_doc_ref}) remains active with no corresponding registered "
                            f"Deed of Reconveyance or Receipt of Discharge."
                        ),
                        evidence_context={
                            "doc_ref": entry.originating_doc_ref,
                            "entry_date": str(entry.entry_date),
                            "claimant_name": entry.claimant_name,
                            "encumbered_amount": float(amt_dec) if amt_dec is not None else None,
                        },
                        recommendation="Obtain No Objection Certificate (NOC) and registered discharge receipt from lender bank.",
                    )
                )

            enc_record = EncumbranceRecord(
                property_id=payload.property_id,
                ec_source_document_id=payload.ec_source_document_id,
                ec_type=payload.ec_type,
                search_period_start=payload.search_period_start,
                search_period_end=payload.search_period_end,
                originating_transaction_id=orig_tx_id,
                charge_nature=entry.charge_nature,
                charge_status=charge_status,
                claimant_name=entry.claimant_name.strip(),
                encumbered_amount=amt_dec,
                released_amount=released_amt,
                remaining_amount=remaining_amt,
                discharge_transaction_id=discharge_tx_id,
                discharge_date=discharge_date,
                notes=notes_text.strip(),
            )
            created_enc = await self._enc_repo.create_encumbrance(enc_record)

            # Create EncumbranceProperty junction records for multi-property tracking
            all_parcels = [payload.property_id] + list(entry.additional_property_ids)
            for pid in set(all_parcels):
                alloc = entry.allocated_amount
                ep_status = "RELEASED" if charge_status == "DISCHARGED" else "ENCUMBERED"
                ep = EncumbranceProperty(
                    encumbrance_record_id=created_enc.id,
                    property_id=pid,
                    parcel_charge_status=ep_status,
                    allocated_amount=Decimal(str(alloc)) if alloc is not None else None,
                    release_transaction_id=discharge_tx_id,
                    release_date=discharge_date,
                )
                await self._enc_repo.create_encumbrance_property(ep)

            created_records.append(created_enc)

        # ----------------------------------------------------------------------
        # Check Registered Deeds Missing from EC & Coverage Gaps
        # ----------------------------------------------------------------------
        for mtx in mortgage_txs:
            if mtx.id not in matched_tx_ids:
                doc_num = getattr(mtx.legal_instrument, "document_number", "N/A")
                if payload.search_period_start <= mtx.transaction_date <= payload.search_period_end:
                    discrepancies.append(
                        EncumbranceDiscrepancyFinding(
                            category="REGISTERED_MORTGAGE_MISSING_FROM_EC",
                            severity="CRITICAL",
                            title=f"Registered Mortgage Missing from EC ({doc_num})",
                            description=(
                                f"Mortgage Deed (Doc No: {doc_num}) executed on {mtx.transaction_date} falls within "
                                f"the EC search period ({payload.search_period_start} to {payload.search_period_end}), "
                                f"but is entirely absent from the Encumbrance Certificate."
                            ),
                            evidence_context={
                                "document_number": doc_num,
                                "transaction_date": str(mtx.transaction_date),
                                "search_period": f"{payload.search_period_start} to {payload.search_period_end}",
                            },
                            recommendation="Check whether deed was registered under a differing survey subdivision or SRO index.",
                        )
                    )
                else:
                    discrepancies.append(
                        EncumbranceDiscrepancyFinding(
                            category="MORTGAGE_OUTSIDE_EC_SEARCH_PERIOD",
                            severity="MEDIUM",
                            title=f"Mortgage Falls Outside EC Search Window ({doc_num})",
                            description=(
                                f"Mortgage Deed (Doc No: {doc_num}) dated {mtx.transaction_date} is outside the "
                                f"EC search window ({payload.search_period_start} to {payload.search_period_end}). "
                                f"EC does not certify this period."
                            ),
                            evidence_context={
                                "document_number": doc_num,
                                "transaction_date": str(mtx.transaction_date),
                                "search_period": f"{payload.search_period_start} to {payload.search_period_end}",
                            },
                            recommendation=f"Apply for an additional SRO Encumbrance Certificate covering year {mtx.transaction_date.year}.",
                        )
                    )

        # Refresh created records to load relationships
        response_charges: List[EncumbranceRecordResponse] = []
        for cr in created_records:
            refreshed = await self._enc_repo.get_encumbrance_by_id(cr.id)
            if refreshed:
                response_charges.append(self._to_record_response(refreshed))

        return ECLinkResponse(
            property_id=payload.property_id,
            ec_source_document_id=payload.ec_source_document_id,
            ec_type=payload.ec_type,
            records_created=len(created_records),
            auto_correlated_discharges=auto_correlated_count,
            unmatched_entries_count=unmatched_entries_count,
            discrepancies_detected=len(discrepancies),
            charges=response_charges,
            discrepancies=discrepancies,
            message="Encumbrance Certificate entries successfully linked and analyzed.",
        )

    async def correlate_discharge(
        self, charge_id: uuid.UUID, payload: CorrelateDischargeRequest
    ) -> CorrelateDischargeResponse:
        """
        Correlate an active mortgage charge with a discharge/release transaction.
        Tracks full vs partial redemption by amount and property parcel.
        """
        enc = await self._enc_repo.get_encumbrance_by_id(charge_id, for_update=True)
        if not enc:
            raise EntityNotFoundError(entity="EncumbranceRecord", entity_id=str(charge_id))

        # Fetch discharge transaction
        d_tx_stmt = select(RecordedTransaction).where(RecordedTransaction.id == payload.discharge_transaction_id)
        d_tx_res = await self.db.execute(d_tx_stmt)
        discharge_tx = d_tx_res.scalars().first()
        if not discharge_tx:
            raise EntityNotFoundError(
                entity="RecordedTransaction", entity_id=str(payload.discharge_transaction_id)
            )

        effective_discharge_date = payload.discharge_date or discharge_tx.transaction_date

        # Object-level relationship check: discharge_tx must pertain to a parcel covered by this charge
        ep_links = await self._enc_repo.get_encumbrance_properties_by_enc_id(charge_id)
        charge_property_ids: Set[uuid.UUID] = set()
        if enc.property_id:
            charge_property_ids.add(enc.property_id)
        for ep in ep_links:
            charge_property_ids.add(ep.property_id)

        tx_property_ids: Set[uuid.UUID] = {discharge_tx.property_id}
        if discharge_tx.legal_instrument_id:
            from app.models.module2.instrument import InstrumentProperty

            ip_stmt = select(InstrumentProperty.property_id).where(
                InstrumentProperty.legal_instrument_id == discharge_tx.legal_instrument_id
            )
            ip_res = await self.db.execute(ip_stmt)
            tx_property_ids.update(ip_res.scalars().all())

        if charge_property_ids and not (charge_property_ids & tx_property_ids):
            raise LandGovError(
                code="DISCHARGE_PROPERTY_MISMATCH",
                message=(
                    f"Discharge transaction {discharge_tx.id} belongs to unrelated property parcel(s) "
                    f"and cannot discharge encumbrance {charge_id}."
                ),
                status_code=400,
            )

        # Idempotency check: prevent duplicate execution / double deduction
        if payload.release_property_id and not payload.is_full_discharge:
            target_ep = next((ep for ep in ep_links if ep.property_id == payload.release_property_id), None)
            if not target_ep:
                raise LandGovError(
                    code="PROPERTY_NOT_IN_CHARGE",
                    message=f"Property {payload.release_property_id} is not encumbered under charge {charge_id}.",
                    status_code=400,
                )
            if target_ep.parcel_charge_status == "RELEASED" and target_ep.release_transaction_id == discharge_tx.id:
                return CorrelateDischargeResponse(
                    charge=self._to_record_response(enc),
                    message="Parcel discharge was previously correlated; idempotent response returned.",
                )
        elif payload.is_full_discharge and enc.charge_status == "DISCHARGED" and enc.discharge_transaction_id == discharge_tx.id:
            return CorrelateDischargeResponse(
                charge=self._to_record_response(enc),
                message="Mortgage discharge was previously correlated; idempotent response returned.",
            )

        # Chronology verification
        if enc.originating_transaction and effective_discharge_date < enc.originating_transaction.transaction_date:
            raise LandGovError(
                code="CHRONOLOGICAL_DISCHARGE_CONFLICT",
                message=(
                    f"Discharge date {effective_discharge_date} cannot precede originating mortgage date "
                    f"{enc.originating_transaction.transaction_date}."
                ),
                status_code=400,
            )

        # Handle partial release on multi-property mortgage
        if payload.release_property_id and not payload.is_full_discharge:
            target_ep = next((ep for ep in ep_links if ep.property_id == payload.release_property_id), None)
            assert target_ep is not None
            target_ep.parcel_charge_status = "RELEASED"
            target_ep.release_transaction_id = discharge_tx.id
            target_ep.release_date = effective_discharge_date
            await self._enc_repo.update_encumbrance_property(target_ep)

            # Check if any parcels remain encumbered
            remaining_encumbered = [ep for ep in ep_links if ep.id != target_ep.id and ep.parcel_charge_status == "ENCUMBERED"]
            if remaining_encumbered:
                enc.charge_status = "PARTIALLY_DISCHARGED"
            else:
                enc.charge_status = "DISCHARGED"
        elif payload.is_full_discharge:
            # Full release across all covered parcels
            for ep in ep_links:
                ep.parcel_charge_status = "RELEASED"
                ep.release_transaction_id = discharge_tx.id
                ep.release_date = effective_discharge_date
                await self._enc_repo.update_encumbrance_property(ep)
            enc.charge_status = "DISCHARGED"

        # Financial reconciliation
        # If payload.released_amount was omitted but target_ep had an allocated_amount, use target_ep.allocated_amount
        effective_rel_amt = payload.released_amount
        if effective_rel_amt is None and payload.release_property_id and not payload.is_full_discharge:
            target_ep = next((ep for ep in ep_links if ep.property_id == payload.release_property_id), None)
            if target_ep and target_ep.allocated_amount is not None:
                effective_rel_amt = float(target_ep.allocated_amount)

        if effective_rel_amt is not None:
            rel_dec = Decimal(str(effective_rel_amt))
            if enc.encumbered_amount is not None and rel_dec > enc.encumbered_amount:
                raise LandGovError(
                    code="RELEASED_EXCEEDS_TOTAL",
                    message=f"Released amount Rs {rel_dec:,.2f} exceeds total debt Rs {enc.encumbered_amount:,.2f}.",
                    status_code=400,
                )
            enc.released_amount = (enc.released_amount or Decimal("0.00")) + rel_dec
            if enc.encumbered_amount is not None:
                if enc.released_amount > enc.encumbered_amount:
                    raise LandGovError(
                        code="RELEASED_EXCEEDS_TOTAL",
                        message="Cumulative released amount exceeds total debt.",
                        status_code=400,
                    )
                enc.remaining_amount = enc.encumbered_amount - enc.released_amount
                if enc.remaining_amount == 0 and not payload.release_property_id:
                    enc.charge_status = "DISCHARGED"
                elif enc.remaining_amount > 0 and enc.charge_status != "DISCHARGED":
                    enc.charge_status = "PARTIALLY_DISCHARGED"
        elif payload.is_full_discharge and not payload.release_property_id:
            enc.released_amount = enc.encumbered_amount
            enc.remaining_amount = Decimal("0.00") if enc.encumbered_amount is not None else None
            enc.charge_status = "DISCHARGED"

        enc.discharge_transaction_id = discharge_tx.id
        enc.discharge_date = effective_discharge_date
        if payload.notes:
            enc.notes = f"{enc.notes or ''} | {payload.notes.strip()}".strip(" |")

        await self._enc_repo.update_encumbrance(enc)
        refreshed = await self._enc_repo.get_encumbrance_by_id(charge_id)
        assert refreshed is not None

        return CorrelateDischargeResponse(
            charge=self._to_record_response(refreshed),
            message=f"Charge successfully correlated to status {refreshed.charge_status}.",
        )

    async def get_property_encumbrance_analysis(
        self, property_id: uuid.UUID
    ) -> PropertyEncumbranceAnalysisResponse:
        """
        Evaluate complete encumbrance liabilities, multi-property allocations,
        and reconciliation findings for a property parcel.
        """
        prop = await self._property_repo.get_by_id(property_id)
        if not prop:
            raise EntityNotFoundError(entity="Property", entity_id=str(property_id))

        charges = await self._enc_repo.get_encumbrances_by_property(property_id)
        transactions = await self._enc_repo.get_transactions_by_property(property_id)

        active_count = 0
        discharged_count = 0
        unmatched_count = 0
        disputed_count = 0

        total_encumbered = Decimal("0.00")
        total_released = Decimal("0.00")

        min_start: Optional[date] = None
        max_end: Optional[date] = None

        for c in charges:
            st = c.charge_status
            rel = c.released_amount or Decimal("0.00")

            if st == "ACTIVE":
                active_count += 1
            elif st == "DISCHARGED":
                discharged_count += 1
                # For discharged charges, unreleased remaining balance is 0.00
                if c.released_amount is None and c.encumbered_amount is not None:
                    rel = c.encumbered_amount
            elif st == "UNMATCHED":
                unmatched_count += 1
            elif st == "DISPUTED":
                disputed_count += 1
            elif st == "PARTIALLY_DISCHARGED":
                active_count += 1
            elif st == "AMBIGUOUS":
                unmatched_count += 1

            if c.encumbered_amount is not None:
                total_encumbered += c.encumbered_amount
            total_released += rel

            if min_start is None or c.search_period_start < min_start:
                min_start = c.search_period_start
            if max_end is None or c.search_period_end > max_end:
                max_end = c.search_period_end

        estimated_remaining = total_encumbered - total_released
        if estimated_remaining < 0:
            estimated_remaining = Decimal("0.00")

        # Discrepancy findings evaluation
        discrepancies: List[EncumbranceDiscrepancyFinding] = []
        mortgage_txs = [t for t in transactions if t.transaction_type == "MORTGAGE_CREATION"]
        matched_tx_ids = {c.originating_transaction_id for c in charges if c.originating_transaction_id}

        for mtx in mortgage_txs:
            doc_num = getattr(mtx.legal_instrument, "document_number", "N/A")
            if mtx.id not in matched_tx_ids:
                if min_start and max_end and min_start <= mtx.transaction_date <= max_end:
                    discrepancies.append(
                        EncumbranceDiscrepancyFinding(
                            category="REGISTERED_MORTGAGE_MISSING_FROM_EC",
                            severity="CRITICAL",
                            title=f"Registered Mortgage Missing from EC ({doc_num})",
                            description=(
                                f"Mortgage Deed (Doc No: {doc_num}) dated {mtx.transaction_date} falls squarely "
                                f"within the examined EC window ({min_start} to {max_end}), but does not appear on the EC."
                            ),
                            evidence_context={
                                "document_number": doc_num,
                                "transaction_date": str(mtx.transaction_date),
                                "search_period": f"{min_start} to {max_end}",
                            },
                            recommendation="Check whether deed was registered under a differing survey subdivision or SRO index.",
                        )
                    )

        # Missing releases for active mortgages
        for c in charges:
            if c.charge_status in ("ACTIVE", "PARTIALLY_DISCHARGED"):
                discrepancies.append(
                    EncumbranceDiscrepancyFinding(
                        category="MISSING_DISCHARGE_RELEASE",
                        severity="HIGH",
                        title=f"Outstanding Active Charge ({c.claimant_name})",
                        description=(
                            f"Active charge for Rs {c.encumbered_amount or 0:,.2f} in favor of {c.claimant_name} "
                            f"(Search period: {c.search_period_start} to {c.search_period_end}) has no registered discharge."
                        ),
                        evidence_context={
                            "charge_id": str(c.id),
                            "claimant_name": c.claimant_name,
                            "remaining_principal": float(c.remaining_amount or c.encumbered_amount or 0.0),
                        },
                        recommendation="Procure bank closure certificate and registered deed of release.",
                    )
                )

        charge_responses = [self._to_record_response(c) for c in charges]

        return PropertyEncumbranceAnalysisResponse(
            property_id=property_id,
            search_period_start=min_start,
            search_period_end=max_end,
            active_charges_count=active_count,
            discharged_charges_count=discharged_count,
            unmatched_charges_count=unmatched_count,
            disputed_charges_count=disputed_count,
            charges=charge_responses,
            discrepancies=discrepancies,
            financial_liability_summary=FinancialLiabilitySummary(
                total_encumbered_principal=float(total_encumbered),
                total_released_principal=float(total_released),
                estimated_remaining_principal=float(estimated_remaining),
                balance_status="BALANCE_UNVERIFIED",
                balance_determination_notes=(
                    "Statutory notice: Registered instruments record original mortgage principal only. "
                    "Accrued interest, penal interest, compounding, and intermediate bank repayments are not "
                    "recorded in deed registers. Balance cannot be certified without bank ledger confirmation."
                ),
                statutory_disclaimer=(
                    "This encumbrance summary is derived strictly from examined SRO deed and EC records. "
                    "It does not constitute financial or legal certification of loan closure or clear title."
                ),
            ),
        )

    async def adjudicate_encumbrance(
        self,
        charge_id: uuid.UUID,
        payload: EncumbranceAdjudicateRequest,
        reviewer_user_id: uuid.UUID,
    ) -> EncumbranceRecordResponse:
        """Adjudicate an encumbrance record with reviewer decision and notes."""
        enc = await self._enc_repo.get_encumbrance_by_id(charge_id, for_update=True)
        if not enc:
            raise EntityNotFoundError(entity="EncumbranceRecord", entity_id=str(charge_id))

        # Validate legal status transitions
        if enc.charge_status == "DISCHARGED" and payload.decision == "ACTIVE":
            notes_upper = payload.reviewer_notes.upper()
            if not any(keyword in notes_upper for keyword in ("DISPUTE", "FRAUD", "COURT", "SET ASIDE", "FORGERY")):
                raise LandGovError(
                    code="INVALID_STATUS_TRANSITION",
                    message="Cannot transition a DISCHARGED charge to ACTIVE without citing court order, fraud, or dispute grounds.",
                    status_code=400,
                )

        enc.charge_status = payload.decision
        if payload.remaining_amount_override is not None:
            enc.remaining_amount = Decimal(str(payload.remaining_amount_override))

        notes_addition = f"[Adjudicated to {payload.decision} by user {reviewer_user_id}]: {payload.reviewer_notes.strip()}"
        enc.notes = f"{enc.notes or ''} | {notes_addition}".strip(" |")

        await self._enc_repo.update_encumbrance(enc)
        refreshed = await self._enc_repo.get_encumbrance_by_id(charge_id)
        assert refreshed is not None

        return self._to_record_response(refreshed)

    @staticmethod
    def _to_record_response(record: EncumbranceRecord) -> EncumbranceRecordResponse:
        """Convert EncumbranceRecord ORM entity to Pydantic response."""
        props = [
            EncumbrancePropertyResponse(
                id=ep.id,
                property_id=ep.property_id,
                parcel_charge_status=ep.parcel_charge_status,
                allocated_amount=float(ep.allocated_amount) if ep.allocated_amount is not None else None,
                release_transaction_id=ep.release_transaction_id,
                release_date=ep.release_date,
            )
            for ep in record.encumbrance_properties
        ]

        return EncumbranceRecordResponse(
            id=record.id,
            property_id=record.property_id,
            ec_source_document_id=record.ec_source_document_id,
            ec_type=record.ec_type,
            search_period_start=record.search_period_start,
            search_period_end=record.search_period_end,
            originating_transaction_id=record.originating_transaction_id,
            charge_nature=record.charge_nature,
            charge_status=record.charge_status,
            claimant_name=record.claimant_name,
            encumbered_amount=float(record.encumbered_amount) if record.encumbered_amount is not None else None,
            released_amount=float(record.released_amount) if record.released_amount is not None else None,
            remaining_amount=float(record.remaining_amount) if record.remaining_amount is not None else None,
            discharge_transaction_id=record.discharge_transaction_id,
            discharge_date=record.discharge_date,
            notes=record.notes,
            created_at=record.created_at,
            encumbrance_properties=props,
        )
