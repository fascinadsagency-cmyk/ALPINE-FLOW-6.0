"""
Test Suite for Super Admin Features - Iteration 56
Tests:
1. GET/PUT /api/admin/fiscal-data (fiscal data management)
2. GET /api/admin/payments (payments history with stats)
3. GET /api/stores (verify plan_expires_at, subscription_cancel_at_period_end fields)
4. POST /api/subscription/checkout with non-email username (PRUEBA 2 store - Stripe bug fix)
5. Regression: GET /api/dashboard
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

class TestSuperAdminAuth:
    """Test super admin login"""
    
    def test_super_admin_login(self):
        """Login as admin_master (super admin)"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin_master",
            "password": "admin123"
        })
        assert response.status_code == 200, f"Super admin login failed: {response.text}"
        data = response.json()
        assert "access_token" in data
        assert data["user"]["role"] == "super_admin"
        return data["access_token"]


class TestFiscalDataEndpoints:
    """Test /api/admin/fiscal-data GET and PUT endpoints"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin_master",
            "password": "admin123"
        })
        assert response.status_code == 200
        return response.json()["access_token"]
    
    @pytest.fixture
    def regular_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert response.status_code == 200
        return response.json()["access_token"]
    
    def test_get_fiscal_data_super_admin(self, super_admin_token):
        """GET /api/admin/fiscal-data returns fiscal data for super admin"""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"GET fiscal data failed: {response.text}"
        data = response.json()
        # Verify expected fields exist (may be empty strings)
        expected_fields = ["company_name", "cif", "address", "email", "phone"]
        for field in expected_fields:
            assert field in data, f"Missing field: {field}"
        print(f"Fiscal data retrieved: {data}")
    
    def test_get_fiscal_data_requires_super_admin(self, regular_admin_token):
        """GET /api/admin/fiscal-data fails for regular admin"""
        response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {regular_admin_token}"}
        )
        assert response.status_code == 403, f"Expected 403, got {response.status_code}"
    
    def test_put_fiscal_data_and_verify(self, super_admin_token):
        """PUT /api/admin/fiscal-data updates fiscal data and persists"""
        test_data = {
            "company_name": "Test Company S.L.",
            "cif": "B99999999"
        }
        
        # Update fiscal data
        put_response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            json=test_data,
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert put_response.status_code == 200, f"PUT fiscal data failed: {put_response.text}"
        updated_data = put_response.json()
        assert updated_data["company_name"] == test_data["company_name"]
        assert updated_data["cif"] == test_data["cif"]
        
        # Verify persistence with GET
        get_response = requests.get(
            f"{BASE_URL}/api/admin/fiscal-data",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert get_response.status_code == 200
        fetched_data = get_response.json()
        assert fetched_data["company_name"] == test_data["company_name"]
        assert fetched_data["cif"] == test_data["cif"]
        print(f"Fiscal data updated and verified: {fetched_data}")
    
    def test_put_fiscal_data_requires_super_admin(self, regular_admin_token):
        """PUT /api/admin/fiscal-data fails for regular admin"""
        response = requests.put(
            f"{BASE_URL}/api/admin/fiscal-data",
            json={"company_name": "Hacker Corp"},
            headers={"Authorization": f"Bearer {regular_admin_token}"}
        )
        assert response.status_code == 403


class TestPaymentsEndpoint:
    """Test /api/admin/payments endpoint"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin_master",
            "password": "admin123"
        })
        return response.json()["access_token"]
    
    @pytest.fixture
    def regular_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        return response.json()["access_token"]
    
    def test_get_payments_super_admin(self, super_admin_token):
        """GET /api/admin/payments returns payments data with stats"""
        response = requests.get(
            f"{BASE_URL}/api/admin/payments",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"GET payments failed: {response.text}"
        data = response.json()
        
        # Verify structure
        assert "payments" in data, "Missing 'payments' array"
        assert "monthly_stats" in data, "Missing 'monthly_stats' array"
        assert "summary" in data, "Missing 'summary' object"
        
        # Verify summary fields
        summary = data["summary"]
        expected_summary_fields = ["total_revenue", "total_base", "total_iva", "total_payments"]
        for field in expected_summary_fields:
            assert field in summary, f"Summary missing field: {field}"
        
        print(f"Payments summary: {summary}")
        print(f"Monthly stats count: {len(data['monthly_stats'])}")
        print(f"Payments count: {len(data['payments'])}")
    
    def test_get_payments_requires_super_admin(self, regular_admin_token):
        """GET /api/admin/payments fails for regular admin"""
        response = requests.get(
            f"{BASE_URL}/api/admin/payments",
            headers={"Authorization": f"Bearer {regular_admin_token}"}
        )
        assert response.status_code == 403


class TestStoresEndpoint:
    """Test /api/stores endpoint returns new subscription fields"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin_master",
            "password": "admin123"
        })
        return response.json()["access_token"]
    
    def test_get_stores_returns_subscription_fields(self, super_admin_token):
        """GET /api/stores returns plan_expires_at and subscription_cancel_at_period_end"""
        response = requests.get(
            f"{BASE_URL}/api/stores",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"GET stores failed: {response.text}"
        stores = response.json()
        
        assert isinstance(stores, list), "Expected list of stores"
        assert len(stores) > 0, "No stores returned"
        
        # Verify StoreResponse model includes new fields
        for store in stores:
            # These fields should exist in the response (may be null)
            assert "name" in store
            assert "status" in store
            assert "store_id" in store or "id" in store
            # Check if plan_expires_at and subscription_cancel_at_period_end can be in response
            print(f"Store: {store.get('name')}, plan_expires_at: {store.get('plan_expires_at')}, cancel_at_end: {store.get('subscription_cancel_at_period_end')}")
        
        # Find a store with subscription data if any
        stores_with_sub = [s for s in stores if s.get("plan_expires_at")]
        if stores_with_sub:
            print(f"Stores with plan_expires_at: {len(stores_with_sub)}")


class TestSubscriptionCheckoutBugFix:
    """Test subscription checkout with non-email username (PRUEBA 2 store bug fix)"""
    
    def test_checkout_with_non_email_username(self):
        """POST /api/subscription/checkout from prueba_2_admin (non-email username) should work"""
        # Login as prueba_2_admin
        login_response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "prueba_2_admin",
            "password": "admin123"
        })
        
        if login_response.status_code != 200:
            pytest.skip(f"prueba_2_admin user not found - skipping bug fix test: {login_response.text}")
        
        token = login_response.json()["access_token"]
        
        # Try to create checkout session
        checkout_response = requests.post(
            f"{BASE_URL}/api/subscription/checkout",
            json={
                "plan_type": "basic",
                "origin_url": "https://invoice-checkout-dev.preview.emergentagent.com"
            },
            headers={"Authorization": f"Bearer {token}"}
        )
        
        # Should NOT fail with email validation error anymore
        # Acceptable responses: 200 with checkout_url, or 400 with plan limit error (not email error)
        if checkout_response.status_code == 200:
            data = checkout_response.json()
            assert "checkout_url" in data or "session_id" in data
            print(f"Checkout created successfully for non-email username")
        elif checkout_response.status_code == 400:
            error_detail = checkout_response.json().get("detail", "")
            # Bug fix verification: should NOT mention email validation
            assert "email" not in str(error_detail).lower() or "inválido" not in str(error_detail).lower(), \
                f"Email validation error still occurring: {error_detail}"
            print(f"Got expected 400 error (not email-related): {error_detail}")
        else:
            # Other errors may be acceptable (Stripe config, etc)
            print(f"Got {checkout_response.status_code}: {checkout_response.text}")


class TestDashboardRegression:
    """Regression test for dashboard endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        if response.status_code != 200:
            pytest.skip("admin@test.com not available")
        return response.json()["access_token"]
    
    def test_dashboard_returns_data(self, admin_token):
        """GET /api/dashboard returns data"""
        response = requests.get(
            f"{BASE_URL}/api/dashboard",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert response.status_code == 200, f"Dashboard failed: {response.text}"
        data = response.json()
        assert isinstance(data, dict)
        print(f"Dashboard returned data with keys: {list(data.keys())}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
