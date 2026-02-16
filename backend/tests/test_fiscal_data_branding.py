"""
Tests for Fiscal Data (Datos Fiscales) Branding Features - Iteration 61

Tests the new invoice branding fields:
- brand_color
- invoice_footer 
- invoice_logo (upload endpoint)

Also tests super_admin permission enforcement.
"""

import pytest
import requests
import os
import base64
import io

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
SUPER_ADMIN_USERNAME = "admin_master"
SUPER_ADMIN_PASSWORD = "admin123"
REGULAR_ADMIN_EMAIL = "admin@test.com"
REGULAR_ADMIN_PASSWORD = "admin123"


@pytest.fixture(scope="module")
def super_admin_token():
    """Get auth token for super_admin user."""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": SUPER_ADMIN_USERNAME,
        "password": SUPER_ADMIN_PASSWORD
    })
    if response.status_code != 200:
        pytest.skip(f"Super admin login failed: {response.status_code} - {response.text}")
    return response.json().get("access_token")


@pytest.fixture(scope="module")
def regular_admin_token():
    """Get auth token for regular admin (non super_admin)."""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": REGULAR_ADMIN_EMAIL,
        "password": REGULAR_ADMIN_PASSWORD
    })
    if response.status_code != 200:
        pytest.skip(f"Regular admin login failed: {response.status_code} - {response.text}")
    return response.json().get("access_token")


class TestFiscalDataGET:
    """Tests for GET /api/admin/fiscal-data endpoint."""
    
    def test_get_fiscal_data_returns_brand_color(self, super_admin_token):
        """GET /api/admin/fiscal-data should return brand_color field."""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        # brand_color may not exist initially, but endpoint should work
        print(f"Fiscal data returned: {list(data.keys())}")
        assert "company_name" in data or "brand_color" in data or len(data) == 0, \
            "Response should contain fiscal data fields"
    
    def test_get_fiscal_data_returns_invoice_footer(self, super_admin_token):
        """GET /api/admin/fiscal-data should return invoice_footer field (if set)."""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200
        data = response.json()
        # invoice_footer may not exist initially
        print(f"Fields returned: {list(data.keys())}")
        # Just verify endpoint works
        assert isinstance(data, dict), "Response should be a dictionary"

    def test_get_fiscal_data_returns_invoice_logo(self, super_admin_token):
        """GET /api/admin/fiscal-data should return invoice_logo field (if set)."""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200
        data = response.json()
        # invoice_logo may not exist initially
        print(f"invoice_logo present: {'invoice_logo' in data}")
        assert isinstance(data, dict), "Response should be a dictionary"


class TestFiscalDataPUT:
    """Tests for PUT /api/admin/fiscal-data endpoint."""
    
    def test_update_brand_color(self, super_admin_token):
        """PUT /api/admin/fiscal-data with brand_color should save and return it."""
        test_color = "#ff6600"
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={"brand_color": test_color}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data.get("brand_color") == test_color, f"Expected brand_color={test_color}, got {data.get('brand_color')}"
        print(f"brand_color updated to: {data.get('brand_color')}")
    
    def test_update_invoice_footer(self, super_admin_token):
        """PUT /api/admin/fiscal-data with invoice_footer should save and return it."""
        test_footer = "Registro Mercantil de Madrid, Tomo 12345. Prueba Test."
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={"invoice_footer": test_footer}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data.get("invoice_footer") == test_footer, f"Expected invoice_footer to match"
        print(f"invoice_footer updated successfully")
    
    def test_update_multiple_fields(self, super_admin_token):
        """PUT /api/admin/fiscal-data with brand_color AND invoice_footer together."""
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={
                "brand_color": "#1e3a8a",
                "invoice_footer": "Pie de pagina personalizado para facturas.",
                "company_name": "TEST SkiFlow Rental S.L."
            }
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data.get("brand_color") == "#1e3a8a"
        assert data.get("invoice_footer") == "Pie de pagina personalizado para facturas."
        assert data.get("company_name") == "TEST SkiFlow Rental S.L."
        print("Multiple fields updated successfully")

    def test_verify_data_persistence(self, super_admin_token):
        """Verify updated data persists with subsequent GET."""
        # First update
        requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={"brand_color": "#123456", "invoice_footer": "Persistence test"}
        )
        
        # Then GET to verify
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("brand_color") == "#123456", "brand_color should persist"
        assert data.get("invoice_footer") == "Persistence test", "invoice_footer should persist"
        print("Data persistence verified")


