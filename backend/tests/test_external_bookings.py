# -*- coding: utf-8 -*-
"""
Tests for External Bookings feature:
- API Key management (GET, POST, DELETE /api/api-keys)
- External bookings endpoint (POST /api/v1/external-bookings)
- Online bookings management (GET, POST /api/online-bookings)
"""
import pytest
import requests
import os
import uuid

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")

# Test credentials
ADMIN_EMAIL = "admin@test.com"
ADMIN_PASSWORD = "admin123"

# Test booking already in DB (from review_request)
EXISTING_BOOKING_ID = "7cbe782b-6cc0-4755-a3aa-80e096c52050"
EXISTING_LOCALIZADOR = "#RES-TEST001"


@pytest.fixture(scope="module")
def auth_token():
    """Get JWT token for admin user."""
    resp = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": ADMIN_EMAIL,
        "password": ADMIN_PASSWORD
    })
    if resp.status_code != 200:
        pytest.skip(f"Auth failed: {resp.status_code} {resp.text}")
    data = resp.json()
    token = data.get("access_token") or data.get("token")
    if not token:
        pytest.skip("No token in auth response")
    return token


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.fixture(scope="module")
def created_api_key(auth_headers):
    """Create a test API key, clean up after tests."""
    key_name = f"TEST_WooCommerce_{uuid.uuid4().hex[:8]}"
    resp = requests.post(f"{BASE_URL}/api/api-keys", json={"name": key_name}, headers=auth_headers)
    assert resp.status_code == 200, f"Could not create API key: {resp.text}"
    data = resp.json()
    yield data  # provides raw_key, id, name, key_prefix

    # Teardown: revoke the key
    requests.delete(f"{BASE_URL}/api/api-keys/{data['id']}", headers=auth_headers)


# ─── API Key Management Tests ────────────────────────────────────────────────

class TestApiKeyManagement:
    """Tests for JWT-protected API key CRUD endpoints."""

    def test_list_api_keys_requires_jwt(self):
        """GET /api/api-keys without JWT should return 401 or 403."""
        resp = requests.get(f"{BASE_URL}/api/api-keys")
        assert resp.status_code in [401, 403], f"Expected 401/403, got {resp.status_code}"
        print(f"PASS: List API keys without auth → {resp.status_code}")

    def test_list_api_keys_with_jwt(self, auth_headers):
        """GET /api/api-keys returns list for authenticated user."""
        resp = requests.get(f"{BASE_URL}/api/api-keys", headers=auth_headers)
        assert resp.status_code == 200, f"Failed: {resp.status_code} {resp.text}"
        data = resp.json()
        assert isinstance(data, list), "Expected a list"
        print(f"PASS: List API keys → {len(data)} keys found")

    def test_create_api_key_returns_raw_key(self, auth_headers):
        """POST /api/api-keys creates key and returns raw_key once."""
        key_name = f"TEST_Shopify_{uuid.uuid4().hex[:6]}"
        resp = requests.post(f"{BASE_URL}/api/api-keys", json={"name": key_name}, headers=auth_headers)
        assert resp.status_code == 200, f"Failed: {resp.status_code} {resp.text}"
        data = resp.json()

        assert "raw_key" in data, "raw_key not in response"
        assert "id" in data
        assert "name" in data
        assert "key_prefix" in data
        assert data["name"] == key_name
        assert data["raw_key"].startswith("sk_live_"), f"raw_key format wrong: {data['raw_key'][:20]}"
        print(f"PASS: Created API key '{key_name}' → prefix: {data['key_prefix']}")

        # Cleanup
        requests.delete(f"{BASE_URL}/api/api-keys/{data['id']}", headers=auth_headers)

    def test_create_api_key_no_jwt(self):
        """POST /api/api-keys without JWT should return 401/403."""
        resp = requests.post(f"{BASE_URL}/api/api-keys", json={"name": "NoAuth Key"})
        assert resp.status_code in [401, 403], f"Expected 401/403, got {resp.status_code}"
        print(f"PASS: Create API key without auth → {resp.status_code}")

    def test_created_key_appears_in_list(self, auth_headers, created_api_key):
        """Verify created API key appears in list."""
        resp = requests.get(f"{BASE_URL}/api/api-keys", headers=auth_headers)
        assert resp.status_code == 200
        keys = resp.json()
        key_ids = [k["id"] for k in keys]
        assert created_api_key["id"] in key_ids, "Created key not found in list"
        # Verify raw_key is NOT in list response
        for k in keys:
            assert "raw_key" not in k, "raw_key should never be in list response"
            assert "key_hash" not in k, "key_hash should not be in list response"
        print(f"PASS: Created key in list, raw_key/hash not exposed")

    def test_revoke_api_key(self, auth_headers):
        """DELETE /api/api-keys/{id} revokes the key."""
        # Create a temp key
        temp_name = f"TEST_TempRevoke_{uuid.uuid4().hex[:6]}"
        create_resp = requests.post(f"{BASE_URL}/api/api-keys", json={"name": temp_name}, headers=auth_headers)
        assert create_resp.status_code == 200
        key_id = create_resp.json()["id"]

        # Revoke
        del_resp = requests.delete(f"{BASE_URL}/api/api-keys/{key_id}", headers=auth_headers)
        assert del_resp.status_code == 200
        data = del_resp.json()
        assert data.get("ok") is True

        # Verify it's no longer in list
        list_resp = requests.get(f"{BASE_URL}/api/api-keys", headers=auth_headers)
        active_ids = [k["id"] for k in list_resp.json()]
        assert key_id not in active_ids, "Revoked key still in active list"
        print(f"PASS: Revoked key {key_id} → gone from active list")


