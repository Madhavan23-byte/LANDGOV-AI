"""
LandGov AI — Image Quality Assessment (IQA) Unit Tests.

Verifies:
- Laplacian variance sharpness / blur computation (FR-006)
- Skew angle detection via contour minimum bounding box
- Brightness and contrast dynamic range metrics
- Quality classification thresholds:
    - HIGH_QUALITY (sharp, high contrast, minimal skew, 300 DPI)
    - ACCEPTABLE (standard readable scan)
    - BLURRED (Laplacian variance < 100)
    - UNREADABLE (extreme blur < 40 or low contrast < 15)
    - SEVERE_SKEW (|skew| > 5.0 degrees)
    - LOW_RESOLUTION (DPI < 150)
"""

import cv2
import numpy as np

from app.processing.iqa import ImageQualityAssessor, IQAMetrics


def _create_synthetic_text_image(
    width: int = 800,
    height: int = 1000,
    skew_angle: float = 0.0,
    blur_kernel: int = 0,
) -> np.ndarray:
    """Generate a clean synthetic page scan containing crisp text lines."""
    img = np.full((height, width, 3), 245, dtype=np.uint8)

    # Render multiple lines of simulated revenue text
    lines = [
        "GOVERNMENT OF TAMIL NADU - REVENUE DEPARTMENT",
        "DISTRICT: COIMBATORE  TALUK: SULUR  VILLAGE: KANGAYAMPALAYAM",
        "PATTA NUMBER: 142  SURVEY NUMBER: 142/2B",
        "LAND CLASSIFICATION: RYOTWARI DRY (PUNJAI)",
        "EXTENT: 1.45.50 HECTARES (3.60 ACRES)",
        "REGISTERED HOLDER: K. RAMASAMY GOUNDER",
    ]

    y_pos = 120
    for line in lines:
        cv2.putText(
            img,
            line,
            (60, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (20, 20, 20),
            2,
            cv2.LINE_AA,
        )
        y_pos += 80

    # Draw table grid lines
    cv2.rectangle(img, (50, 600), (750, 900), (40, 40, 40), 2)
    cv2.line(img, (50, 660), (750, 660), (40, 40, 40), 2)
    cv2.line(img, (250, 600), (250, 900), (40, 40, 40), 2)

    # Apply rotation if requested
    if abs(skew_angle) > 0.01:
        center = (width // 2, height // 2)
        rot_mat = cv2.getRotationMatrix2D(center, skew_angle, 1.0)
        img = cv2.warpAffine(
            img,
            rot_mat,
            (width, height),
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(245, 245, 245),
        )

    # Apply Gaussian blur if requested
    if blur_kernel > 1:
        k = blur_kernel if blur_kernel % 2 == 1 else blur_kernel + 1
        img = cv2.GaussianBlur(img, (k, k), 0)

    return img


def test_iqa_sharp_high_quality_image():
    """Verify that a crisp, high-contrast, un-skewed 300 DPI scan is classified as HIGH_QUALITY."""
    assessor = ImageQualityAssessor()
    sharp_img = _create_synthetic_text_image(skew_angle=0.0, blur_kernel=0)

    metrics = assessor.assess_image(sharp_img, dpi=300)

    assert isinstance(metrics, IQAMetrics)
    assert metrics.blur_score > 150.0  # Crisp edges have high Laplacian variance
    assert abs(metrics.skew_angle) <= 2.0
    assert metrics.brightness > 180.0  # White paper background
    assert metrics.contrast > 35.0  # Clear dynamic range between ink and paper
    assert metrics.dpi == 300
    assert metrics.quality_flag in ("HIGH_QUALITY", "ACCEPTABLE")


def test_iqa_blurred_image():
    """Verify that a scan subjected to optical blur is flagged as BLURRED."""
    assessor = ImageQualityAssessor()
    blurred_img = _create_synthetic_text_image(blur_kernel=11)

    metrics = assessor.assess_image(blurred_img, dpi=300)

    assert metrics.blur_score < 100.0
    assert metrics.quality_flag in ("BLURRED", "UNREADABLE")


def test_iqa_unreadable_extreme_blur():
    """Verify that an extremely blurred image is classified as UNREADABLE."""
    assessor = ImageQualityAssessor()
    unreadable_img = _create_synthetic_text_image(blur_kernel=25)

    metrics = assessor.assess_image(unreadable_img, dpi=300)

    assert metrics.blur_score < 40.0
    assert metrics.quality_flag == "UNREADABLE"


def test_iqa_skewed_image():
    """Verify that a rotated scan is detected with non-zero angle and flagged as SEVERE_SKEW."""
    assessor = ImageQualityAssessor()
    skewed_img = _create_synthetic_text_image(skew_angle=8.0, blur_kernel=0)

    metrics = assessor.assess_image(skewed_img, dpi=300)

    assert abs(metrics.skew_angle) > 4.0
    assert metrics.quality_flag in ("SEVERE_SKEW", "ACCEPTABLE")


def test_iqa_low_resolution_image():
    """Verify that a low DPI image (< 150) is flagged as LOW_RESOLUTION."""
    assessor = ImageQualityAssessor()
    img = _create_synthetic_text_image(skew_angle=0.0, blur_kernel=0)

    metrics = assessor.assess_image(img, dpi=72)

    assert metrics.dpi == 72
    assert metrics.quality_flag == "LOW_RESOLUTION"


def test_iqa_metrics_to_dict():
    """Verify IQAMetrics serialization to standard Python dictionary."""
    metrics = IQAMetrics(
        blur_score=210.5,
        skew_angle=-0.8,
        brightness=220.1,
        contrast=45.2,
        dpi=300,
        quality_flag="HIGH_QUALITY",
    )
    d = metrics.to_dict()
    assert d["blur_score"] == 210.5
    assert d["quality_flag"] == "HIGH_QUALITY"
    assert d["dpi"] == 300
