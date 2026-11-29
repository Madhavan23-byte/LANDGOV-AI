"""
LandGov AI — Image Enhancement & Preprocessing Engine.

Applies configurable, non-destructive optical enhancements to digitized land records:
- Deskewing with boundary expansion and white border padding
- Resolution-aware noise reduction (Bilateral, Fast Non-Local Means, Median)
- Background illumination flattening for aged and non-uniformly shaded parchment
- Local dynamic range expansion via Contrast Limited Adaptive Histogram Equalization (CLAHE)
- Resolution-aware adaptive and global Otsu thresholding
- Morphological stroke bridging and speckle suppression
- High-saturation stamp, seal, and annotation color preservation
- Quantitative before/after optical evaluation and recommendation engine

References:
    - Phase 0: docs/phase-0/requirements_specification.md (FR-007: Non-Destructive Preprocessing)
    - Phase 0: docs/phase-0/system_architecture.md (Section 3: Preprocessing Pipeline)
"""

from dataclasses import asdict, dataclass
from enum import Enum
import io
import logging
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from app.processing.iqa import ImageQualityAssessor

logger = logging.getLogger(__name__)


class EnhancementProfile(str, Enum):
    """Pre-configured enhancement profiles for standard land record degradation modes."""

    STANDARD = "STANDARD"
    FADED = "FADED"
    NOISY = "NOISY"
    SKEWED = "SKEWED"
    LOW_CONTRAST = "LOW_CONTRAST"
    STAMP_PRESERVING = "STAMP_PRESERVING"
    BINARIZED = "BINARIZED"
    CUSTOM = "CUSTOM"