# ─── External Bookings API Tests ─────────────────────────────────────────────

class TestExternalBookingsAPI:
    """Tests for the public external bookings endpoint (Bearer API key)."""

    def test_external_booking_with_invalid_key_returns_401(self):
        """POST /api/v1/external-bookings with invalid key → 401."""
        payload = {
            "localizador": "#TEST-INVALID",
            "client_name": "Test User",
            "start_date": "2026-03-01",
            "end_date": "2026-03-03",
            "categories": ["Pack Esquí Adulto"]
        }
        resp = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json=payload,
            headers={"Authorization": "Bearer sk_live_INVALID_KEY_12345"}
        )
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"
        print(f"PASS: Invalid API key → 401")

    def test_external_booking_without_auth_returns_401(self):
        """POST /api/v1/external-bookings without auth → 401."""
        payload = {
            "localizador": "#TEST-NOAUTH",
            "client_name": "Test User",
            "start_date": "2026-03-01",
            "end_date": "2026-03-03",
            "categories": ["Pack Esquí Adulto"]
        }
        resp = requests.post(f"{BASE_URL}/api/v1/external-bookings", json=payload)
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"
        print(f"PASS: No auth header → 401")

    def test_external_booking_with_valid_key(self, auth_headers, created_api_key):
        """POST /api/v1/external-bookings with valid Bearer key creates online_pending booking."""
        raw_key = created_api_key["raw_key"]
        unique_localizador = f"#TEST-{uuid.uuid4().hex[:8].upper()}"

        payload = {
            "localizador": unique_localizador,
            "client_name": "TEST_Carlos García",
            "client_email": "test@ejemplo.com",
            "client_phone": "+34 600 000 001",
            "client_dni": "12345678X",
            "start_date": "2026-03-10",
            "end_date": "2026-03-12",
            "categories": ["Pack Esquí Adulto", "Casco Infantil"],
            "notes": "Talla 42, test booking"
        }
        resp = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json=payload,
            headers={"Authorization": f"Bearer {raw_key}"}
        )
        assert resp.status_code == 200, f"Failed: {resp.status_code} {resp.text}"
        data = resp.json()
        assert data.get("ok") is True
        assert data.get("status") == "online_pending"
        assert "booking_id" in data
        assert data.get("localizador") == unique_localizador
        print(f"PASS: Created external booking → {data['booking_id']}")

        # Store for cleanup
        TestExternalBookingsAPI._created_booking_id = data["booking_id"]

    def test_external_booking_duplicate_localizador_returns_409(self, auth_headers, created_api_key):
        """POST /api/v1/external-bookings with duplicate localizador → 409."""
        raw_key = created_api_key["raw_key"]
        unique_localizador = f"#TEST-DUP-{uuid.uuid4().hex[:6].upper()}"

        payload = {
            "localizador": unique_localizador,
            "client_name": "TEST_Dup User",
            "start_date": "2026-03-10",
            "end_date": "2026-03-12",
            "categories": ["Pack Esquí Adulto"]
        }
        # First booking - should succeed
        resp1 = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json=payload,
            headers={"Authorization": f"Bearer {raw_key}"}
        )
        assert resp1.status_code == 200, f"First booking failed: {resp1.text}"

        # Duplicate - should return 409
        resp2 = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json=payload,
            headers={"Authorization": f"Bearer {raw_key}"}
        )
        assert resp2.status_code == 409, f"Expected 409 for duplicate, got {resp2.status_code}"
        print(f"PASS: Duplicate localizador → 409")

        # Cleanup duplicate booking
        booking_id = resp1.json()["booking_id"]
        requests.post(f"{BASE_URL}/api/online-bookings/{booking_id}/cancel", json={}, headers=auth_headers)