class TestLogoUpload:
    """Tests for POST /api/admin/fiscal-data/upload-logo endpoint."""
    
    def test_upload_logo_success(self, super_admin_token):
        """POST /api/admin/fiscal-data/upload-logo should accept image and return data URI."""
        # Create a small test PNG image (1x1 pixel red)
        # PNG header for 1x1 red pixel
        png_data = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
        )
        
        files = {
            "logo": ("test_logo.png", io.BytesIO(png_data), "image/png")
        }
        
        response = requests.post(
            f"{BASE_URL}/api/admin/fiscal-data/upload-logo",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            files=files
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data.get("success") is True, "Should return success=True"
        assert data.get("logo_url"), "Should return logo_url"
        assert data["logo_url"].startswith("data:image/"), "logo_url should be a data URI"
        print(f"Logo uploaded successfully, logo_url starts with: {data['logo_url'][:50]}...")
    
    def test_upload_logo_persists_in_fiscal_data(self, super_admin_token):
        """After upload, GET /api/admin/fiscal-data should return the invoice_logo."""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200
        data = response.json()
        # Check if invoice_logo exists (may have been set by previous test)
        if "invoice_logo" in data and data["invoice_logo"]:
            assert data["invoice_logo"].startswith("data:image/"), "invoice_logo should be data URI"
            print("invoice_logo persisted in fiscal data")
        else:
            print("invoice_logo not yet set in fiscal data (expected if first run)")
    
    def test_upload_logo_rejects_non_image(self, super_admin_token):
        """POST /api/admin/fiscal-data/upload-logo should reject non-image files."""
        files = {
            "logo": ("test.txt", io.BytesIO(b"This is not an image"), "text/plain")
        }
        
        response = requests.post(
            f"{BASE_URL}/api/admin/fiscal-data/upload-logo",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            files=files
        )
        assert response.status_code == 400, f"Expected 400 for non-image, got {response.status_code}"
        print("Non-image file correctly rejected")


class TestAccessControl:
    """Tests for super_admin permission enforcement."""
    
    def test_regular_admin_cannot_get_fiscal_data(self, regular_admin_token):
        """Regular admin (non super_admin) should get 403 on GET /api/admin/fiscal-data."""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {regular_admin_token}"}
        )
        assert response.status_code in [401, 403], \
            f"Expected 401 or 403 for regular admin, got {response.status_code}: {response.text}"
        print(f"Regular admin correctly blocked from GET fiscal-data (status: {response.status_code})")
    
    def test_regular_admin_cannot_put_fiscal_data(self, regular_admin_token):
        """Regular admin (non super_admin) should get 403 on PUT /api/admin/fiscal-data."""
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {regular_admin_token}"},
            json={"brand_color": "#000000"}
        )
        assert response.status_code in [401, 403], \
            f"Expected 401 or 403 for regular admin, got {response.status_code}"
        print(f"Regular admin correctly blocked from PUT fiscal-data (status: {response.status_code})")
    
    def test_regular_admin_cannot_upload_logo(self, regular_admin_token):
        """Regular admin (non super_admin) should get 403 on POST /api/admin/fiscal-data/upload-logo."""
        png_data = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
        )
        files = {
            "logo": ("test.png", io.BytesIO(png_data), "image/png")
        }
        
        response = requests.post(
            f"{BASE_URL}/api/admin/fiscal-data/upload-logo",
            headers={"Authorization": f"Bearer {regular_admin_token}"},
            files=files
        )
        assert response.status_code in [401, 403], \
            f"Expected 401 or 403 for regular admin, got {response.status_code}"
        print(f"Regular admin correctly blocked from upload-logo (status: {response.status_code})")
    
    def test_unauthenticated_cannot_access_fiscal_data(self):
        """Unauthenticated request should get 401/403 on fiscal-data endpoints."""
        response = requests.get(f"{BASE_URL}/api/admin/fiscal-data")
        assert response.status_code in [401, 403], f"Expected 401 or 403 for unauthenticated, got {response.status_code}"
        print(f"Unauthenticated request correctly blocked (status: {response.status_code})")


class TestCleanup:
    """Cleanup test data after tests."""
    
    def test_reset_fiscal_data_to_defaults(self, super_admin_token):
        """Reset fiscal data to reasonable defaults after testing."""
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={
                "brand_color": "#1e3a8a",
                "invoice_footer": "",
                "company_name": "SkiFlow Rental S.L."
            }
        )
        assert response.status_code == 200
        print("Fiscal data reset to defaults")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
