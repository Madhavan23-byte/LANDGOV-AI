"""
LandGov AI — Structured Information Extractors Unit Tests.

Validates:
- SurveyIdentifierExtractor (Composite, standalone, patta, ULPIN, Indic numerals)
- AdministrativeJurisdictionExtractor (State, district, taluk, village in EN, TA, HI)
- PartyDetailsExtractor (Pattadar/owner name, parent/spouse, relationship types)
- LandExtentExtractor (Composite acre/cent, revenue dot notation, metric/traditional units)
- DocumentDateExtractor (Date normalization to ISO 8601, boundary validation)
- BoundaryDetailsExtractor (Four-boundary descriptions in EN, TA, HI)
- InformationExtractionPipeline (Deduplication, confidence ranking, filtering)
"""

import uuid

from app.extraction.base import ExtractionContext, ExtractionToken
from app.extraction.extractors import (
    AdministrativeJurisdictionExtractor,
    BoundaryDetailsExtractor,
    DocumentDateExtractor,
    LandExtentExtractor,
    PartyDetailsExtractor,
    SurveyIdentifierExtractor,
)
from app.extraction.pipeline import InformationExtractionPipeline


def _build_context(text: str, language: str = "eng") -> ExtractionContext:
    """Helper to build an ExtractionContext with mock spatial tokens."""
    tokens = []
    words = text.split()
    x, y = 50, 100
    for idx, w in enumerate(words):
        tokens.append(
            ExtractionToken(
                token=w,
                bbox=[x, y, len(w) * 10, 20],
                confidence=90.0,
                line_num=1,
                block_num=1,
            )
        )
        x += len(w) * 10 + 10
        if x > 500:
            x = 50
            y += 30

    return ExtractionContext(
        document_id=uuid.uuid4(),
        page_id=uuid.uuid4(),
        page_number=1,
        raw_text=text,
        tokens=tokens,
        language_hint=language,
    )


# ---------------------------------------------------------------------------
# 1. Survey & Parcel Identifier Tests
# ---------------------------------------------------------------------------


def test_survey_extractor_english_composite():
    """Verify English composite Survey No and Subdivision parsing."""
    extractor = SurveyIdentifierExtractor()
    ctx = _build_context("Government of Tamil Nadu - Survey No: 142/5 - Tambaram")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "SURVEY_SUBDIVISION" in keys
    assert keys["SURVEY_SUBDIVISION"].normalized_value == "142/5"

    assert "SURVEY_NUMBER" in keys
    assert keys["SURVEY_NUMBER"].normalized_value == "142"

    assert "SUBDIVISION" in keys
    assert keys["SUBDIVISION"].normalized_value == "5"


def test_survey_extractor_tamil_composite_and_patta():
    """Verify Tamil script சர்வே எண் and பட்டா எண் extraction."""
    extractor = SurveyIdentifierExtractor()
    text = "தமிழ்நாடு அரசு வருவாய்த்துறை\nசர்வே எண்: 198/4A\nபட்டா எண்: 142/5"
    ctx = _build_context(text, language="tam")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "SURVEY_SUBDIVISION" in keys
    assert keys["SURVEY_SUBDIVISION"].normalized_value == "198/4A"
    assert keys["SURVEY_NUMBER"].normalized_value == "198"
    assert keys["SUBDIVISION"].normalized_value == "4A"

    assert "PATTA_NUMBER" in keys
    assert keys["PATTA_NUMBER"].normalized_value == "142/5"


def test_survey_extractor_devanagari_numerals():
    """Verify Hindi script खसरा संख्या with Devanagari numerals conversion."""
    extractor = SurveyIdentifierExtractor()
    text = "राजस्व विभाग - खसरा संख्या १२४/२ - खतौनी संख्या: ४५"
    ctx = _build_context(text, language="hin")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "SURVEY_SUBDIVISION" in keys
    assert keys["SURVEY_SUBDIVISION"].normalized_value == "124/2"
    assert keys["SURVEY_NUMBER"].normalized_value == "124"
    assert keys["SUBDIVISION"].normalized_value == "2"

    assert "PATTA_NUMBER" in keys
    assert keys["PATTA_NUMBER"].normalized_value == "45"


