"""
LandGov AI — Image Quality Assessment (IQA) Module.

Evaluates optical and geometric quality of digitized land record pages:
- Blur detection via Laplacian variance (FR-006)
- Skew angle detection via contour geometry analysis
- Illumination / Brightness analysis
- Contrast / Dynamic range analysis
- Empirical quality classification (HIGH_QUALITY, ACCEPTABLE, LOW_RESOLUTION, BLURRED, SEVERE_SKEW, UNREADABLE)

References:
    - Phase 0: docs/phase-0/requirements_specification.md (FR-006: Image Quality Assessment)
    - Phase 0: docs/phase-0/system_architecture.md (Section 3: Preprocessing Pipeline)
"""

from dataclasses import asdict, dataclass
from typing import Dict, Tuple

import cv2
import numpy as np


@dataclass
class IQAMetrics:
    """Quantitative image quality metrics and composite classification flag."""

    blur_score: float
    skew_angle: float
    brightness: float
    contrast: float
    dpi: int
    quality_flag: str

    def to_dict(self) -> Dict[str, float]:
        """Convert metrics to dictionary representation."""
        return asdict(self)


class ImageQualityAssessor:
    """Performs non-destructive optical quality analysis on page rasters."""

    def __init__(
        self,
        blur_threshold: float = 100.0,
        unreadable_blur_threshold: float = 40.0,
        skew_threshold_degrees: float = 5.0,
        low_dpi_threshold: int = 150,
        high_quality_blur: float = 180.0,
        high_quality_contrast: float = 35.0,
    ) -> None:
        """Initialize IQA thresholds.

        Args:
            blur_threshold: Laplacian variance below which page is marked BLURRED.
            unreadable_blur_threshold: Score below which image is marked UNREADABLE.
            skew_threshold_degrees: Absolute angle in degrees considered SEVERE_SKEW.
            low_dpi_threshold: Minimum resolution below which page is marked LOW_RESOLUTION.
            high_quality_blur: Minimum blur score for HIGH_QUALITY classification.
            high_quality_contrast: Minimum contrast for HIGH_QUALITY classification.
        """
        self.blur_threshold = blur_threshold
        self.unreadable_blur_threshold = unreadable_blur_threshold
        self.skew_threshold_degrees = skew_threshold_degrees
        self.low_dpi_threshold = low_dpi_threshold
        self.high_quality_blur = high_quality_blur
        self.high_quality_contrast = high_quality_contrast

    def assess_image(self, image_np: np.ndarray, dpi: int = 300) -> IQAMetrics:
        """Execute complete IQA pipeline on a NumPy BGR or grayscale pixel matrix.

        Args:
            image_np: NumPy image array (H x W x C or H x W).
            dpi: Resolution of the image.

        Returns:
            IQAMetrics containing blur, skew, illumination, contrast, and quality flag.
        """
        # Convert to single-channel grayscale if needed
        if len(image_np.shape) == 3 and image_np.shape[2] >= 3:
            gray = cv2.cvtColor(image_np, cv2.COLOR_BGR2GRAY)
        elif len(image_np.shape) == 3 and image_np.shape[2] == 1:
            gray = image_np[:, :, 0]
        else:
            gray = image_np

        blur_score = self.compute_blur_score(gray)
        skew_angle = self.compute_skew_angle(gray)
        brightness, contrast = self.compute_brightness_and_contrast(gray)
        quality_flag = self.classify_quality(
            blur_score=blur_score,
            skew_angle=skew_angle,
            contrast=contrast,
            dpi=dpi,
        )

        return IQAMetrics(
            blur_score=round(blur_score, 2),
            skew_angle=round(skew_angle, 2),
            brightness=round(brightness, 2),
            contrast=round(contrast, 2),
            dpi=dpi,
            quality_flag=quality_flag,
        )

    def compute_blur_score(self, gray: np.ndarray) -> float:
        """Calculate focus/sharpness metric via Laplacian variance.

        High variance indicates sharp edges and crisp text strokes;
        low variance indicates optical or motion blur.

        Args:
            gray: Grayscale image array.

        Returns:
            Laplacian variance (float).
        """
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        variance = float(laplacian.var())
        return variance

    def compute_skew_angle(self, gray: np.ndarray) -> float:
        """Detect document skew angle in degrees using minimum bounding box of ink pixels.

        Args:
            gray: Grayscale image array.

        Returns:
            Detected tilt angle in degrees, mapped to [-45.0, 45.0].
        """
        # Invert so text ink is foreground (white) and background is black
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # Extract coordinates of all non-zero foreground points (x, y)
        pts = cv2.findNonZero(thresh)

        # Need sufficient text points for meaningful orientation
        if pts is None or len(pts) < 100:
            return 0.0

        rect = cv2.minAreaRect(pts)
        angle = rect[-1]

        # OpenCV 4.5+ minAreaRect returns angle in range [0, 90)
        # Map to [-45.0, 45.0] where 0.0 is horizontal text
        if angle < 45.0:
            skew_angle = -angle
        else:
            skew_angle = 90.0 - angle

        # Clamp near-zero noise
        if abs(skew_angle) < 0.1:
            return 0.0

        return float(skew_angle)

    def compute_brightness_and_contrast(self, gray: np.ndarray) -> Tuple[float, float]:
        """Compute average illumination (brightness) and dynamic range (contrast).

        Args:
            gray: Grayscale image array.

        Returns:
            Tuple of (mean_intensity, standard_deviation).
        """
        mean_val = float(np.mean(gray))
        std_val = float(np.std(gray))
        return mean_val, std_val

    def classify_quality(
        self,
        blur_score: float,
        skew_angle: float,
        contrast: float,
        dpi: int,
    ) -> str:
        """Classify page scan into empirical quality buckets based on measured metrics.

        Priority order:
        1. UNREADABLE: extreme blur or zero contrast
        2. BLURRED: below legible blur threshold
        3. LOW_RESOLUTION: resolution inadequate for reliable Indic OCR
        4. SEVERE_SKEW: excessive rotation preventing bounding box alignment
        5. HIGH_QUALITY: sharp focus, excellent contrast, 300+ DPI, minimal skew
        6. ACCEPTABLE: standard readable scan
        """
        if blur_score < self.unreadable_blur_threshold or contrast < 15.0:
            return "UNREADABLE"

        if blur_score < self.blur_threshold:
            return "BLURRED"

        if dpi < self.low_dpi_threshold:
            return "LOW_RESOLUTION"

        if abs(skew_angle) > self.skew_threshold_degrees:
            return "SEVERE_SKEW"

        if (
            blur_score >= self.high_quality_blur
            and contrast >= self.high_quality_contrast
            and dpi >= 300
            and abs(skew_angle) <= 2.0
        ):
            return "HIGH_QUALITY"

        return "ACCEPTABLE"
