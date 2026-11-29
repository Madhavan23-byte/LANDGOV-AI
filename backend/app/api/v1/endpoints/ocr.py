"""
LandGov AI — OCR Engine Telemetry & System Status Endpoints.

Provides REST endpoints for querying host OCR engine capabilities,
binary availability, and installed language packs.

References:
    - Phase 0: docs/phase-0/ocr_engine_comparison.md
    - Phase 0: docs/phase-0/api_specification.md
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_ocr_service
from app.ocr.service import OCRService
from app.schemas.ocr import OCREngineStatusResponse

router = APIRouter(prefix="/ocr", tags=["OCR Engine"])


@router.get(
    "/status",
    response_model=OCREngineStatusResponse,
    summary="Get OCR engine status and language packs",
    description="Query host environment OCR engine installation state, binary version, and available language packs.",
)
async def get_ocr_engine_status(
    service: OCRService = Depends(get_ocr_service),
) -> OCREngineStatusResponse:
    """Return host OCR engine availability and language pack metadata."""
    return service.get_engine_status()
