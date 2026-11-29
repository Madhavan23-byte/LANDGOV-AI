"""
LandGov AI — Document Decomposer Module.

Parses multi-page PDFs and multi-frame images into discrete, high-resolution page rasters:
- PyMuPDF (fitz) integration for lossless vector-to-raster PDF page rendering
- Pillow integration for multi-page TIFF, PNG, and JPEG documents
- Configurable rendering DPI (default 300 DPI per FR-005)
- Decompression bomb and resource exhaustion safeguards (RSK-003: W, H <= 10,000 px)
- Encrypted document rejection (RSK-002)
- On-the-fly Image Quality Assessment (IQA) for every decomposed page

References:
    - Phase 0: docs/phase-0/requirements_specification.md (FR-005, FR-006)
    - Phase 0: docs/phase-0/ocr_engine_comparison.md (Section 1: Supporting Libraries)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-002, RSK-003)
"""

import io
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import fitz  # PyMuPDF
import numpy as np
from PIL import Image

from app.core.exceptions import DocumentEncryptedError, FileProcessingError
from app.processing.iqa import ImageQualityAssessor, IQAMetrics

logger = logging.getLogger(__name__)

# Phase 0 Safety Bounds
MAX_ALLOWED_PAGES = 500
MAX_RASTER_DIMENSION = 10000  # 10,000 x 10,000 pixels maximum


@dataclass
class DecomposedPageData:
    """Represents a single rendered page artifact and its optical quality metrics."""

    page_number: int  # 1-indexed
    width_pixels: int
    height_pixels: int
    dpi: int
    png_bytes: bytes
    iqa: IQAMetrics


