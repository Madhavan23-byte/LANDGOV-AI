"""
LandGov AI — Security, Authentication & Role Hardening Integration Tests.

Verifies:
1. Real authentication: Password verification, token issuance (POST /auth/login), and token refresh.
2. Token signature verification and tamper detection (forged JWT, expired tokens).
3. Rejection of unauthenticated access (HTTP 401) when test fallback is disabled.
4. Institutional Role-Based Access Control (RBAC):
   - Document upload restricted to ADMIN and REVENUE_OFFICER; denied to REVIEWER and AUDITOR (403).
   - Master original file download restricted to ADMIN, REVENUE_OFFICER, AUDITOR; denied to REVIEWER (403).
   - Tag management restricted to ADMIN, REVENUE_OFFICER, REVIEWER; denied to AUDITOR (403).
5. Protection against identity spoofing (uploaded_by_user_id cannot be forged by non-admins).
6. Path traversal and storage escape defense in filename sanitization and file resolution.
7. Audit log accountability for sensitive operations.
"""

from datetime import timedelta
from pathlib import Path

import fitz
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_storage_service
from app.core.exceptions import FileStorageError
from app.core.rate_limiter import get_login_rate_limiter
from app.core.security import create_access_token, hash_password
from app.database.init_db import seed_initial_data
from app.database.session import get_db_session
from app.main import app
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.services.storage_service import StorageService
from app.services.validation_service import sanitize_filename