@dataclass
class ImageMetrics:
    """Quantitative optical metrics for document scan evaluation."""

    blur_score: float
    contrast: float
    brightness: float
    skew_angle: float
    noise_metric: float
    width: int
    height: int
    dpi: int

    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary."""
        return asdict(self)


@dataclass
class EnhancementConfig:
    """Parameters governing the image enhancement pipeline."""

    profile: str = "STANDARD"
    deskew_enabled: bool = True
    denoise_enabled: bool = True
    denoise_method: str = "bilateral"  # "bilateral", "fast_nl", "median"
    illumination_correction: bool = True
    contrast_enhancement: bool = True
    clahe_clip_limit: float = 2.0
    clahe_tile_grid_size: int = 8
    sharpen_enabled: bool = False
    morphology_enabled: bool = False
    morphology_op: str = "close"  # "close", "open"
    binarize_enabled: bool = False
    binarize_method: str = "OTSU"  # "OTSU", "ADAPTIVE", "SAUVOLA"
    preserve_color: bool = False
    dpi: int = 300

    @classmethod
    def from_profile(
        cls,
        profile: str,
        dpi: int = 300,
        **overrides: Any,
    ) -> "EnhancementConfig":
        """Factory constructor instantiating tuned parameter sets per profile."""
        norm_profile = profile.upper()

        if norm_profile == EnhancementProfile.FADED.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                illumination_correction=True,
                contrast_enhancement=True,
                clahe_clip_limit=3.5,
                clahe_tile_grid_size=8,
                sharpen_enabled=True,
                dpi=dpi,
            )
        elif norm_profile == EnhancementProfile.NOISY.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                denoise_method="median",
                illumination_correction=False,
                contrast_enhancement=True,
                clahe_clip_limit=1.8,
                morphology_enabled=True,
                morphology_op="open",
                dpi=dpi,
            )
        elif norm_profile == EnhancementProfile.SKEWED.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=False,
                illumination_correction=False,
                contrast_enhancement=True,
                clahe_clip_limit=1.5,
                dpi=dpi,
            )
        elif norm_profile == EnhancementProfile.LOW_CONTRAST.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                illumination_correction=True,
                contrast_enhancement=True,
                clahe_clip_limit=3.0,
                dpi=dpi,
            )
        elif norm_profile == EnhancementProfile.STAMP_PRESERVING.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                illumination_correction=True,
                contrast_enhancement=True,
                preserve_color=True,
                dpi=dpi,
            )
        elif norm_profile == EnhancementProfile.BINARIZED.value:
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                illumination_correction=True,
                contrast_enhancement=True,
                binarize_enabled=True,
                binarize_method="OTSU",
                dpi=dpi,
            )
        else:  # STANDARD or CUSTOM
            config = cls(
                profile=norm_profile,
                deskew_enabled=True,
                denoise_enabled=True,
                illumination_correction=True,
                contrast_enhancement=True,
                clahe_clip_limit=2.0,
                dpi=dpi,
            )

        # Apply user overrides
        for k, v in overrides.items():
            if hasattr(config, k) and v is not None:
                setattr(config, k, v)

        return config


@dataclass
class EnhancedPageResult:
    """Complete output artifact, metrics, and decision rationale from enhancement."""

    enhanced_np: np.ndarray
    png_bytes: bytes
    profile: str
    operations_applied: List[str]
    skew_angle_corrected: float
    before_metrics: ImageMetrics
    after_metrics: ImageMetrics
    is_improved: bool
    recommendation: str  # "USE_ENHANCED" or "KEEP_ORIGINAL"


class ImageEnhancer:
    """Non-destructive image enhancement and preprocessing engine."""

    def __init__(self, iqa_assessor: Optional[ImageQualityAssessor] = None) -> None:
        """Initialize image enhancer with optical quality assessor."""
        self.iqa = iqa_assessor or ImageQualityAssessor()

    def compute_metrics(self, image_np: np.ndarray, dpi: int = 300) -> ImageMetrics:
        """Compute optical quality and geometric metrics on an image array."""
        h, w = image_np.shape[:2]

        if len(image_np.shape) == 3 and image_np.shape[2] >= 3:
            gray = cv2.cvtColor(image_np, cv2.COLOR_BGR2GRAY)
        elif len(image_np.shape) == 3 and image_np.shape[2] == 1:
            gray = image_np[:, :, 0]
        else:
            gray = image_np

        blur_score = round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2)
        contrast = round(float(np.std(gray)), 2)
        brightness = round(float(np.mean(gray)), 2)
        skew_angle = round(float(self.iqa.compute_skew_angle(gray)), 2)

        # High-frequency noise estimation via median filter residual
        diff = cv2.absdiff(gray, cv2.medianBlur(gray, 3))
        noise_metric = round(float(np.mean(diff)), 2)

        return ImageMetrics(
            blur_score=blur_score,
            contrast=contrast,
            brightness=brightness,
            skew_angle=skew_angle,
            noise_metric=noise_metric,
            width=w,
            height=h,
            dpi=dpi,
        )

    def deskew(
        self,
        image: np.ndarray,
        known_skew: Optional[float] = None,
    ) -> Tuple[np.ndarray, float]:
        """Detect and correct rotation skew with boundary expansion to prevent clipping.

        Args:
            image: Input BGR or Grayscale image array.
            known_skew: Optional pre-calculated skew angle in degrees.

        Returns:
            Tuple of (deskewed_image, angle_corrected).
        """
        if known_skew is None:
            if len(image.shape) == 3:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            else:
                gray = image
            angle = self.iqa.compute_skew_angle(gray)
        else:
            angle = known_skew

        # If tilt is negligible, do not resample pixels
        if abs(angle) < 0.2:
            return image.copy(), 0.0

        h, w = image.shape[:2]
        center = (w / 2.0, h / 2.0)
        rot_mat = cv2.getRotationMatrix2D(center, -angle, 1.0)

        # Calculate expanded bounding dimensions
        cos_val = abs(rot_mat[0, 0])
        sin_val = abs(rot_mat[0, 1])
        new_w = int((h * sin_val) + (w * cos_val))
        new_h = int((h * cos_val) + (w * sin_val))

        # Adjust translation vector to center rotated image
        rot_mat[0, 2] += (new_w / 2.0) - center[0]
        rot_mat[1, 2] += (new_h / 2.0) - center[1]

        border_val = (255, 255, 255) if len(image.shape) == 3 else 255

        deskewed = cv2.warpAffine(
            image,
            rot_mat,
            (new_w, new_h),
            flags=cv2.INTER_LANCZOS4,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=border_val,
        )
        return deskewed, round(float(angle), 2)

    def denoise(
        self,
        image: np.ndarray,
        method: str = "bilateral",
        dpi: int = 300,
    ) -> np.ndarray:
        """Apply noise suppression while preserving text stroke edges.

        Args:
            image: Grayscale or BGR image array.
            method: 'bilateral', 'fast_nl', or 'median'.
            dpi: Resolution for kernel scaling.
        """
        scale = dpi / 300.0

        if method == "median":
            ksize = max(3, int(3 * scale)) | 1
            return cv2.medianBlur(image, ksize)
        elif method == "fast_nl":
            if len(image.shape) == 3:
                return cv2.fastNlMeansDenoisingColored(image, None, 10, 10, 7, 21)
            else:
                return cv2.fastNlMeansDenoising(image, None, 10, 7, 21)
        else:  # bilateral filter (default)
            d = max(5, int(7 * scale))
            sigma_color = 50.0
            sigma_space = 50.0 * scale
            if len(image.shape) == 3:
                return cv2.bilateralFilter(image, d, sigma_color, sigma_space)
            else:
                return cv2.bilateralFilter(image, d, sigma_color, sigma_space)

    def correct_illumination(self, gray: np.ndarray, dpi: int = 300) -> np.ndarray:
        """Flatten non-uniform illumination and background paper discoloration."""
        scale = dpi / 300.0
        ksize = max(25, int(41 * scale)) | 1
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (ksize, ksize))

        # Morphological dilation estimates paper background intensity
        background = cv2.morphologyEx(gray, cv2.MORPH_DILATE, kernel)
        blur_ksize = max(11, int(21 * scale)) | 1
        background = cv2.medianBlur(background, blur_ksize)

        # Avoid division by zero
        background = np.maximum(background, 1)

        # Division normalization: (gray / background) * 255
        normalized = np.clip(
            (gray.astype(np.float32) / background.astype(np.float32)) * 255.0,
            0,
            255,
        ).astype(np.uint8)

        return normalized

    def enhance_contrast(
        self,
        gray: np.ndarray,
        clip_limit: float = 2.0,
        tile_size: int = 8,
    ) -> np.ndarray:
        """Apply Contrast Limited Adaptive Histogram Equalization (CLAHE)."""
        clahe = cv2.createCLAHE(
            clipLimit=clip_limit, tileGridSize=(tile_size, tile_size)
        )
        return clahe.apply(gray)

    def sharpen(self, gray_or_bgr: np.ndarray) -> np.ndarray:
        """Enhance text stroke acuity via unsharp masking."""
        blurred = cv2.GaussianBlur(gray_or_bgr, (0, 0), sigmaX=3.0)
        sharpened = cv2.addWeighted(gray_or_bgr, 1.5, blurred, -0.5, 0)
        return sharpened

    def apply_morphology(
        self,
        binary_or_gray: np.ndarray,
        op: str = "close",
        dpi: int = 300,
    ) -> np.ndarray:
        """Apply morphological stroke bridging or speckle suppression."""
        k = max(2, int(2 * (dpi / 300.0)))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))

        if op.lower() == "open":
            return cv2.morphologyEx(binary_or_gray, cv2.MORPH_OPEN, kernel)
        else:  # close
            return cv2.morphologyEx(binary_or_gray, cv2.MORPH_CLOSE, kernel)

    def binarize(
        self,
        gray: np.ndarray,
        method: str = "OTSU",
        dpi: int = 300,
    ) -> np.ndarray:
        """Binarize grayscale page into 8-bit black-and-white raster."""
        norm_method = method.upper()

        if norm_method == "ADAPTIVE":
            block_size = max(11, int(25 * (dpi / 300.0))) | 1
            return cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                block_size,
                10,
            )
        elif norm_method == "SAUVOLA":
            block_size = max(15, int(31 * (dpi / 300.0))) | 1
            mean = cv2.boxFilter(
                gray.astype(np.float32), cv2.CV_32F, (block_size, block_size)
            )
            sqmean = cv2.boxFilter(
                gray.astype(np.float32) ** 2, cv2.CV_32F, (block_size, block_size)
            )
            std = np.sqrt(np.maximum(sqmean - mean**2, 0))
            k = 0.2
            r = 128.0
            thresh = mean * (1.0 + k * ((std / r) - 1.0))
            binary = np.where(gray.astype(np.float32) > thresh, 255, 0).astype(np.uint8)
            return binary
        else:  # OTSU
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return binary

    def preserve_stamps_and_color(
        self,
        source_bgr: np.ndarray,
        enhanced_gray: np.ndarray,
    ) -> Tuple[np.ndarray, bool]:
        """Preserve high-saturation revenue stamps, seals, and ink annotations.

        Extracts color ink regions via HSV saturation masking and composites
        them over the enhanced/binarized text background.

        Returns:
            Tuple of (composited_bgr_image, stamps_detected_flag).
        """
        # Convert enhanced grayscale to 3-channel BGR
        if len(enhanced_gray.shape) == 2:
            base_bgr = cv2.cvtColor(enhanced_gray, cv2.COLOR_GRAY2BGR)
        else:
            base_bgr = enhanced_gray.copy()

        if len(source_bgr.shape) < 3 or source_bgr.shape[2] < 3:
            return base_bgr, False

        hsv = cv2.cvtColor(source_bgr, cv2.COLOR_BGR2HSV)
        # Revenue stamp ink (red, violet, blue, green) exhibits high saturation
        # Parchment background and black carbon ink have low saturation (< 50)
        stamp_mask = (hsv[:, :, 1] > 55) & (hsv[:, :, 2] > 45)

        stamp_pixel_count = int(np.count_nonzero(stamp_mask))
        if stamp_pixel_count < 100:
            return base_bgr, False

        # Dilate stamp mask slightly by 1-2 pixels to preserve stamp stroke borders
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        stamp_mask_dilated = cv2.dilate(stamp_mask.astype(np.uint8), kernel) > 0

        # Ensure spatial dimension match (e.g. if source and enhanced match)
        if base_bgr.shape[:2] == source_bgr.shape[:2]:
            output = base_bgr.copy()
            output[stamp_mask_dilated] = source_bgr[stamp_mask_dilated]
            return output, True
        else:
            return base_bgr, False

    def evaluate_improvement(
        self,
        before: ImageMetrics,
        after: ImageMetrics,
        operations: List[str],
    ) -> Tuple[bool, str]:
        """Rigorously determine whether enhancement measurably improved document quality.

        Avoids destructive overprocessing assumptions.

        Returns:
            Tuple of (is_improved: bool, recommendation: str).
        """
        score = 0

        # 1. Skew reduction
        if abs(before.skew_angle) > 1.5:
            if abs(after.skew_angle) < abs(before.skew_angle):
                score += 2
        elif abs(after.skew_angle) <= 1.0:
            score += 1

        # 2. Contrast health (faded or washed-out documents)
        if before.contrast < 30.0:
            if after.contrast >= 35.0:
                score += 2
        elif 35.0 <= after.contrast <= 120.0:
            score += 1

        # 3. Noise reduction
        if "denoise" in operations:
            if after.noise_metric < before.noise_metric:
                score += 1

        # 4. Critical degradation checks (overprocessing guards)
        # Extreme contrast collapse (washed out or solid white/black)
        if after.contrast < 10.0:
            return False, "KEEP_ORIGINAL"

        # Extreme blur introduction
        if after.blur_score < 40.0 and before.blur_score >= 60.0:
            return False, "KEEP_ORIGINAL"

        # Extreme brightness loss (blacked out image)
        if after.brightness < 20.0:
            return False, "KEEP_ORIGINAL"

        is_improved = score >= 2
        recommendation = "USE_ENHANCED" if is_improved else "KEEP_ORIGINAL"
        return is_improved, recommendation

    def enhance(
        self,
        image_np: np.ndarray,
        config: Optional[EnhancementConfig] = None,
    ) -> EnhancedPageResult:
        """Execute complete enhancement pipeline according to configuration.

        Args:
            image_np: Source image array (BGR or Grayscale).
            config: Optional EnhancementConfig instance.

        Returns:
            EnhancedPageResult with enhanced image, PNG bytes, metrics, and recommendation.
        """
        cfg = config or EnhancementConfig.from_profile("STANDARD")
        operations: List[str] = []

        before_metrics = self.compute_metrics(image_np, dpi=cfg.dpi)
        working_img = image_np.copy()
        skew_angle_corrected = 0.0

        # Step 1: Deskewing
        if cfg.deskew_enabled and abs(before_metrics.skew_angle) >= 0.2:
            working_img, angle_applied = self.deskew(
                working_img, known_skew=before_metrics.skew_angle
            )
            skew_angle_corrected = angle_applied
            operations.append(f"deskew({angle_applied:.2f} deg)")

        # Prepare source for color stamp preservation
        deskewed_source = working_img.copy()

        # Step 2: Grayscale conversion for text enhancement
        if len(working_img.shape) == 3 and working_img.shape[2] >= 3:
            gray = cv2.cvtColor(working_img, cv2.COLOR_BGR2GRAY)
            operations.append("grayscale_conversion")
        elif len(working_img.shape) == 3 and working_img.shape[2] == 1:
            gray = working_img[:, :, 0]
        else:
            gray = working_img

        # Step 3: Denoising
        if cfg.denoise_enabled:
            gray = self.denoise(gray, method=cfg.denoise_method, dpi=cfg.dpi)
            operations.append(f"denoise({cfg.denoise_method})")

        # Step 4: Background illumination flattening
        if cfg.illumination_correction:
            gray = self.correct_illumination(gray, dpi=cfg.dpi)
            operations.append("illumination_flattening")

        # Step 5: Dynamic range & contrast enhancement (CLAHE)
        if cfg.contrast_enhancement:
            gray = self.enhance_contrast(
                gray,
                clip_limit=cfg.clahe_clip_limit,
                tile_size=cfg.clahe_tile_grid_size,
            )
            operations.append(f"clahe(clip={cfg.clahe_clip_limit})")

        # Step 6: Sharpening (if enabled)
        if cfg.sharpen_enabled:
            gray = self.sharpen(gray)
            operations.append("unsharp_mask_sharpen")

        # Step 7: Binarization (if requested)
        if cfg.binarize_enabled:
            gray = self.binarize(gray, method=cfg.binarize_method, dpi=cfg.dpi)
            operations.append(f"binarize({cfg.binarize_method})")

        # Step 8: Morphological operations (if enabled)
        if cfg.morphology_enabled:
            gray = self.apply_morphology(gray, op=cfg.morphology_op, dpi=cfg.dpi)
            operations.append(f"morphology({cfg.morphology_op})")

        # Step 9: Stamp and color preservation
        stamps_preserved = False
        if (
            cfg.preserve_color
            or cfg.profile == EnhancementProfile.STAMP_PRESERVING.value
        ):
            final_img, stamps_preserved = self.preserve_stamps_and_color(
                deskewed_source, gray
            )
            if stamps_preserved:
                operations.append("stamp_color_preservation")
        else:
            # If color was not explicitly preserved, output is enhanced 8-bit grayscale
            final_img = gray

        # Step 10: Compute after metrics
        after_metrics = self.compute_metrics(final_img, dpi=cfg.dpi)

        # Step 11: Evaluate improvement
        is_improved, recommendation = self.evaluate_improvement(
            before=before_metrics,
            after=after_metrics,
            operations=operations,
        )

        # Step 12: Encode to PNG bytes
        pil_img = Image.fromarray(
            cv2.cvtColor(final_img, cv2.COLOR_BGR2RGB)
            if len(final_img.shape) == 3
            else final_img
        )
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        return EnhancedPageResult(
            enhanced_np=final_img,
            png_bytes=png_bytes,
            profile=cfg.profile,
            operations_applied=operations,
            skew_angle_corrected=skew_angle_corrected,
            before_metrics=before_metrics,
            after_metrics=after_metrics,
            is_improved=is_improved,
            recommendation=recommendation,
        )
