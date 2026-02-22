"""
Backend tests for:
- Super admin login (soporte@skiflowrental.com / admin123)
- Regular admin login (admin@test.com / admin123)
- Store listing (GET /api/stores)
- Store creation with admin_credentials in response (POST /api/stores)
- Refresh stores (re-GET /api/stores)
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

SUPER_ADMIN_EMAIL = "soporte@skiflowrental.com"
SUPER_ADMIN_PASS = "admin123"
REGULAR_ADMIN_EMAIL = "admin@test.com"
REGULAR_ADMIN_PASS = "admin123"


@pytest.fixture(scope="module")
def super_admin_token():
    resp = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": SUPER_ADMIN_EMAIL,
        "password": SUPER_ADMIN_PASS
    })
    assert resp.status_code == 200, f"Super admin login failed: {resp.text}"
    data = resp.json()
    assert "access_token" in data
    return data["access_token"]


@pytest.fixture(scope="module")
def super_admin_headers(super_admin_token):
    return {"Authorization": f"Bearer {super_admin_token}"}


class TestSuperAdminLogin:
    """Super admin authentication tests"""

    def test_super_admin_login_success(self):
        resp = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": SUPER_ADMIN_EMAIL,
            "password": SUPER_ADMIN_PASS
        })
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert "access_token" in data, "No access_token in response"
        assert "user" in data, "No user in response"
        assert data["user"]["role"] == "super_admin", f"Expected super_admin role, got {data['user']['role']}"

    def test_super_admin_me_endpoint(self, super_admin_headers):
        resp = requests.get(f"{BASE_URL}/api/auth/me", headers=super_admin_headers)
        assert resp.status_code == 200, f"GET /auth/me failed: {resp.text}"
        data = resp.json()
        assert data["role"] == "super_admin"
        assert data["username"] == SUPER_ADMIN_EMAIL

    def test_super_admin_wrong_password(self):
        resp = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": SUPER_ADMIN_EMAIL,
            "password": "wrongpassword"
        })
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"


class TestRegularAdminLogin:
    """Regular admin authentication tests"""

    def test_regular_admin_login_success(self):
        resp = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": REGULAR_ADMIN_EMAIL,
            "password": REGULAR_ADMIN_PASS
        })
        assert resp.status_code == 200, f"Regular admin login failed: {resp.text}"
        data = resp.json()
        assert "access_token" in data
        assert "user" in data
        assert data["user"]["role"] in ["admin", "super_admin"], f"Expected admin role, got {data['user']['role']}"


class TestStoreManagement:
    """Store management endpoint tests - super admin only"""

    def test_get_stores_as_super_admin(self, super_admin_headers):
        resp = requests.get(f"{BASE_URL}/api/stores", headers=super_admin_headers)
        assert resp.status_code == 200, f"GET /stores failed: {resp.text}"
        data = resp.json()
        assert isinstance(data, list), "Expected list of stores"
        assert len(data) > 0, "Expected at least 1 store"
        # Verify store structure
        store = data[0]
        assert "store_id" in store
        assert "name" in store
        assert "status" in store
        assert "settings" in store

    def test_create_store_returns_admin_credentials(self, super_admin_headers):
        """Store creation should return admin_credentials in response"""
        resp = requests.post(f"{BASE_URL}/api/stores", json={
            "name": "TEST_Pytest SkiShop",
            "plan": "trial",
            "max_users": 5,
            "max_items": 100,
            "max_customers": 100,
            "contact_email": "admin@pytestskishop.com"
        }, headers=super_admin_headers)
        assert resp.status_code == 200, f"Create store failed: {resp.text}"
        data = resp.json()

        # Verify store was created
        assert "store_id" in data, "No store_id in response"
        assert data["name"] == "TEST_Pytest SkiShop"

        # CRITICAL: Verify admin_credentials are present in response
        assert "admin_credentials" in data, "CRITICAL: admin_credentials not in response (will break UI modal)"
        creds = data["admin_credentials"]
        assert "username" in creds, "No username in admin_credentials"
        assert "password" in creds, "No password in admin_credentials"
        assert creds["username"] == "admin@pytestskishop.com", f"Expected email as username, got {creds['username']}"
        assert creds["password"] == "admin123", "Expected default password admin123"

        # Cleanup - delete the test store
        store_id = data["store_id"]
        del_resp = requests.delete(f"{BASE_URL}/api/stores/{store_id}", headers=super_admin_headers)
        assert del_resp.status_code == 200, f"Cleanup failed: {del_resp.text}"

    def test_create_store_without_email_uses_slug(self, super_admin_headers):
        """When no contact_email, username should be slug-based"""
        resp = requests.post(f"{BASE_URL}/api/stores", json={
            "name": "TEST_Pytest No Email Store",
            "plan": "trial",
            "max_users": 5,
            "max_items": 100,
            "max_customers": 100
        }, headers=super_admin_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "admin_credentials" in data
        creds = data["admin_credentials"]
        # Username should be slug-based (not an email)
        assert "_admin" in creds["username"], f"Expected slug-based username with _admin suffix, got {creds['username']}"

        # Cleanup
        store_id = data["store_id"]
        requests.delete(f"{BASE_URL}/api/stores/{store_id}", headers=super_admin_headers)

    def test_get_stores_returns_updated_list(self, super_admin_headers):
        """After creating a store, GET /stores should include it (refresh test)"""
        # Get initial count
        initial_resp = requests.get(f"{BASE_URL}/api/stores", headers=super_admin_headers)
        initial_count = len(initial_resp.json())

        # Create a new store
        create_resp = requests.post(f"{BASE_URL}/api/stores", json={
            "name": "TEST_Refresh Test Store",
            "plan": "trial",
            "max_users": 3,
            "max_items": 50,
            "max_customers": 50
        }, headers=super_admin_headers)
        new_store_id = create_resp.json()["store_id"]

        # Get updated list
        updated_resp = requests.get(f"{BASE_URL}/api/stores", headers=super_admin_headers)
        updated_count = len(updated_resp.json())
        assert updated_count == initial_count + 1, f"Expected {initial_count+1} stores after creation, got {updated_count}"

        # Cleanup
        requests.delete(f"{BASE_URL}/api/stores/{new_store_id}", headers=super_admin_headers)

    def test_regular_admin_cannot_list_stores(self):
        """Regular admin should not be able to list all stores"""
        login_resp = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": REGULAR_ADMIN_EMAIL,
            "password": REGULAR_ADMIN_PASS
        })
        token = login_resp.json()["access_token"]
        resp = requests.get(f"{BASE_URL}/api/stores", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code in [403, 401], f"Expected 403/401, got {resp.status_code}"

    def test_store_stats_accessible(self, super_admin_headers):
        """GET /stores should return valid store with settings"""
        resp = requests.get(f"{BASE_URL}/api/stores", headers=super_admin_headers)
        stores = resp.json()
        assert len(stores) > 0
        store = stores[0]
        settings = store.get("settings", {})
        assert "max_users" in settings
        assert "max_items" in settings
        assert "max_customers" in settings