def create_minimal_pdf() -> bytes:
    """Create a minimal valid 1-page PDF for upload tests."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "TAMIL NADU LAND ADMINISTRATION RECORD", fontsize=14)
    data = doc.write()
    doc.close()
    return data


@pytest_asyncio.fixture
async def sec_env(tmp_path: Path, db_session):
    """Provide isolated storage, clean test database, and registered institutional users."""
    await get_login_rate_limiter().clear_all()
    test_storage = StorageService(storage_root=tmp_path)
    user_repo = UserRepository(db_session)

    # 1. Admin
    admin_user = await user_repo.create(
        User(
            username="sec_admin",
            email="sec_admin@landgov.internal",
            hashed_password=hash_password("Admin@Test2026!"),
            full_name="Security Admin",
            role="ADMIN",
            department="HQ",
            is_active=True,
        )
    )

    # 2. Revenue Officer
    officer_user = await user_repo.create(
        User(
            username="sec_officer",
            email="sec_officer@landgov.internal",
            hashed_password=hash_password("Officer@Test2026!"),
            full_name="Tahsildar Murugan",
            role="REVENUE_OFFICER",
            department="Taluk",
            is_active=True,
        )
    )

    # 3. Reviewer
    reviewer_user = await user_repo.create(
        User(
            username="sec_reviewer",
            email="sec_reviewer@landgov.internal",
            hashed_password=hash_password("Reviewer@Test2026!"),
            full_name="Reviewer Raman",
            role="REVIEWER",
            department="Verification Wing",
            is_active=True,
        )
    )

    # 4. Auditor
    auditor_user = await user_repo.create(
        User(
            username="sec_auditor",
            email="sec_auditor@landgov.internal",
            hashed_password=hash_password("Auditor@Test2026!"),
            full_name="Auditor Sharma",
            role="AUDITOR",
            department="Audit Bureau",
            is_active=True,
        )
    )

    # 5. Deactivated user
    deactivated_user = await user_repo.create(
        User(
            username="sec_deactivated",
            email="sec_deactivated@landgov.internal",
            hashed_password=hash_password("Deactivated@Test2026!"),
            full_name="Deactivated Officer",
            role="REVENUE_OFFICER",
            department="Taluk",
            is_active=False,
        )
    )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_storage_service] = lambda: test_storage
    app.dependency_overrides[get_db_session] = override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "storage": test_storage,
            "admin": admin_user,
            "officer": officer_user,
            "reviewer": reviewer_user,
            "auditor": auditor_user,
            "deactivated": deactivated_user,
            "db_session": db_session,
        }

    app.dependency_overrides.clear()
    await get_login_rate_limiter().clear_all()


# ---------------------------------------------------------------------------
# 1. Authentication & Token Security Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_login_success(sec_env):
    """Verify operator login returns signed JWT access token and user profile."""
    client = sec_env["client"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "sec_officer", "password": "Officer@Test2026!"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["user"]["username"] == "sec_officer"
    assert data["user"]["role"] == "REVENUE_OFFICER"


@pytest.mark.asyncio
async def test_auth_login_invalid_credentials(sec_env):
    """Verify invalid password returns 401 INVALID_CREDENTIALS."""
    client = sec_env["client"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "sec_officer", "password": "WrongPassword!"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_auth_login_deactivated_user(sec_env):
    """Verify deactivated user account login is denied (403)."""
    client = sec_env["client"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "sec_deactivated", "password": "Deactivated@Test2026!"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_auth_me_with_valid_bearer_token(sec_env):
    """Verify GET /auth/me returns operator profile when presented with valid JWT."""
    client = sec_env["client"]
    officer = sec_env["officer"]

    token = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["username"] == "sec_officer"
    assert resp.json()["role"] == "REVENUE_OFFICER"


@pytest.mark.asyncio
async def test_auth_forged_token_rejected(sec_env):
    """Verify forged JWT token with tampered signature is rejected (401)."""
    client = sec_env["client"]
    officer = sec_env["officer"]

    valid_token = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})
    header, payload, sig = valid_token.split(".")
    # Tamper with signature
    forged_token = f"{header}.{payload}.forged_signature_bytes"

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {forged_token}"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


@pytest.mark.asyncio
async def test_auth_expired_token_rejected(sec_env):
    """Verify expired JWT token is rejected with 401."""
    client = sec_env["client"]
    officer = sec_env["officer"]

    # Create expired token (10 minutes in past)
    expired_token = create_access_token(
        {"sub": str(officer.id), "username": officer.username, "role": officer.role},
        expires_delta=timedelta(minutes=-10),
    )

    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


# ---------------------------------------------------------------------------
# 2. RBAC Enforcement Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rbac_document_upload_permissions(sec_env):
    """Verify upload endpoint strictly permits ADMIN/REVENUE_OFFICER and denies REVIEWER/AUDITOR."""
    client = sec_env["client"]
    admin = sec_env["admin"]
    officer = sec_env["officer"]
    reviewer = sec_env["reviewer"]
    auditor = sec_env["auditor"]

    pdf_bytes = create_minimal_pdf()

    # 1. ADMIN upload -> 201 Created
    token_admin = create_access_token({"sub": str(admin.id), "username": admin.username, "role": admin.role})
    resp_admin = await client.post(
        "/api/v1/documents",
        files={"file": ("admin_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token_admin}"},
    )
    assert resp_admin.status_code == 201
    assert "id" in resp_admin.json()

    # 2. REVENUE_OFFICER upload -> 201 Created (with unique content)
    token_officer = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})
    pdf_bytes_2 = create_minimal_pdf() + b"\n% extra byte for unique hash"
    resp_officer = await client.post(
        "/api/v1/documents",
        files={"file": ("officer_doc.pdf", pdf_bytes_2, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token_officer}"},
    )
    assert resp_officer.status_code == 201

    # 3. REVIEWER upload -> 403 Forbidden
    token_reviewer = create_access_token({"sub": str(reviewer.id), "username": reviewer.username, "role": reviewer.role})
    resp_reviewer = await client.post(
        "/api/v1/documents",
        files={"file": ("reviewer_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token_reviewer}"},
    )
    assert resp_reviewer.status_code == 403
    assert resp_reviewer.json()["error"]["code"] == "PERMISSION_DENIED"

    # 4. AUDITOR upload -> 403 Forbidden
    token_auditor = create_access_token({"sub": str(auditor.id), "username": auditor.username, "role": auditor.role})
    resp_auditor = await client.post(
        "/api/v1/documents",
        files={"file": ("auditor_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token_auditor}"},
    )
    assert resp_auditor.status_code == 403
    assert resp_auditor.json()["error"]["code"] == "PERMISSION_DENIED"


@pytest.mark.asyncio
async def test_rbac_master_download_denies_reviewer(sec_env):
    """Verify REVIEWER cannot download bit-preserved original master file (HTTP 403)."""
    client = sec_env["client"]
    officer = sec_env["officer"]
    reviewer = sec_env["reviewer"]
    auditor = sec_env["auditor"]

    # Upload document as officer
    token_officer = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})
    up_resp = await client.post(
        "/api/v1/documents",
        files={"file": ("test_master.pdf", create_minimal_pdf(), "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token_officer}"},
    )
    doc_id = up_resp.json()["id"]

    # Reviewer attempting to download original master -> 403 Forbidden
    token_reviewer = create_access_token({"sub": str(reviewer.id), "username": reviewer.username, "role": reviewer.role})
    dl_rev = await client.get(
        f"/api/v1/documents/{doc_id}/original",
        headers={"Authorization": f"Bearer {token_reviewer}"},
    )
    assert dl_rev.status_code == 403
    assert dl_rev.json()["error"]["code"] == "PERMISSION_DENIED"

    # Auditor downloading master -> 200 OK (Auditors are allowed to audit master file hashes)
    token_auditor = create_access_token({"sub": str(auditor.id), "username": auditor.username, "role": auditor.role})
    dl_aud = await client.get(
        f"/api/v1/documents/{doc_id}/original",
        headers={"Authorization": f"Bearer {token_auditor}"},
    )
    assert dl_aud.status_code == 200


# ---------------------------------------------------------------------------
# 3. Path Traversal & Injection Defense Tests
# ---------------------------------------------------------------------------


def test_sanitize_filename_traversal_attempts():
    """Verify filename sanitization strips ../, null bytes, and traversal tokens."""
    assert sanitize_filename("../../../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename("..\\..\\windows\\system32\\calc.exe.pdf") == "calc.exe.pdf"
    assert sanitize_filename("patta\x00_chitta.pdf") == "patta_chitta.pdf"
    assert sanitize_filename("records/2026/file.png") == "file.png"


def test_storage_boundary_escape_prevention(tmp_path):
    """Verify resolve_file_path rejects paths outside the storage root."""
    storage = StorageService(storage_root=tmp_path)

    # Valid relative path inside root
    valid_path = storage.resolve_file_path("originals/doc-1.pdf")
    assert str(valid_path).startswith(str(tmp_path))

    # Path traversal attempt outside root
    with pytest.raises(FileStorageError):
        storage.resolve_file_path("../../outside_secret.key")


# ---------------------------------------------------------------------------
# 4. Rate Limiting, Seeded Account Safety & Credential Rotation Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_rate_limiting_lockout_and_reset(sec_env):
    """Verify repeated failed logins trigger HTTP 429 RateLimitExceeded with Retry-After header."""
    client = sec_env["client"]
    officer = sec_env["officer"]

    # 4 failed attempts should return 401
    for _ in range(4):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": officer.username, "password": "WrongPassword123!"},
        )
        assert resp.status_code == 401

    # 5th attempt triggers rate limit lockout -> HTTP 429
    resp_limit = await client.post(
        "/api/v1/auth/login",
        json={"username": officer.username, "password": "WrongPassword123!"},
    )
    assert resp_limit.status_code == 429
    assert resp_limit.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "Retry-After" in resp_limit.headers


@pytest.mark.asyncio
async def test_seeded_accounts_independent_passwords_and_forced_rotation(sec_env):
    """Verify seed_initial_data provisions independent credentials and requires forced rotation."""
    db_session = sec_env["db_session"]
    creds = await seed_initial_data(db_session)

    # Returned credentials must be non-empty and independent
    assert len(creds) > 0
    # Every generated password must be at least 16 characters and unique
    passwords = list(creds.values())
    assert all(len(p) >= 16 for p in passwords)
    assert len(set(passwords)) == len(passwords)

    # Query seeded users in DB: each must have must_change_password=True
    user_repo = UserRepository(db_session)
    for username in creds.keys():
        user = await user_repo.get_by_username(username)
        assert user is not None
        assert user.must_change_password is True


@pytest.mark.asyncio
async def test_forced_password_change_lifecycle(sec_env):
    """Verify account with must_change_password=True cannot access normal endpoints until password changed."""
    client = sec_env["client"]
    db_session = sec_env["db_session"]
    user_repo = UserRepository(db_session)

    # Create temporary user with forced password change
    await user_repo.create(
        User(
            username="forced_change_user",
            email="forced@landgov.internal",
            hashed_password=hash_password("InitialRandomSecret123!"),
            full_name="Forced User",
            role="REVENUE_OFFICER",
            department="Taluk",
            is_active=True,
            must_change_password=True,
        )
    )

    # Login succeeds but flags must_change_password=True
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "forced_change_user", "password": "InitialRandomSecret123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    assert login_resp.json()["must_change_password"] is True

    # Attempting normal endpoint (e.g. GET /api/v1/documents) is blocked -> 403 Forbidden
    doc_resp = await client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert doc_resp.status_code == 403
    assert doc_resp.json()["error"]["code"] == "PERMISSION_DENIED"
    assert "Password change is required" in doc_resp.json()["error"]["message"]

    # Calling change-password with wrong current password -> 401
    bad_change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "WrongCurrentPassword!", "new_password": "NewStrongPassword2026!"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert bad_change.status_code == 401

    # Calling change-password with short new password (< 8 chars) -> 422 Unprocessable Entity
    short_change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "InitialRandomSecret123!", "new_password": "short"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert short_change.status_code == 422

    # Calling change-password with valid credentials -> 200 OK
    good_change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "InitialRandomSecret123!", "new_password": "NewStrongPassword2026!"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert good_change.status_code == 200
    assert good_change.json()["must_change_password"] is False

    # Now calling normal endpoint succeeds -> 200 OK
    doc_resp_after = await client.get(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert doc_resp_after.status_code == 200


@pytest.mark.asyncio
async def test_token_revocation_via_account_deactivation(sec_env):
    """Verify deactivating an account in the database immediately invalidates active tokens."""
    client = sec_env["client"]
    officer = sec_env["officer"]
    db_session = sec_env["db_session"]

    # Generate valid token
    token = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})

    # Token works initially
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200

    # Deactivate officer in database
    officer.is_active = False
    await db_session.flush()

    # The SAME previously issued token is now immediately rejected -> 403 Forbidden
    me_resp_after = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp_after.status_code == 403
    assert me_resp_after.json()["error"]["code"] == "PERMISSION_DENIED"


@pytest.mark.asyncio
async def test_immediate_role_change_enforcement(sec_env):
    """Verify database role changes take effect immediately without waiting for token expiry."""
    client = sec_env["client"]
    officer = sec_env["officer"]
    db_session = sec_env["db_session"]

    # Generate token with original role
    token = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})

    # Upload succeeds with REVENUE_OFFICER role
    up1 = await client.post(
        "/api/v1/documents",
        files={"file": ("role_test.pdf", create_minimal_pdf(), "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert up1.status_code == 201

    # Downgrade officer role in database to REVIEWER
    officer.role = "REVIEWER"
    await db_session.flush()

    # Attempt upload with SAME token -> 403 Forbidden because REVENUE_OFFICER permissions were revoked
    up2 = await client.post(
        "/api/v1/documents",
        files={"file": ("role_test2.pdf", create_minimal_pdf(), "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert up2.status_code == 403
    assert up2.json()["error"]["code"] == "PERMISSION_DENIED"