class DocumentDecomposer:
    """Lossless page extraction and rendering engine."""

    def __init__(
        self,
        target_dpi: int = 300,
        iqa_assessor: Optional[ImageQualityAssessor] = None,
    ) -> None:
        """Initialize decomposer with rendering DPI and IQA assessor.

        Args:
            target_dpi: Target output rendering resolution (default 300 DPI).
            iqa_assessor: Optional custom IQA assessor instance.
        """
        self.target_dpi = target_dpi
        self.iqa = iqa_assessor or ImageQualityAssessor()

    def decompose(
        self,
        file_path: Path,
        mime_type: str,
        dpi: Optional[int] = None,
    ) -> List[DecomposedPageData]:
        """Decompose a file into discrete rendered page rasters with IQA metrics.

        Args:
            file_path: Absolute or relative Path to source file.
            mime_type: Validated MIME type of source file.
            dpi: Optional override for rendering DPI.

        Returns:
            List of DecomposedPageData objects ordered by page_number.

        Raises:
            DocumentEncryptedError: If document is password-protected.
            FileProcessingError: On corrupted data, decompression bomb, or parsing error.
        """
        resolved_dpi = dpi or self.target_dpi
        target = Path(file_path)

        if not target.is_file():
            raise FileProcessingError(
                message=f"Original document file does not exist on disk: {target.name}",
                details={"filename": target.name},
                status_code=404,
            )

        norm_mime = mime_type.lower()

        if norm_mime == "application/pdf":
            return self._decompose_pdf(target, resolved_dpi)
        elif norm_mime in ("image/tiff", "image/png", "image/jpeg"):
            return self._decompose_image(target, resolved_dpi)
        else:
            raise FileProcessingError(
                message=f"Unsupported format for page decomposition: {mime_type}",
                details={"mime_type": mime_type},
                status_code=415,
            )

    def _decompose_pdf(self, file_path: Path, dpi: int) -> List[DecomposedPageData]:
        """Decompose PDF pages using PyMuPDF."""
        try:
            doc = fitz.open(str(file_path))
        except Exception as exc:
            logger.exception("Failed to open PDF document %s", file_path)
            raise FileProcessingError(
                message=f"Corrupted or invalid PDF document: {file_path.name}",
                details={"error": str(exc)},
            ) from exc

        try:
            if doc.is_encrypted or doc.needs_pass:
                raise DocumentEncryptedError(
                    message=f"PDF document is password-protected or encrypted: {file_path.name}",
                    details={"filename": file_path.name},
                )

            page_count = len(doc)
            if page_count == 0:
                raise FileProcessingError(
                    message=f"PDF document contains 0 pages: {file_path.name}",
                    details={"filename": file_path.name},
                )

            if page_count > MAX_ALLOWED_PAGES:
                raise FileProcessingError(
                    message=f"Document exceeds maximum allowable page threshold ({MAX_ALLOWED_PAGES} pages).",
                    details={
                        "page_count": page_count,
                        "max_allowed": MAX_ALLOWED_PAGES,
                    },
                )

            pages_data: List[DecomposedPageData] = []
            zoom = dpi / 72.0  # 72 points per inch in PDF coordinate space
            matrix = fitz.Matrix(zoom, zoom)

            for idx in range(page_count):
                page_num = idx + 1
                page = doc.load_page(idx)

                # Render page to pixmap raster
                pix = page.get_pixmap(matrix=matrix, alpha=False)

                # Defense against decompression bombs (RSK-003)
                if (
                    pix.width > MAX_RASTER_DIMENSION
                    or pix.height > MAX_RASTER_DIMENSION
                ):
                    raise FileProcessingError(
                        message=(
                            f"Rendered page {page_num} dimensions ({pix.width}x{pix.height}) "
                            f"exceed maximum safety ceiling of {MAX_RASTER_DIMENSION}px."
                        ),
                        details={
                            "page": page_num,
                            "width": pix.width,
                            "height": pix.height,
                        },
                    )

                # Generate PNG bytes
                png_bytes = pix.tobytes("png")

                # Convert samples buffer to NumPy array for IQA analysis
                # Pixmap samples are in RGB format (pix.n is 3)
                img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                    (pix.height, pix.width, pix.n)
                )

                # Assess image quality
                metrics = self.iqa.assess_image(img_np, dpi=dpi)

                pages_data.append(
                    DecomposedPageData(
                        page_number=page_num,
                        width_pixels=pix.width,
                        height_pixels=pix.height,
                        dpi=dpi,
                        png_bytes=png_bytes,
                        iqa=metrics,
                    )
                )

                # Clean up native pixmap to prevent memory leaks during long runs
                pix = None

            return pages_data

        finally:
            doc.close()

    def _decompose_image(self, file_path: Path, dpi: int) -> List[DecomposedPageData]:
        """Decompose single or multi-frame image formats (TIFF, PNG, JPEG) using Pillow."""
        try:
            with Image.open(str(file_path)) as img:
                pages_data: List[DecomposedPageData] = []
                frame_idx = 0

                while True:
                    try:
                        img.seek(frame_idx)
                        page_num = frame_idx + 1

                        if page_num > MAX_ALLOWED_PAGES:
                            raise FileProcessingError(
                                message=f"Image exceeds maximum allowable frame threshold ({MAX_ALLOWED_PAGES} frames).",
                                details={
                                    "frames": page_num,
                                    "max_allowed": MAX_ALLOWED_PAGES,
                                },
                            )

                        frame = img.copy()

                        # Convert palette or RGBA images to standard RGB
                        if frame.mode not in ("RGB", "L"):
                            frame = frame.convert("RGB")

                        width, height = frame.size

                        # Decompression bomb guard
                        if (
                            width > MAX_RASTER_DIMENSION
                            or height > MAX_RASTER_DIMENSION
                        ):
                            raise FileProcessingError(
                                message=(
                                    f"Frame {page_num} dimensions ({width}x{height}) "
                                    f"exceed maximum safety ceiling of {MAX_RASTER_DIMENSION}px."
                                ),
                                details={
                                    "frame": page_num,
                                    "width": width,
                                    "height": height,
                                },
                            )

                        # Encode frame to PNG bytes buffer
                        buf = io.BytesIO()
                        frame.save(buf, format="PNG")
                        png_bytes = buf.getvalue()

                        # Convert PIL Image to NumPy array for OpenCV IQA
                        img_np = np.array(frame)

                        # Run IQA
                        metrics = self.iqa.assess_image(img_np, dpi=dpi)

                        pages_data.append(
                            DecomposedPageData(
                                page_number=page_num,
                                width_pixels=width,
                                height_pixels=height,
                                dpi=dpi,
                                png_bytes=png_bytes,
                                iqa=metrics,
                            )
                        )

                        frame_idx += 1

                    except EOFError:
                        break

                if not pages_data:
                    raise FileProcessingError(
                        message=f"No readable frames found in image: {file_path.name}",
                        details={"filename": file_path.name},
                    )

                return pages_data

        except FileProcessingError:
            raise
        except Exception as exc:
            logger.exception("Failed to open or process image document %s", file_path)
            raise FileProcessingError(
                message=f"Corrupted or invalid image document: {file_path.name}",
                details={"error": str(exc)},
            ) from exc