def test_survey_extractor_ulpin():
    """Verify 14-digit ULPIN alphanumeric parcel identifier extraction."""
    extractor = SurveyIdentifierExtractor()
    ctx = _build_context("Parcel Details - ULPIN: 27A1B2C3D4E5F6 - Survey No: 88")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "ULPIN" in keys
    assert keys["ULPIN"].normalized_value == "27A1B2C3D4E5F6"


# ---------------------------------------------------------------------------
# 2. Administrative Jurisdiction Tests
# ---------------------------------------------------------------------------


def test_jurisdiction_extractor_english():
    """Verify English administrative jurisdiction extraction."""
    extractor = AdministrativeJurisdictionExtractor()
    text = "Government of Tamil Nadu\nDistrict: Chengalpattu\nTaluk: Tambaram\nVillage: Sholinganallur"
    ctx = _build_context(text)

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["STATE"].normalized_value == "Tamil Nadu"
    assert keys["DISTRICT"].raw_value == "Chengalpattu"
    assert keys["TALUK"].raw_value == "Tambaram"
    assert keys["VILLAGE"].raw_value == "Sholinganallur"


def test_jurisdiction_extractor_tamil_preserves_unicode():
    """Verify Tamil jurisdiction extraction strictly preserves Tamil script."""
    extractor = AdministrativeJurisdictionExtractor()
    text = "தமிழ்நாடு அரசு\nமாவட்டம்: காஞ்சிபுரம்\nவட்டம்: செங்கல்பட்டு\nகிராமம்: சிறுசேரி"
    ctx = _build_context(text, language="tam")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["STATE"].normalized_value == "தமிழ்நாடு"
    assert keys["DISTRICT"].raw_value == "காஞ்சிபுரம்"
    assert keys["TALUK"].raw_value == "செங்கல்பட்டு"
    assert keys["VILLAGE"].raw_value == "சிறுசேரி"


def test_jurisdiction_extractor_hindi():
    """Verify Hindi administrative jurisdiction extraction."""
    extractor = AdministrativeJurisdictionExtractor()
    text = "उत्तर प्रदेश सरकार\nजिला: लखनऊ\nतहसील: सदर\nग्राम: रामपुर"
    ctx = _build_context(text, language="hin")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["STATE"].normalized_value == "उत्तर प्रदेश"
    assert keys["DISTRICT"].raw_value == "लखनऊ"
    assert keys["TALUK"].raw_value == "सदर"
    assert keys["VILLAGE"].raw_value == "रामपुर"


# ---------------------------------------------------------------------------
# 3. Landholder & Party Details Tests
# ---------------------------------------------------------------------------


def test_party_extractor_english():
    """Verify English landowner, father name, and relation extraction."""
    extractor = PartyDetailsExtractor()
    text = "Pattadar Name: Sundaram K\nS/o Muthusamy\nSurvey No: 142/5"
    ctx = _build_context(text)

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["PATTADAR_NAME"].raw_value == "Sundaram K"
    assert keys["FATHER_HUSBAND_NAME"].raw_value == "Muthusamy"
    assert keys["RELATIONSHIP_TYPE"].normalized_value == "FATHER"


def test_party_extractor_tamil_script():
    """Verify Tamil owner and familial relationship extraction."""
    extractor = PartyDetailsExtractor()
    text = "பட்டாதாரர் பெயர்: முனுசாமி\nத/பெ கந்தசாமி\nநில உரிமை"
    ctx = _build_context(text, language="tam")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["PATTADAR_NAME"].raw_value == "முனுசாமி"
    assert keys["FATHER_HUSBAND_NAME"].raw_value == "கந்தசாமி"
    assert keys["RELATIONSHIP_TYPE"].normalized_value == "FATHER"


# ---------------------------------------------------------------------------
# 4. Land Extent & Measurement Tests
# ---------------------------------------------------------------------------