# ─── Online Bookings Management Tests ────────────────────────────────────────

class TestOnlineBookingsManagement:
    """Tests for the JWT-protected online bookings management endpoints."""

    def test_list_online_bookings_requires_jwt(self):
        """GET /api/online-bookings without JWT → 401/403."""
        resp = requests.get(f"{BASE_URL}/api/online-bookings")
        assert resp.status_code in [401, 403], f"Expected 401/403, got {resp.status_code}"
        print(f"PASS: List online bookings without auth → {resp.status_code}")

    def test_list_online_bookings_returns_pending(self, auth_headers):
        """GET /api/online-bookings returns online_pending bookings."""
        resp = requests.get(f"{BASE_URL}/api/online-bookings", headers=auth_headers)
        assert resp.status_code == 200, f"Failed: {resp.status_code} {resp.text}"
        data = resp.json()
        assert isinstance(data, list), "Expected a list"
        # All returned bookings should be online_pending
        for b in data:
            assert b.get("status") == "online_pending", f"Unexpected status: {b.get('status')}"
        print(f"PASS: List online bookings → {len(data)} pending bookings")

    def test_list_bookings_contains_test_booking(self, auth_headers):
        """GET /api/online-bookings should include existing #RES-TEST001."""
        resp = requests.get(f"{BASE_URL}/api/online-bookings", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        localizadores = [b.get("localizador") for b in data]
        assert EXISTING_LOCALIZADOR in localizadores, \
            f"{EXISTING_LOCALIZADOR} not found in list: {localizadores}"
        print(f"PASS: Test booking {EXISTING_LOCALIZADOR} found in list")

    def test_search_by_name(self, auth_headers):
        """GET /api/online-bookings?search=Ana filters by client name."""
        resp = requests.get(
            f"{BASE_URL}/api/online-bookings",
            headers=auth_headers,
            params={"search": "Ana", "status": "online_pending"}
        )
        assert resp.status_code == 200, f"Failed: {resp.status_code}"
        data = resp.json()
        # Results should match "Ana" in client_name or localizador
        for b in data:
            matched = (
                "ana" in b.get("client_name", "").lower() or
                "ana" in b.get("localizador", "").lower() or
                "ana" in b.get("client_email", "").lower() or
                "ana" in b.get("client_dni", "").lower()
            )
            assert matched, f"Booking {b.get('localizador')} doesn't match 'Ana'"
        print(f"PASS: Search 'Ana' → {len(data)} results")

    def test_search_by_localizador(self, auth_headers):
        """GET /api/online-bookings?search=RES-TEST001 filters by localizador."""
        resp = requests.get(
            f"{BASE_URL}/api/online-bookings",
            headers=auth_headers,
            params={"search": "RES-TEST001", "status": "online_pending"}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1, "Expected at least 1 result for RES-TEST001 search"
        booking_ids = [b.get("localizador") for b in data]
        assert any("TEST001" in loc for loc in booking_ids), \
            f"#RES-TEST001 not in results: {booking_ids}"
        print(f"PASS: Search 'RES-TEST001' → {len(data)} results")

    def test_get_single_booking(self, auth_headers):
        """GET /api/online-bookings/{id} returns the booking."""
        resp = requests.get(
            f"{BASE_URL}/api/online-bookings/{EXISTING_BOOKING_ID}",
            headers=auth_headers
        )
        assert resp.status_code == 200, f"Failed: {resp.status_code} {resp.text}"
        data = resp.json()
        assert data.get("id") == EXISTING_BOOKING_ID
        assert data.get("localizador") == EXISTING_LOCALIZADOR
        assert data.get("status") == "online_pending"
        assert "_id" not in data, "MongoDB _id should not be in response"
        print(f"PASS: Single booking → {data['localizador']} status={data['status']}")

    def test_cancel_booking(self, auth_headers, created_api_key):
        """POST /api/online-bookings/{id}/cancel cancels a pending booking."""
        # Create a fresh booking to cancel
        raw_key = created_api_key["raw_key"]
        unique_loc = f"#TEST-CANCEL-{uuid.uuid4().hex[:6].upper()}"
        create_resp = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json={
                "localizador": unique_loc,
                "client_name": "TEST_Cancel User",
                "start_date": "2026-03-15",
                "end_date": "2026-03-16",
                "categories": ["Casco"]
            },
            headers={"Authorization": f"Bearer {raw_key}"}
        )
        assert create_resp.status_code == 200, f"Setup failed: {create_resp.text}"
        bid = create_resp.json()["booking_id"]

        # Cancel it
        cancel_resp = requests.post(
            f"{BASE_URL}/api/online-bookings/{bid}/cancel",
            json={},
            headers=auth_headers
        )
        assert cancel_resp.status_code == 200, f"Cancel failed: {cancel_resp.status_code} {cancel_resp.text}"
        assert cancel_resp.json().get("ok") is True

        # Verify it no longer appears in online_pending list
        list_resp = requests.get(
            f"{BASE_URL}/api/online-bookings",
            headers=auth_headers,
            params={"status": "online_pending"}
        )
        pending_ids = [b["id"] for b in list_resp.json()]
        assert bid not in pending_ids, "Cancelled booking still appears in pending list"
        print(f"PASS: Booking {bid} cancelled and removed from pending list")

    def test_cancel_already_cancelled_booking_returns_400(self, auth_headers, created_api_key):
        """POST /api/online-bookings/{id}/cancel on non-pending booking → 400."""
        # Create and cancel
        raw_key = created_api_key["raw_key"]
        unique_loc = f"#TEST-DOUBLE-CANCEL-{uuid.uuid4().hex[:4].upper()}"
        create_resp = requests.post(
            f"{BASE_URL}/api/v1/external-bookings",
            json={
                "localizador": unique_loc,
                "client_name": "TEST_Double Cancel",
                "start_date": "2026-03-15",
                "end_date": "2026-03-16",
                "categories": ["Casco"]
            },
            headers={"Authorization": f"Bearer {raw_key}"}
        )
        assert create_resp.status_code == 200
        bid = create_resp.json()["booking_id"]

        # Cancel once
        requests.post(f"{BASE_URL}/api/online-bookings/{bid}/cancel", json={}, headers=auth_headers)

        # Cancel again should return 400
        second_cancel = requests.post(
            f"{BASE_URL}/api/online-bookings/{bid}/cancel",
            json={},
            headers=auth_headers
        )
        assert second_cancel.status_code == 400, f"Expected 400, got {second_cancel.status_code}"
        print(f"PASS: Double cancel → 400")
