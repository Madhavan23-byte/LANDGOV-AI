"""
LandGov AI — Information Extraction Pipeline.

Coordinates all registered modular extractors, deduplicates overlapping entities,
and ranks extractions by confidence and specificity.
"""

import logging
from typing import List, Optional

from app.extraction.base import (
    BaseFieldExtractor,
    ExtractedEntity,
    ExtractionContext,
)
from app.extraction.extractors import (
    AdministrativeJurisdictionExtractor,
    BoundaryDetailsExtractor,
    DocumentDateExtractor,
    LandExtentExtractor,
    PartyDetailsExtractor,
    SurveyIdentifierExtractor,
)

logger = logging.getLogger(__name__)


class InformationExtractionPipeline:
    """Orchestrates modular land record property extraction."""

    def __init__(self, extractors: Optional[List[BaseFieldExtractor]] = None) -> None:
        """Initialize extraction pipeline with default or custom extractor sequence."""
        if extractors is not None:
            self.extractors = extractors
        else:
            self.extractors = [
                SurveyIdentifierExtractor(),
                AdministrativeJurisdictionExtractor(),
                PartyDetailsExtractor(),
                LandExtentExtractor(),
                DocumentDateExtractor(),
                BoundaryDetailsExtractor(),
            ]

    @property
    def version(self) -> str:
        """Semantic version of the rule-based extractor suite."""
        return "1.0.0"

    def extract(
        self,
        context: ExtractionContext,
        min_confidence: float = 0.0,
    ) -> List[ExtractedEntity]:
        """Run all registered extractors, deduplicate, and filter by minimum confidence.

        Args:
            context: Page OCR context including text and spatial tokens.
            min_confidence: Threshold below which extracted entities are excluded.

        Returns:
            Deduplicated, confidence-ranked list of extracted entities.
        """
        raw_entities: List[ExtractedEntity] = []

        for extractor in self.extractors:
            try:
                extracted = extractor.extract(context)
                raw_entities.extend(extracted)
            except Exception as exc:
                logger.warning(
                    "Extractor %s failed on document %s page %s: %s",
                    extractor.name,
                    context.document_id,
                    context.page_number,
                    exc,
                )

        # Deduplicate by field_key: retain the candidate with highest confidence score
        best_by_key: dict[str, ExtractedEntity] = {}
        for entity in raw_entities:
            if entity.confidence_score < min_confidence:
                continue
            key = entity.field_key
            if (
                key not in best_by_key
                or entity.confidence_score > best_by_key[key].confidence_score
            ):
                best_by_key[key] = entity

        # Return deterministically sorted by category and field_key
        return sorted(best_by_key.values(), key=lambda e: (e.category, e.field_key))
