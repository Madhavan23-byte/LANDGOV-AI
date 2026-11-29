"""
LandGov AI — Page Processing & Computer Vision Subsystem.

Provides:
- PyMuPDF PDF parsing and lossless page decomposition
- OpenCV Image Quality Assessment (IQA): blur, skew, brightness, contrast
- Configurable quality classification flags
"""

from app.processing.decomposer import DecomposedPageData, DocumentDecomposer
from app.processing.enhancer import (
    EnhancedPageResult,
    EnhancementConfig,
    EnhancementProfile,
    ImageEnhancer,
    ImageMetrics,
)
from app.processing.iqa import ImageQualityAssessor, IQAMetrics

__all__ = [
    "DecomposedPageData",
    "DocumentDecomposer",
    "EnhancedPageResult",
    "EnhancementConfig",
    "EnhancementProfile",
    "ImageEnhancer",
    "ImageMetrics",
    "ImageQualityAssessor",
    "IQAMetrics",
]
