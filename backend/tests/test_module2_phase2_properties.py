"""
LandGov AI — Module 2 Phase 2 Property Identity Normalization & Registration Tests.

Comprehensive test suite verifying:
1. SurveyIdentifierNormalizer: leading zeros, separators, state-specific patterns (TN, UP Khasra, MH Gat, KA),
   composite ID format, and raw value preservation.
2. LGDGeoHierarchyValidator: State -> District -> Taluk -> Village validation, mismatch detection,
   unlisted village fallback (PROVISIONAL_UNVALIDATED_LGD), and code formatting.
3. PropertyRepository: CRUD, unique composite normalized parcel ID, idempotent creation,
   indexed geographic lookup, alias attachment, and alias lookup.
4. PropertyResolutionService: parcel registration, idempotent re-registration,
   exact matching, alias matching, parent parcel matching, sibling subdivision matching,
   and strict ambiguity detection to prevent silent false merges.
5. Properties REST API: RBAC authorization (VIEWER vs OFFICER vs ADMIN),
   201 creation, 200 listing/detail, 400 bad request, 404 not found, and /resolve.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.1, 4.2)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.1)
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 2)
"""

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.module2.property import Property
from app.models.user import User
from app.repositories.property_repo import PropertyRepository
from app.repositories.user_repo import UserRepository
from app.services.lgd_validator import LGDGeoHierarchyValidator
from app.services.property_resolution_service import PropertyResolutionService
from app.services.survey_normalizer import SurveyIdentifierNormalizer


# ==============================================================================
# 1. SurveyIdentifierNormalizer Unit Tests
# ==============================================================================