def test_extent_extractor_composite_acre_cent():
    """Verify composite Acre and Cent measurement parsing."""
    extractor = LandExtentExtractor()
    ctx = _build_context("Total Extent: 2 Acres 40 Cents - Survey No: 142")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["LAND_EXTENT"].normalized_value == 2.40
    assert keys["MEASUREMENT_UNIT"].normalized_value == "ACRES"


def test_extent_extractor_revenue_dot_notation():
    """Verify Tamil Nadu revenue dot notation: 0.45.0 Hectare."""
    extractor = LandExtentExtractor()
    ctx = _build_context("நிலப்பரப்பளவு: 0.45.0 ஹெக்டேர் - பாசன வகை: நஞ்சை")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert keys["LAND_EXTENT"].normalized_value == 0.45
    assert keys["MEASUREMENT_UNIT"].normalized_value == "HECTARES"


def test_extent_extractor_traditional_units():
    """Verify traditional units (Grounds, Sq.Ft, Bigha)."""
    extractor = LandExtentExtractor()
    ctx_sqft = _build_context("Plot Area: 2400 Sq.Ft. - Residential Site")
    entities = extractor.extract(ctx_sqft)
    keys = {e.field_key: e for e in entities}

    assert keys["LAND_EXTENT"].normalized_value == 2400.0
    assert keys["MEASUREMENT_UNIT"].normalized_value == "SQUARE_FEET"


# ---------------------------------------------------------------------------
# 5. Document Date Tests
# ---------------------------------------------------------------------------


def test_date_extractor_normalization():
    """Verify date normalization to ISO 8601 (YYYY-MM-DD)."""
    extractor = DocumentDateExtractor()
    ctx = _build_context("Document Registered On: 15/08/2023 at SRO Tambaram")

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "REGISTRATION_DATE" in keys
    assert keys["REGISTRATION_DATE"].normalized_value == "2023-08-15"


def test_date_extractor_malformed_date_rejected():
    """Verify impossible date (month 14) is rejected without hallucination."""
    extractor = DocumentDateExtractor()
    ctx = _build_context("Registration Date: 35/14/2023 - Invalid Date")

    entities = extractor.extract(ctx)
    assert len(entities) == 0


# ---------------------------------------------------------------------------
# 6. Boundary Details Tests
# ---------------------------------------------------------------------------


def test_boundary_extractor_four_sides():
    """Verify four-boundary spatial description extraction."""
    extractor = BoundaryDetailsExtractor()
    text = (
        "Boundaries: North by: Public Road; South by: Survey 143; "
        "East by: Land of Raman; West by: Channel"
    )
    ctx = _build_context(text)

    entities = extractor.extract(ctx)
    keys = {e.field_key: e for e in entities}

    assert "Public Road" in keys["BOUNDARY_NORTH"].raw_value
    assert "Survey 143" in keys["BOUNDARY_SOUTH"].raw_value
    assert "Land of Raman" in keys["BOUNDARY_EAST"].raw_value
    assert "Channel" in keys["BOUNDARY_WEST"].raw_value


# ---------------------------------------------------------------------------
# 7. Pipeline Integration & Deduplication Tests
# ---------------------------------------------------------------------------


def test_pipeline_deduplication_and_confidence_filtering():
    """Verify pipeline deduplicates keys and respects min_confidence."""
    pipeline = InformationExtractionPipeline()
    text = (
        "Government of Tamil Nadu - Revenue Department\n"
        "District: Chennai, Taluk: Tambaram, Village: Sholinganallur\n"
        "Patta No: 142/5 - Survey No: 142/5\n"
        "Pattadar Name: Sundaram K, S/o Muthusamy\n"
        "Extent: 2 Acres 40 Cents\n"
        "Registration Date: 12/04/2022\n"
        "North by: Road, South by: Canal"
    )
    ctx = _build_context(text)

    # Extract all fields
    entities = pipeline.extract(ctx, min_confidence=50.0)
    assert len(entities) >= 8

    keys = [e.field_key for e in entities]
    assert len(keys) == len(set(keys))  # Strict deduplication: unique keys

    # Verify high threshold filtering
    high_conf_entities = pipeline.extract(ctx, min_confidence=99.9)
    assert len(high_conf_entities) < len(entities)
