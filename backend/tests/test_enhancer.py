"""
LandGov AI — Image Enhancement & Preprocessing Unit Tests.

Validates:
- Rotation deskewing with boundary expansion and white padding
- Noise reduction filters (Bilateral, Fast Non-Local Means, Median)
- Background illumination flattening for non-uniformly shaded parchment
- Dynamic range and contrast enhancement via CLAHE
- Otsu, Adaptive Gaussian, and Sauvola thresholding binarization
- Color stamp, seal, and annotation preservation
- Preprocessing profiles (STANDARD, FADED, NOISY, SKEWED, LOW_CONTRAST, STAMP_PRESERVING)
- Quantitative improvement evaluation and recommendation logic
"""

import cv2
import numpy as np

from app.processing.enhancer import (
    EnhancementConfig,
    ImageEnhancer,
    ImageMetrics,
)
from tests.test_iqa import _create_synthetic_text_image


def test_enhancer_deskew_correction():
    """Verify that document skew is accurately detected and corrected with boundary expansion."""
    enhancer = ImageEnhancer()
    tilted_img = _create_synthetic_text_image(skew_angle=8.0)

    before_metrics = enhancer.compute_metrics(tilted_img)
    assert abs(before_metrics.skew_angle) > 5.0

    deskewed_img, angle_corrected = enhancer.deskew(tilted_img)
    assert abs(angle_corrected - 8.0) < 1.0

    after_metrics = enhancer.compute_metrics(deskewed_img)
    assert abs(after_metrics.skew_angle) <= 1.0

    # Verify boundary expansion (new canvas is larger to avoid corner clipping)
    assert deskewed_img.shape[0] >= tilted_img.shape[0]
    assert deskewed_img.shape[1] >= tilted_img.shape[1]


