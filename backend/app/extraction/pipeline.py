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

        # Deduplicate by field_key: retain candidate with highest confidence, preserve alternatives
        candidates_by_key: dict[str, List[ExtractedEntity]] = {}
        for entity in raw_entities:
            if entity.confidence_score < min_confidence:
                continue
            candidates_by_key.setdefault(entity.field_key, []).append(entity)

        best_by_key: dict[str, ExtractedEntity] = {}
        for key, candidates in candidates_by_key.items():
            candidates.sort(key=lambda c: c.confidence_score, reverse=True)
            best = candidates[0]
            # Preserve conflicting candidates with different extracted values
            alternatives: List[dict] = []
            seen_values = {best.raw_value.strip().lower()}
            for alt in candidates[1:]:
                alt_norm = alt.raw_value.strip().lower()
                if alt_norm not in seen_values:
                    seen_values.add(alt_norm)
                    alternatives.append(
                        {
                            "raw_value": alt.raw_value,
                            "normalized_value": alt.normalized_value,
                            "confidence_score": alt.confidence_score,
                            "bounding_box": alt.bounding_box,
                            "extraction_method": alt.extraction_method,
                            "evidence_text": alt.evidence_text,
                        }
                    )
            best.alternative_candidates = alternatives
            best_by_key[key] = best

        # Return deterministically sorted by category and field_key
        return sorted(best_by_key.values(), key=lambda e: (e.category, e.field_key))