class TestSurveyIdentifierNormalizer:
    """Verifies parsing, leading zero removal, separators, and state-specific patterns."""

    def test_strip_leading_zeros(self):
        """Strip leading zeros from numeric and alphanumeric components."""
        assert SurveyIdentifierNormalizer.strip_leading_zeros("0142") == "142"
        assert SurveyIdentifierNormalizer.strip_leading_zeros("007") == "7"
        assert SurveyIdentifierNormalizer.strip_leading_zeros("0") == "0"
        assert SurveyIdentifierNormalizer.strip_leading_zeros("01A") == "1A"
        assert SurveyIdentifierNormalizer.strip_leading_zeros("002B3") == "2B3"
        assert SurveyIdentifierNormalizer.strip_leading_zeros("A") == "A"

    def test_tamil_nadu_conventions(self):
        """Handle Tamil Nadu survey numbers with slashes, hyphens, and alphanumeric subdivisions."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="S.No 0142 / 1 - A",
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
        )
        assert result.raw_survey_number == "S.No 0142 / 1 - A"
        assert result.normalized_survey_number == "142"
        assert result.normalized_subdivision_number == "1A"
        assert result.composite_parcel_id == "IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:1A"
        assert result.regional_format_detected == "TAMIL_NADU"

    def test_tamil_nadu_alphanumeric_subdivision(self):
        """Handle complex sub-parcel subdivisions like 1B2."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="F.S.No. 089/01B2",
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
        )
        assert result.normalized_survey_number == "89"
        assert result.normalized_subdivision_number == "1B2"
        assert result.composite_parcel_id == "IN-TN:TIRUVALLUR:POONAMALLEE:629123:89:1B2"

    def test_northern_khasra_conventions(self):
        """Handle Uttar Pradesh / Northern Khasra numbers with fractional and min indicators."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="Khasra No. 045/2 Min",
            state_code="IN-UP",
            district_name="Lucknow",
            taluk_name="Bakshi Ka Talab",
            village_code="134567",
        )
        assert result.normalized_survey_number == "45"
        assert result.normalized_subdivision_number == "2 MIN"
        assert result.composite_parcel_id == "IN-UP:LUCKNOW:BAKSHI KA TALAB:134567:45:2 MIN"
        assert result.regional_format_detected == "NORTH_KHASRA"

    def test_maharashtra_gat_conventions(self):
        """Handle Maharashtra Gat and Hissa numbering."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="Gat No. 0214 / Hissa 03",
            state_code="IN-MH",
            district_name="Pune",
            taluk_name="Haveli",
            village_code="543210",
        )
        assert result.normalized_survey_number == "214"
        assert result.normalized_subdivision_number == "3"
        assert result.composite_parcel_id == "IN-MH:PUNE:HAVELI:543210:214:3"
        assert result.regional_format_detected == "MAHARASHTRA_GAT"

    def test_karnataka_hissa_conventions(self):
        """Handle Karnataka survey and pot hissa notation."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="Sy. No. 055",
            raw_subdivision_number="Pot Hissa 02",
            state_code="IN-KA",
            district_name="Bengaluru Urban",
            taluk_name="Bangalore North",
            village_code="654321",
        )
        assert result.normalized_survey_number == "55"
        assert result.normalized_subdivision_number == "2"
        assert result.composite_parcel_id == "IN-KA:BENGALURU URBAN:BANGALORE NORTH:654321:55:2"
        assert result.regional_format_detected == "KARNATAKA"

    def test_unsubdivided_survey(self):
        """When parcel is un-subdivided, composite ID uses '0' and subdivision is None."""
        result = SurveyIdentifierNormalizer.normalize(
            raw_survey_number="007",
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
        )
        assert result.normalized_survey_number == "7"
        assert result.normalized_subdivision_number is None
        assert result.composite_parcel_id == "IN-TN:TIRUVALLUR:POONAMALLEE:629123:7:0"

    def test_empty_survey_raises_error(self):
        """Empty or prefix-only survey input must raise ValueError."""
        with pytest.raises(ValueError, match="cannot be empty"):
            SurveyIdentifierNormalizer.normalize("")

        with pytest.raises(ValueError, match="cannot be empty"):
            SurveyIdentifierNormalizer.normalize("   ")

        with pytest.raises(ValueError, match="prefix"):
            SurveyIdentifierNormalizer.normalize("S.No. : ")


# ==============================================================================
# 2. LGDGeoHierarchyValidator Unit Tests
# ==============================================================================


class TestLGDGeoHierarchyValidator:
    """Verifies State -> District -> Taluk -> Village hierarchy validation and fallbacks."""

    @pytest.fixture
    def validator(self):
        return LGDGeoHierarchyValidator()

    def test_valid_hierarchy(self, validator):
        """Fully matching administrative hierarchy returns VALIDATED and LGD codes."""
        result = validator.validate_hierarchy(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
        )
        assert result.is_valid is True
        assert result.status == "VALIDATED"
        assert result.matched_state == "IN-TN"
        assert result.matched_district == "Tiruvallur"
        assert result.matched_taluk == "Poonamallee"
        assert result.matched_village_code == "629123"
        assert result.district_lgd_code == "586"
        assert result.taluk_lgd_code == "05721"
        assert result.village_lgd_code == "629123"

    def test_state_district_mismatch(self, validator):
        """District belonging to another state must be flagged as HIERARCHY_MISMATCH."""
        result = validator.validate_hierarchy(
            state_code="IN-TN",
            district_name="Lucknow",  # Belongs to IN-UP
            taluk_name="Bakshi Ka Talab",
            village_code="134567",
        )
        assert result.is_valid is False
        assert result.status == "HIERARCHY_MISMATCH"
        assert any("belongs to state 'IN-UP'" in w for w in result.warnings)

    def test_district_taluk_mismatch(self, validator):
        """Taluk belonging to another district in same state must be flagged as HIERARCHY_MISMATCH."""
        result = validator.validate_hierarchy(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Egmore",  # Belongs to Chennai district
            village_code="631001",
        )
        assert result.is_valid is False
        assert result.status == "HIERARCHY_MISMATCH"
        assert any("belongs to district 'CHENNAI'" in w for w in result.warnings)

    def test_unlisted_village_provisional_fallback(self, validator):
        """Unlisted village within valid taluk/district admits parcel with PROVISIONAL status."""
        result = validator.validate_hierarchy(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="999999",
            village_name="New Cadastral Unit",
        )
        assert result.is_valid is True
        assert result.status == "PROVISIONAL_UNVALIDATED_LGD"
        assert result.district_lgd_code == "586"
        assert any("provisional hierarchy status" in w for w in result.warnings)

    def test_invalid_state_code_format(self, validator):
        """Malformed state codes must be rejected."""
        result = validator.validate_hierarchy(
            state_code="INVALID_STATE",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
        )
        assert result.is_valid is False
        assert result.status == "INVALID_STATE"

    def test_short_state_code_normalized(self, validator):
        """Short state code (e.g. 'TN') is normalized to 'IN-TN'."""
        result = validator.validate_hierarchy(
            state_code="TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
        )
        assert result.is_valid is True
        assert result.matched_state == "IN-TN"


# ==============================================================================
# 3. PropertyRepository & Service Database Integration Tests
# ==============================================================================


@pytest.mark.asyncio
class TestPropertyRepositoryAndService:
    """Verifies CRUD, unique composite keys, aliases, and resolution service in database."""

    async def test_property_creation_and_query(self, db_session):
        """Test standard property creation, retrieval by UUID and normalized_parcel_id."""
        repo = PropertyRepository(db_session)

        prop = Property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number="142",
            subdivision_number="1A",
            normalized_parcel_id=f"IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:1A-{uuid.uuid4().hex[:6]}",
            total_extent_sq_meters=Decimal("4046.8600"),
            current_land_use="AGRICULTURAL",
        )
        created = await repo.create(prop)
        assert created.id is not None

        # Fetch by ID
        fetched = await repo.get_by_id(created.id)
        assert fetched is not None
        assert fetched.normalized_parcel_id == prop.normalized_parcel_id
        assert fetched.survey_number == "142"

        # Fetch by normalized ID
        by_norm = await repo.get_by_normalized_id(prop.normalized_parcel_id)
        assert by_norm is not None
        assert by_norm.id == created.id

    async def test_alias_management(self, db_session):
        """Test adding historical resurvey and old survey aliases to a property."""
        repo = PropertyRepository(db_session)

        prop = Property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number="142",
            subdivision_number="1A",
            normalized_parcel_id=f"IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:1A-{uuid.uuid4().hex[:6]}",
        )
        await repo.create(prop)

        # Attach alias
        alias = await repo.add_identifier_alias(
            property_id=prop.id,
            identifier_type="OLD_SURVEY_NO",
            identifier_value="120",
            effective_to_year=1985,
            notes="Renumbered to 142 during 1985 UDR Resurvey",
        )
        assert alias.id is not None
        assert alias.identifier_value == "120"

        # Retrieve aliases
        aliases = await repo.get_aliases(prop.id)
        assert len(aliases) == 1
        assert aliases[0].identifier_type == "OLD_SURVEY_NO"

        # Search by alias
        matched_props = await repo.find_by_alias(identifier_value="120", identifier_type="OLD_SURVEY_NO")
        assert any(p.id == prop.id for p in matched_props)

    async def test_idempotent_property_registration(self, db_session):
        """Registering the same parcel twice returns the existing record idempotently."""
        repo = PropertyRepository(db_session)
        service = PropertyResolutionService(repository=repo)

        unique_survey = f"99{uuid.uuid4().hex[:4]}"

        # First registration
        prop1, is_new1, lgd1 = await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=unique_survey,
            subdivision_number="1A",
            total_extent_sq_meters=Decimal("5000.00"),
        )
        assert is_new1 is True
        assert prop1.id is not None

        # Second registration with exact same parcel
        prop2, is_new2, lgd2 = await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=unique_survey,
            subdivision_number="1A",
            total_extent_sq_meters=Decimal("5000.00"),
        )
        assert is_new2 is False
        assert prop2.id == prop1.id

    async def test_property_resolution_matrix(self, db_session):
        """Test multi-strategy resolution: exact match, alias match, parent match, and ambiguity."""
        repo = PropertyRepository(db_session)
        service = PropertyResolutionService(repository=repo)

        base_survey = f"88{uuid.uuid4().hex[:4]}"

        # 1. Register parent parcel: Survey 88xx un-subdivided
        parent_prop, _, _ = await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=base_survey,
            subdivision_number=None,
        )

        # 2. Register subdivision 88xx/1A with historical alias 'OLD-88'
        child_prop, _, _ = await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=base_survey,
            subdivision_number="1A",
            parent_property_id=parent_prop.id,
        )
        await repo.add_identifier_alias(
            property_id=child_prop.id,
            identifier_type="OLD_SURVEY_NO",
            identifier_value=f"OLD-{base_survey}",
        )

        # Strategy A: Exact Match (1.00)
        res_exact = await service.resolve_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            survey_number=f"S.No. {base_survey}",
            subdivision_number="1-A",
        )
        assert res_exact.resolved is True
        assert res_exact.primary_match is not None
        assert res_exact.primary_match.match_type == "EXACT_MATCH"
        assert res_exact.primary_match.confidence_score == 1.0
        assert res_exact.primary_match.property_id == child_prop.id

        # Strategy B: Alias Match (0.95)
        res_alias = await service.resolve_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            survey_number="NON_EXISTENT",
            alias_value=f"OLD-{base_survey}",
            alias_type="OLD_SURVEY_NO",
        )
        assert res_alias.resolved is True
        assert res_alias.primary_match is not None
        assert res_alias.primary_match.match_type == "ALIAS_MATCH"
        assert res_alias.primary_match.confidence_score == 0.95
        assert res_alias.primary_match.property_id == child_prop.id

        # Strategy C: Parent Parcel Match (0.75)
        # Search for subdivision 1B (which doesn't exist yet) -> should find parent parcel
        res_parent = await service.resolve_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            survey_number=base_survey,
            subdivision_number="1B",
        )
        assert len(res_parent.candidates) > 0
        parent_candidate = [c for c in res_parent.candidates if c.match_type == "PARENT_PARCEL_MATCH"]
        assert len(parent_candidate) == 1
        assert parent_candidate[0].property_id == parent_prop.id
        assert parent_candidate[0].confidence_score == 0.75

    async def test_ambiguity_detection_prevents_silent_merge(self, db_session):
        """When multiple competing sibling candidates exist without exact match, ambiguity is flagged."""
        repo = PropertyRepository(db_session)
        service = PropertyResolutionService(repository=repo)

        base_survey = f"77{uuid.uuid4().hex[:4]}"

        # Create two subdivisions without base un-subdivided parcel
        await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=base_survey,
            subdivision_number="1A",
        )
        await service.register_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            village_name="Perumalpattu",
            survey_number=base_survey,
            subdivision_number="1B",
        )

        # Search for generic survey without subdivision
        res = await service.resolve_property(
            state_code="IN-TN",
            district_name="Tiruvallur",
            taluk_name="Poonamallee",
            village_code="629123",
            survey_number=base_survey,
        )
        assert res.ambiguity_detected is True
        assert len(res.candidates) >= 2
        assert "Ambiguity detected" in res.resolution_notes
        assert "Automated silent merge prevented" in res.resolution_notes


# ==============================================================================
# 4. REST API & RBAC Integration Tests
# ==============================================================================


@pytest_asyncio.fixture
async def api_env(db_session):
    """Fixture providing async HTTP client and configured test users."""
    user_repo = UserRepository(db_session)

    officer = await user_repo.create(
        User(
            username=f"officer_{uuid.uuid4().hex[:6]}",
            email="officer@landgov.internal",
            hashed_password=hash_password("OfficerPass123!"),
            full_name="Revenue Officer Test",
            role="OFFICER",
            is_active=True,
        )
    )

    viewer = await user_repo.create(
        User(
            username=f"viewer_{uuid.uuid4().hex[:6]}",
            email="viewer@landgov.internal",
            hashed_password=hash_password("ViewerPass123!"),
            full_name="Viewer User Test",
            role="VIEWER",
            is_active=True,
        )
    )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "officer": officer,
            "viewer": viewer,
            "db_session": db_session,
        }

    app.dependency_overrides.clear()


def make_auth_header(user: User) -> dict:
    """Generate authorization header with cryptographically signed access token."""
    token = create_access_token({"sub": str(user.id), "username": user.username, "role": user.role})
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
class TestPropertiesAPI:
    """Verifies REST endpoints and RBAC enforcement on /api/v1/properties."""

    async def test_register_property_officer_success(self, api_env):
        """OFFICER can successfully register and normalize a parcel."""
        client: AsyncClient = api_env["client"]
        officer = api_env["officer"]

        survey = f"142{uuid.uuid4().hex[:4]}"
        payload = {
            "state_code": "IN-TN",
            "district_name": "Tiruvallur",
            "taluk_name": "Poonamallee",
            "village_code": "629123",
            "village_name": "Perumalpattu",
            "survey_number": f"S.No. {survey} / 1 - A",
            "subdivision_number": None,
            "total_extent_sq_meters": 4046.86,
            "current_land_use": "AGRICULTURAL",
        }

        response = await client.post(
            "/api/v1/properties/",
            json=payload,
            headers=make_auth_header(officer),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["survey_number"] == survey.upper()
        assert data["subdivision_number"] == "1A"
        assert data["normalized_parcel_id"] == f"IN-TN:TIRUVALLUR:POONAMALLEE:629123:{survey.upper()}:1A"

    async def test_register_property_viewer_forbidden(self, api_env):
        """VIEWER cannot register parcels (HTTP 403 Forbidden)."""
        client: AsyncClient = api_env["client"]
        viewer = api_env["viewer"]

        payload = {
            "state_code": "IN-TN",
            "district_name": "Tiruvallur",
            "taluk_name": "Poonamallee",
            "village_code": "629123",
            "village_name": "Perumalpattu",
            "survey_number": "142",
        }

        response = await client.post(
            "/api/v1/properties/",
            json=payload,
            headers=make_auth_header(viewer),
        )
        assert response.status_code == 403

    async def test_register_property_lgd_mismatch_bad_request(self, api_env):
        """State/district mismatch triggers HTTP 400 Bad Request."""
        client: AsyncClient = api_env["client"]
        officer = api_env["officer"]

        payload = {
            "state_code": "IN-TN",
            "district_name": "Lucknow",  # Mismatched! Belongs to UP
            "taluk_name": "Bakshi Ka Talab",
            "village_code": "134567",
            "village_name": "Chandpur",
            "survey_number": "45",
        }

        response = await client.post(
            "/api/v1/properties/",
            json=payload,
            headers=make_auth_header(officer),
        )
        assert response.status_code == 400
        error_msg = response.json().get("error", {}).get("message", "") or response.json().get("detail", "")
        assert "Geographic hierarchy validation error" in error_msg

    async def test_list_and_get_properties_as_viewer(self, api_env):
        """VIEWER can list and view property parcels."""
        client: AsyncClient = api_env["client"]
        viewer = api_env["viewer"]

        # List properties
        list_resp = await client.get(
            "/api/v1/properties/",
            headers=make_auth_header(viewer),
        )
        assert list_resp.status_code == 200
        data = list_resp.json()
        assert "items" in data
        assert "total" in data

        # Non-existent property returns 404
        bad_id = uuid.uuid4()
        not_found_resp = await client.get(
            f"/api/v1/properties/{bad_id}",
            headers=make_auth_header(viewer),
        )
        assert not_found_resp.status_code == 404

    async def test_alias_creation_and_retrieval(self, api_env):
        """OFFICER can add alias identifier, VIEWER can read aliases."""
        client: AsyncClient = api_env["client"]
        officer = api_env["officer"]
        viewer = api_env["viewer"]

        # 1. Create property
        survey = f"143{uuid.uuid4().hex[:4]}"
        prop_resp = await client.post(
            "/api/v1/properties/",
            json={
                "state_code": "IN-TN",
                "district_name": "Tiruvallur",
                "taluk_name": "Poonamallee",
                "village_code": "629123",
                "village_name": "Perumalpattu",
                "survey_number": survey,
            },
            headers=make_auth_header(officer),
        )
        assert prop_resp.status_code == 201
        prop_id = prop_resp.json()["id"]

        # 2. Add alias as OFFICER
        alias_resp = await client.post(
            f"/api/v1/properties/{prop_id}/aliases",
            json={
                "identifier_type": "OLD_SURVEY_NO",
                "identifier_value": "120",
                "effective_to_year": 1985,
                "notes": "UDR Resurvey renumbering",
            },
            headers=make_auth_header(officer),
        )
        assert alias_resp.status_code == 201
        assert alias_resp.json()["identifier_value"] == "120"

        # 3. Add alias as VIEWER -> 403 Forbidden
        forbidden_resp = await client.post(
            f"/api/v1/properties/{prop_id}/aliases",
            json={
                "identifier_type": "KHASRA_NO",
                "identifier_value": "999",
            },
            headers=make_auth_header(viewer),
        )
        assert forbidden_resp.status_code == 403

        # 4. Read aliases as VIEWER -> 200 OK
        get_alias_resp = await client.get(
            f"/api/v1/properties/{prop_id}/aliases",
            headers=make_auth_header(viewer),
        )
        assert get_alias_resp.status_code == 200
        aliases = get_alias_resp.json()
        assert len(aliases) == 1
        assert aliases[0]["identifier_type"] == "OLD_SURVEY_NO"

    async def test_resolve_property_endpoint(self, api_env):
        """Test POST /api/v1/properties/resolve endpoint."""
        client: AsyncClient = api_env["client"]
        officer = api_env["officer"]

        survey = f"144{uuid.uuid4().hex[:4]}"

        # 1. Register parcel
        await client.post(
            "/api/v1/properties/",
            json={
                "state_code": "IN-TN",
                "district_name": "Tiruvallur",
                "taluk_name": "Poonamallee",
                "village_code": "629123",
                "village_name": "Perumalpattu",
                "survey_number": f"{survey}/1A",
            },
            headers=make_auth_header(officer),
        )

        # 2. Resolve parcel
        resolve_resp = await client.post(
            "/api/v1/properties/resolve",
            json={
                "state_code": "IN-TN",
                "district_name": "Tiruvallur",
                "taluk_name": "Poonamallee",
                "village_code": "629123",
                "survey_number": f"S.No. {survey} / 1 - A",
            },
            headers=make_auth_header(officer),
        )
        assert resolve_resp.status_code == 200
        res_data = resolve_resp.json()
        assert res_data["resolved"] is True
        assert res_data["primary_match"] is not None
        assert res_data["primary_match"]["match_type"] == "EXACT_MATCH"
        assert res_data["primary_match"]["confidence_score"] == 1.0
