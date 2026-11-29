"""
LandGov AI — Module 2 Instrument Classification Service.

Classifies legal instruments and determines the nature of the recorded legal
act. Critically distinguishes between ownership transfers (sale, gift, partition)
and non-transfer instruments (mortgage, lease, will, encumbrance certificate).

Instrument type determines:
  - Expected transaction type (CONVEYANCE_SALE, MORTGAGE_CREATION, etc.)
  - Whether the act constitutes an ownership transfer
  - Expected executing / receiving party roles

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.3)
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Valid Instrument Types
# ---------------------------------------------------------------------------

VALID_INSTRUMENT_TYPES: frozenset = frozenset(
    {
        "SALE_DEED",
        "GIFT_DEED",
        "PARTITION_DEED",
        "SETTLEMENT_DEED",
        "RELEASE_DEED",
        "MORTGAGE_DEED",
        "RECONVEYANCE_DEED",
        "LEASE_DEED",
        "WILL",
        "COURT_DECREE",
        "PATTA_PASSBOOK",
        "ENCUMBRANCE_CERTIFICATE",
        "POWER_OF_ATTORNEY",
        "AGREEMENT_TO_SELL",
    }
)

# ---------------------------------------------------------------------------
# Instrument → Transaction Type Mapping
# ---------------------------------------------------------------------------

# Maps instrument_type → (transaction_type, is_ownership_transfer)
# MORTGAGE, LEASE and WILL never immediately transfer ownership.
_INSTRUMENT_TX_MAP: Dict[str, Tuple[Optional[str], bool]] = {
    "SALE_DEED": ("CONVEYANCE_SALE", True),
    "GIFT_DEED": ("GIFT_TRANSFER", True),
    "PARTITION_DEED": ("PARTITION_ALLOCATION", True),
    "SETTLEMENT_DEED": ("FAMILY_SETTLEMENT", True),
    "RELEASE_DEED": ("FAMILY_SETTLEMENT", True),   # context-dependent; treated as reallocation
    "MORTGAGE_DEED": ("MORTGAGE_CREATION", False),  # charge only — NOT an ownership transfer
    "RECONVEYANCE_DEED": ("MORTGAGE_DISCHARGE_RELEASE", False),
    "LEASE_DEED": ("LEASE_GRANT", False),            # possession only — NOT an ownership transfer
    "WILL": ("TESTAMENTARY_DEVISE", False),          # conditional on death + probate
    "COURT_DECREE": ("COURT_ATTACHMENT", False),     # context-dependent; default to attachment
    "PATTA_PASSBOOK": ("REVENUE_MUTATION", False),
    "ENCUMBRANCE_CERTIFICATE": (None, False),        # evidential only — no transaction created
    "POWER_OF_ATTORNEY": (None, False),              # authority document — no transaction
    "AGREEMENT_TO_SELL": (None, False),              # executory contract — no transaction
}

# ---------------------------------------------------------------------------
# Expected Party Roles per Instrument Type
# (executant_roles, claimant_roles)
# ---------------------------------------------------------------------------

_PARTY_ROLES_MAP: Dict[str, Tuple[List[str], List[str]]] = {
    "SALE_DEED": (["VENDOR"], ["VENDEE"]),
    "GIFT_DEED": (["DONOR"], ["DONEE"]),
    "PARTITION_DEED": (["CLAIMANT"], ["CLAIMANT"]),   # all parties are both
    "SETTLEMENT_DEED": (["SETTLOR"], ["SETTLEE"]),
    "RELEASE_DEED": (["RELEASOR"], ["RELEASEE"]),
    "MORTGAGE_DEED": (["MORTGAGOR"], ["MORTGAGEE"]),
    "RECONVEYANCE_DEED": (["MORTGAGEE"], ["MORTGAGOR"]),
    "LEASE_DEED": (["LESSOR"], ["LESSEE"]),
    "WILL": (["TESTATOR"], ["BENEFICIARY"]),
    "COURT_DECREE": (["JUDGMENT_DEBTOR"], ["DECREE_HOLDER"]),
    "PATTA_PASSBOOK": (["PATTADAR"], []),
    "ENCUMBRANCE_CERTIFICATE": ([], []),
    "POWER_OF_ATTORNEY": (["PRINCIPAL"], ["GPA_HOLDER"]),
    "AGREEMENT_TO_SELL": (["VENDOR"], ["VENDEE"]),
}

# ---------------------------------------------------------------------------
# Data Class
# ---------------------------------------------------------------------------


@dataclass
class InstrumentClassification:
    """Result of classifying a legal instrument."""

    instrument_type: str
    transaction_type: Optional[str]        # None for evidential-only instruments
    is_ownership_transfer: bool            # False for mortgage, lease, will, etc.
    expected_executant_roles: List[str] = field(default_factory=list)
    expected_claimant_roles: List[str] = field(default_factory=list)
    notes: str = ""


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class InstrumentClassificationService:
    """
    Classifies legal instruments and determines the nature of the resulting
    legal act without making ownership assumptions.

    Key invariants:
    - MORTGAGE_DEED is NEVER an ownership transfer.
    - LEASE_DEED is NEVER an ownership transfer.
    - WILL only transfers on testator death + probate; treated as non-transfer here.
    - ENCUMBRANCE_CERTIFICATE, POWER_OF_ATTORNEY, AGREEMENT_TO_SELL produce no transaction.
    """

    def classify(self, instrument_type: str) -> InstrumentClassification:
        """
        Classify the given instrument type.

        Args:
            instrument_type: Uppercase instrument type string (e.g. "SALE_DEED").

        Returns:
            InstrumentClassification dataclass.

        Raises:
            ValueError: If instrument_type is unrecognised.
        """
        normalised = instrument_type.strip().upper()
        if normalised not in _INSTRUMENT_TX_MAP:
            raise ValueError(
                f"Unknown instrument type: '{instrument_type}'. "
                f"Valid types: {sorted(VALID_INSTRUMENT_TYPES)}"
            )
        transaction_type, is_transfer = _INSTRUMENT_TX_MAP[normalised]
        executant_roles, claimant_roles = _PARTY_ROLES_MAP.get(normalised, ([], []))
        notes = self._build_notes(normalised, is_transfer)
        return InstrumentClassification(
            instrument_type=normalised,
            transaction_type=transaction_type,
            is_ownership_transfer=is_transfer,
            expected_executant_roles=list(executant_roles),
            expected_claimant_roles=list(claimant_roles),
            notes=notes,
        )

    def determine_transaction_type(self, instrument_type: str) -> Optional[str]:
        """Return the transaction type string for this instrument, or None."""
        normalised = instrument_type.strip().upper()
        mapping = _INSTRUMENT_TX_MAP.get(normalised)
        if mapping is None:
            raise ValueError(f"Unknown instrument type: '{instrument_type}'")
        return mapping[0]

    def is_ownership_transfer(self, instrument_type: str) -> bool:
        """
        Return True only for instruments that constitute immediate ownership
        transfers (sale, gift, partition, settlement, release).

        Mortgages, leases, wills, decrees and other instruments return False.
        """
        normalised = instrument_type.strip().upper()
        mapping = _INSTRUMENT_TX_MAP.get(normalised)
        if mapping is None:
            raise ValueError(f"Unknown instrument type: '{instrument_type}'")
        return mapping[1]

    def get_expected_party_roles(
        self, instrument_type: str
    ) -> Tuple[List[str], List[str]]:
        """
        Return (executant_roles, claimant_roles) for the given instrument type.
        These are guidance, not mandatory constraints — parties may use other roles.
        """
        normalised = instrument_type.strip().upper()
        if normalised not in _PARTY_ROLES_MAP:
            raise ValueError(f"Unknown instrument type: '{instrument_type}'")
        executant_roles, claimant_roles = _PARTY_ROLES_MAP[normalised]
        return list(executant_roles), list(claimant_roles)

    @staticmethod
    def _build_notes(instrument_type: str, is_transfer: bool) -> str:
        notes_map = {
            "MORTGAGE_DEED": (
                "Mortgage creates a charge on property — it does NOT transfer ownership. "
                "Mortgagor retains title subject to redemption."
            ),
            "RECONVEYANCE_DEED": (
                "Reconveyance discharges an existing mortgage. "
                "No new ownership change occurs."
            ),
            "LEASE_DEED": (
                "Lease grants possession and enjoyment — it does NOT transfer ownership. "
                "Lessor retains title."
            ),
            "WILL": (
                "Will takes effect only on testator's death and may require probate. "
                "No immediate ownership transfer at execution."
            ),
            "COURT_DECREE": (
                "Court decree type may vary — attachment, sale in execution, or injunction. "
                "Classification defaults to COURT_ATTACHMENT pending human review."
            ),
            "ENCUMBRANCE_CERTIFICATE": (
                "Encumbrance certificate is an evidential document only. "
                "No transaction is synthesised."
            ),
            "POWER_OF_ATTORNEY": (
                "Power of attorney grants agency authority — it does NOT transfer title. "
                "No transaction is synthesised."
            ),
            "AGREEMENT_TO_SELL": (
                "Agreement to sell is an executory contract — ownership transfers only on "
                "completion and registration of the conveyance deed."
            ),
        }
        if instrument_type in notes_map:
            return notes_map[instrument_type]
        if is_transfer:
            return "This instrument constitutes an ownership transfer or reallocation."
        return ""