def test_enhancer_noise_reduction_filters():
    """Verify noise reduction using bilateral, fast_nl, and median filters."""
    enhancer = ImageEnhancer()
    clean_img = _create_synthetic_text_image(skew_angle=0.0)
    gray = cv2.cvtColor(clean_img, cv2.COLOR_BGR2GRAY)

    # Add Gaussian noise
    noise = np.random.normal(0, 15, gray.shape).astype(np.int16)
    noisy_gray = np.clip(gray.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    noisy_metrics = enhancer.compute_metrics(noisy_gray)
    assert noisy_metrics.noise_metric > 5.0

    # Test Bilateral Filter
    denoised_bilateral = enhancer.denoise(noisy_gray, method="bilateral")
    bilateral_metrics = enhancer.compute_metrics(denoised_bilateral)
    assert bilateral_metrics.noise_metric < noisy_metrics.noise_metric

    # Test Median Filter
    denoised_median = enhancer.denoise(noisy_gray, method="median")
    median_metrics = enhancer.compute_metrics(denoised_median)
    assert median_metrics.noise_metric < noisy_metrics.noise_metric

    # Test Fast Non-Local Means
    denoised_fast_nl = enhancer.denoise(noisy_gray, method="fast_nl")
    fast_nl_metrics = enhancer.compute_metrics(denoised_fast_nl)
    assert fast_nl_metrics.noise_metric < noisy_metrics.noise_metric


def test_enhancer_illumination_correction():
    """Verify flattening of non-uniform illumination and shading across page."""
    enhancer = ImageEnhancer()
    h, w = 400, 600

    # Create artificial illumination gradient (100 on left edge to 240 on right edge)
    gradient = np.linspace(100, 240, w, dtype=np.uint8)
    shadow_bg = np.tile(gradient, (h, 1))

    # Add dark text
    cv2.putText(
        shadow_bg,
        "SURVEY REGISTER NO 142/A",
        (50, 200),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        30,
        2,
    )

    corrected = enhancer.correct_illumination(shadow_bg, dpi=300)
    assert corrected.shape == shadow_bg.shape
    # Corrected image should have normalized paper background near white
    assert corrected[:, -50:].mean() > 200
    assert corrected[:, :50].mean() > 200


def test_enhancer_clahe_contrast_enhancement():
    """Verify CLAHE dynamic range expansion on faded text."""
    enhancer = ImageEnhancer()
    h, w = 300, 400

    # Low contrast paper (light gray 200) with faint text (175) -> dynamic range std dev < 15
    faded = np.full((h, w), 200, dtype=np.uint8)
    cv2.putText(
        faded, "FADED PATTA 1952", (40, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 175, 2
    )

    before_metrics = enhancer.compute_metrics(faded)
    assert before_metrics.contrast < 15.0

    enhanced = enhancer.enhance_contrast(faded, clip_limit=3.5)
    after_metrics = enhancer.compute_metrics(enhanced)
    assert after_metrics.contrast > before_metrics.contrast


def test_enhancer_binarization_methods():
    """Verify Otsu, Adaptive Gaussian, and Sauvola thresholding generate 8-bit binary outputs."""
    enhancer = ImageEnhancer()
    img = _create_synthetic_text_image()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Otsu
    otsu_bin = enhancer.binarize(gray, method="OTSU")
    assert set(np.unique(otsu_bin)).issubset({0, 255})

    # Adaptive
    adapt_bin = enhancer.binarize(gray, method="ADAPTIVE")
    assert set(np.unique(adapt_bin)).issubset({0, 255})

    # Sauvola
    sauvola_bin = enhancer.binarize(gray, method="SAUVOLA")
    assert set(np.unique(sauvola_bin)).issubset({0, 255})


def test_enhancer_stamp_and_color_preservation():
    """Verify high-saturation stamps/seals are preserved in color while enhancing text."""
    enhancer = ImageEnhancer()
    h, w = 400, 600

    # Cream/yellowish paper with black text
    doc_img = np.full((h, w, 3), 235, dtype=np.uint8)
    cv2.putText(
        doc_img,
        "OFFICE OF THE TAHSILDAR",
        (50, 100),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (20, 20, 20),
        2,
    )

    # Official violet/red revenue seal (high saturation in BGR)
    cv2.circle(doc_img, (450, 200), 50, (30, 30, 220), 4)  # Red outer ring
    cv2.putText(
        doc_img,
        "SEAL",
        (420, 205),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (30, 30, 220),
        2,
    )

    config = EnhancementConfig.from_profile(
        "STAMP_PRESERVING", preserve_color=True, deskew_enabled=False
    )
    result = enhancer.enhance(doc_img, config=config)

    assert result.enhanced_np.shape == doc_img.shape
    assert "stamp_color_preservation" in result.operations_applied

    # Check that seal area retained red saturation
    hsv_out = cv2.cvtColor(result.enhanced_np, cv2.COLOR_BGR2HSV)
    seal_pixels = hsv_out[190:210, 440:460]
    assert np.any(seal_pixels[:, :, 1] > 50)  # Saturation preserved


def test_enhancer_profile_presets():
    """Verify that factory constructors yield expected parameters for each profile."""
    p_faded = EnhancementConfig.from_profile("FADED")
    assert p_faded.clahe_clip_limit == 3.5
    assert p_faded.sharpen_enabled is True

    p_noisy = EnhancementConfig.from_profile("NOISY")
    assert p_noisy.denoise_method == "median"
    assert p_noisy.morphology_enabled is True

    p_skewed = EnhancementConfig.from_profile("SKEWED")
    assert p_skewed.deskew_enabled is True

    p_bin = EnhancementConfig.from_profile("BINARIZED")
    assert p_bin.binarize_enabled is True
    assert p_bin.binarize_method == "OTSU"


def test_enhancer_improvement_evaluation_decision():
    """Verify evaluation logic recommending USE_ENHANCED vs KEEP_ORIGINAL."""
    enhancer = ImageEnhancer()

    # Degraded document (tilted 7 degrees and faded)
    tilted_faded = _create_synthetic_text_image(skew_angle=7.0)
    config = EnhancementConfig.from_profile("STANDARD")
    result = enhancer.enhance(tilted_faded, config=config)

    assert result.is_improved is True
    assert result.recommendation == "USE_ENHANCED"
    assert result.skew_angle_corrected != 0.0

    # Overprocessing guard test: extreme degradation
    good_before = ImageMetrics(
        blur_score=500.0,
        contrast=60.0,
        brightness=220.0,
        skew_angle=0.0,
        noise_metric=1.0,
        width=1000,
        height=1000,
        dpi=300,
    )
    bad_after = ImageMetrics(
        blur_score=20.0,  # extreme blur introduced
        contrast=5.0,  # contrast collapsed
        brightness=10.0,  # blacked out
        skew_angle=0.0,
        noise_metric=20.0,
        width=1000,
        height=1000,
        dpi=300,
    )
    is_improved, rec = enhancer.evaluate_improvement(
        good_before, bad_after, operations=["bad_op"]
    )
    assert is_improved is False
    assert rec == "KEEP_ORIGINAL"
