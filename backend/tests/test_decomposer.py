"""
LandGov AI — Document Decomposer Unit Tests.

Validates multi-page PDF decomposition, multi-frame TIFF parsing, single-frame
image extraction, encrypted document rejection, decompression bomb guards,
and corrupted file handling.
"""

from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image
import pytest

from app.core.exceptions import DocumentEncryptedError, FileProcessingError
from app.processing.decomposer import DocumentDecomposer, DecomposedPageData


def test_decompose_multipage_pdf(tmp_path: Path):
    """Verify clean decomposition of a multi-page PDF into discrete 300 DPI rasters."""
    pdf_path = tmp_path / "sample_patta.pdf"
    doc = fitz.open()

    for i in range(3):
        page = doc.new_page(width=595, height=842)  # A4 at 72 pt/in
        for y in range(80, 800, 40):
            page.insert_text(
                (50, y),
                f"GOVERNMENT OF TAMIL NADU - PATTA RECORD PAGE {i + 1} - Survey No: 124/{i + 1}A - Village: Kanchipuram",
                fontsize=11,
            )

    doc.save(str(pdf_path))
    doc.close()

    decomposer = DocumentDecomposer(target_dpi=300)
    pages = decomposer.decompose(pdf_path, mime_type="application/pdf")

    assert len(pages) == 3
    for idx, page_data in enumerate(pages):
        assert isinstance(page_data, DecomposedPageData)
        assert page_data.page_number == idx + 1
        assert page_data.dpi == 300
        # A4 at 300 DPI is approx 2479 x 3508 pixels
        assert 2400 <= page_data.width_pixels <= 2500
        assert 3400 <= page_data.height_pixels <= 3600
        assert page_data.png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
        assert page_data.iqa is not None
        assert page_data.iqa.dpi == 300
        assert page_data.iqa.quality_flag in ("HIGH_QUALITY", "ACCEPTABLE")


def test_decompose_single_image_png(tmp_path: Path):
    """Verify single-page PNG image decomposition and metric assessment."""
    img_path = tmp_path / "khasra_map.png"
    img = Image.new("RGB", (800, 600), color=(255, 255, 255))
    img.save(str(img_path), format="PNG")

    decomposer = DocumentDecomposer(target_dpi=300)
    pages = decomposer.decompose(img_path, mime_type="image/png")

    assert len(pages) == 1
    page = pages[0]
    assert page.page_number == 1
    assert page.width_pixels == 800
    assert page.height_pixels == 600
    assert page.dpi == 300
    assert page.png_bytes.startswith(b"\x89PNG\r\n\x1a\n")


def test_decompose_multiframe_tiff(tmp_path: Path):
    """Verify multi-page TIFF image decomposition produces discrete page items."""
    tiff_path = tmp_path / "legacy_register.tiff"
    frame1 = Image.new("RGB", (600, 800), color=(250, 250, 250))
    frame2 = Image.new("RGB", (600, 800), color=(240, 240, 240))

    frame1.save(
        str(tiff_path),
        save_all=True,
        append_images=[frame2],
        format="TIFF",
    )

    decomposer = DocumentDecomposer(target_dpi=300)
    pages = decomposer.decompose(tiff_path, mime_type="image/tiff")

    assert len(pages) == 2
    assert pages[0].page_number == 1
    assert pages[1].page_number == 2
    assert pages[0].width_pixels == 600
    assert pages[1].width_pixels == 600


def test_decompose_encrypted_pdf_raises_error(tmp_path: Path):
    """Verify encrypted PDF files are rejected with DocumentEncryptedError (RSK-002)."""
    enc_path = tmp_path / "protected_record.pdf"
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((50, 50), "Confidential Acquisition Survey")
    doc.save(
        str(enc_path),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="AdminSecret@2026",
        user_pw="UserPassword",
    )
    doc.close()

    decomposer = DocumentDecomposer()
    with pytest.raises(DocumentEncryptedError) as exc_info:
        decomposer.decompose(enc_path, mime_type="application/pdf")

    assert "password-protected" in str(exc_info.value.message).lower()


def test_decompose_corrupted_file_raises_error(tmp_path: Path):
    """Verify corrupted PDF bytes trigger FileProcessingError."""
    corrupted_path = tmp_path / "damaged_record.pdf"
    corrupted_path.write_bytes(b"%PDF-1.4 corrupt header garbage data 1234567890")

    decomposer = DocumentDecomposer()
    with pytest.raises(FileProcessingError) as exc_info:
        decomposer.decompose(corrupted_path, mime_type="application/pdf")

    assert "Corrupted or invalid" in str(exc_info.value.message)


def test_decompose_dimension_ceiling_exceeded(tmp_path: Path):
    """Verify defense against decompression bombs (RSK-003: dimensions > 10,000 px)."""
    bomb_path = tmp_path / "decompression_bomb.pdf"
    doc = fitz.open()
    # A PDF page of 3000 x 3000 points rendered at 300 DPI will be ~12500 x 12500 pixels
    doc.new_page(width=3000, height=3000)
    doc.save(str(bomb_path))
    doc.close()

    decomposer = DocumentDecomposer(target_dpi=300)
    with pytest.raises(FileProcessingError) as exc_info:
        decomposer.decompose(bomb_path, mime_type="application/pdf")

    assert "exceed maximum safety ceiling" in str(exc_info.value.message)


def test_decompose_nonexistent_file_raises_error(tmp_path: Path):
    """Verify attempting to decompose a nonexistent file raises 404 FileProcessingError."""
    missing_path = tmp_path / "ghost_file.pdf"
    decomposer = DocumentDecomposer()

    with pytest.raises(FileProcessingError) as exc_info:
        decomposer.decompose(missing_path, mime_type="application/pdf")

    assert exc_info.value.status_code == 404
