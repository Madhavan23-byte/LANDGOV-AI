"""
LandGov AI — Module 2 ORM Models Package.

Exports all Module 2 entities for SQLAlchemy and Alembic auto-discovery:
1. Property
2. PropertyIdentifier
3. CanonicalParty
4. LegalInstrument
5. InstrumentProperty
6. InstrumentParty
7. PropertySchedule
8. RecordedTransaction
9. LineageRelationship
10. EncumbranceRecord
11. ReconciliationRecord
12. TitleExaminationReport

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md
    - Phase 1.1 Validation Audit
"""

from app.models.module2.encumbrance import EncumbranceProperty, EncumbranceRecord
from app.models.module2.instrument import (
    InstrumentParty,
    InstrumentProperty,
    LegalInstrument,
    PropertySchedule,
)
from app.models.module2.lineage import LineageRelationship
from app.models.module2.party import CanonicalParty, CanonicalPartyMerge
from app.models.module2.property import Property, PropertyIdentifier, PropertyLineageTransition
from app.models.module2.reconciliation import ReconciliationRecord
from app.models.module2.title_report import TitleExaminationReport
from app.models.module2.transaction import RecordedTransaction

__all__ = [
    "Property",
    "PropertyIdentifier",
    "PropertyLineageTransition",
    "CanonicalParty",
    "CanonicalPartyMerge",
    "LegalInstrument",
    "InstrumentProperty",
    "InstrumentParty",
    "PropertySchedule",
    "RecordedTransaction",
    "LineageRelationship",
    "EncumbranceRecord",
    "EncumbranceProperty",
    "ReconciliationRecord",
    "TitleExaminationReport",
]
