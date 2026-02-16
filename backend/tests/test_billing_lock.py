"""
Billing Lock Feature Tests - SkiFlow Rental SaaS
Tests the billing data lock functionality that prevents modification after Stripe checkout.

Features tested:
1. GET /api/billing/data returns billing_locked field
2. PUT /api/billing/data allows update when billing_locked=false
3. PUT /api/billing/data rejects with 403 when billing_locked=true
4. Stripe checkout session includes billing_address_collection, tax_id_collection, customer_update
"""
import pytest
import requests
import os
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
MONGO_URL = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
DB_NAME = os.environ.get('DB_NAME', 'test_database')

# Test credentials
ADMIN_USER = "admin@test.com"
ADMIN_PASS = "admin123"
STORE_ID = 1  # EL ENEBRO store


@pytest.fixture(scope="module")
def mongo_client():
    """MongoDB client for direct DB manipulation"""
    client = MongoClient(MONGO_URL)
    return client[DB_NAME]


@pytest.fixture(scope="module")
def admin_token():
    """Get auth token for admin user"""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": ADMIN_USER,
        "password": ADMIN_PASS
    })
    assert response.status_code == 200, f"Login failed: {response.text}"
    return response.json()["access_token"]


@pytest.fixture(scope="module")
def auth_headers(admin_token):
    """Headers with auth token"""
    return {"Authorization": f"Bearer {admin_token}"}


class TestBillingLockBackend:
    """Backend API tests for billing lock feature"""

    def test_get_billing_data_returns_billing_locked_field(self, auth_headers):
        """GET /api/billing/data should return billing_locked field (boolean)"""
        response = requests.get(f"{BASE_URL}/api/billing/data", headers=auth_headers)
        
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        
        # Verify billing_locked field exists and is boolean
        assert "billing_locked" in data, "Response should contain billing_locked field"
        assert isinstance(data["billing_locked"], bool), "billing_locked should be a boolean"
        
        # Verify other required billing fields exist
        assert "company_name" in data, "Response should contain company_name"
        assert "cif_nif" in data, "Response should contain cif_nif"
        assert "address" in data, "Response should contain address"
        print(f"✓ GET /api/billing/data returns billing_locked={data['billing_locked']}")

    def test_put_billing_data_allowed_when_unlocked(self, auth_headers, mongo_client):
        """PUT /api/billing/data should allow updates when billing_locked=false"""
        # First, ensure billing_locked is false
        mongo_client.stores.update_one(
            {"store_id": STORE_ID},
            {"$set": {"billing_locked": False}}
        )
        
        # Verify it's unlocked
        store = mongo_client.stores.find_one({"store_id": STORE_ID})
        assert store.get("billing_locked") == False, "Setup failed: billing_locked should be False"
        
        # Now try to update billing data
        update_data = {
            "company_name": "TEST COMPANY UNLOCKED",
            "address": "Calle Test 123"
        }
        response = requests.put(f"{BASE_URL}/api/billing/data", json=update_data, headers=auth_headers)
        
        assert response.status_code == 200, f"Expected 200 when unlocked, got {response.status_code}: {response.text}"
        result = response.json()
        assert result.get("success") == True, "Update should be successful"
        print("✓ PUT /api/billing/data allows update when billing_locked=false")

    def test_put_billing_data_rejected_when_locked(self, auth_headers, mongo_client):
        """PUT /api/billing/data should return 403 when billing_locked=true"""
        # Set billing_locked to true
        mongo_client.stores.update_one(
            {"store_id": STORE_ID},
            {"$set": {"billing_locked": True}}
        )
        
        # Verify it's locked
        store = mongo_client.stores.find_one({"store_id": STORE_ID})
        assert store.get("billing_locked") == True, "Setup failed: billing_locked should be True"
        
        # Now try to update billing data - should fail with 403
        update_data = {
            "company_name": "THIS SHOULD FAIL",
            "cif_nif": "B99999999"
        }
        response = requests.put(f"{BASE_URL}/api/billing/data", json=update_data, headers=auth_headers)
        
        assert response.status_code == 403, f"Expected 403 when locked, got {response.status_code}: {response.text}"
        
        # Verify the error message contains security-related keywords
        error_detail = response.json().get("detail", "")
        assert "bloqueados" in error_detail.lower() or "locked" in error_detail.lower() or "soporte" in error_detail.lower(), \
            f"Error message should mention 'bloqueados', 'locked' or 'Soporte': {error_detail}"
        
        print(f"✓ PUT /api/billing/data returns 403 when billing_locked=true. Message: {error_detail}")

    def test_get_billing_data_reflects_locked_state(self, auth_headers, mongo_client):
        """GET /api/billing/data should correctly reflect billing_locked=true"""
        # Ensure billing_locked is true
        mongo_client.stores.update_one(
            {"store_id": STORE_ID},
            {"$set": {"billing_locked": True}}
        )
        
        response = requests.get(f"{BASE_URL}/api/billing/data", headers=auth_headers)
        
        assert response.status_code == 200
        data = response.json()
        assert data["billing_locked"] == True, "billing_locked should be True in response"
        print("✓ GET /api/billing/data correctly shows billing_locked=true")


class TestBillingLockCleanup:
    """Cleanup tests - runs last to reset state"""

    def test_cleanup_reset_billing_locked(self, mongo_client):
        """Reset billing_locked to false for future tests"""
        result = mongo_client.stores.update_one(
            {"store_id": STORE_ID},
            {"$set": {"billing_locked": False}}
        )
        
        # Verify reset
        store = mongo_client.stores.find_one({"store_id": STORE_ID})
        assert store.get("billing_locked") == False, "Cleanup failed: billing_locked should be reset to False"
        print("✓ Cleanup: billing_locked reset to False for store_id=1")


class TestStripeCheckoutConfig:
    """Verify Stripe checkout session includes required billing collection fields"""

    def test_checkout_session_code_has_billing_address_collection(self):
        """Verify stripe_billing.py includes billing_address_collection='required'"""
        import ast
        
        billing_file = "/app/backend/stripe_billing.py"
        try:
            with open(billing_file, "r") as f:
                content = f.read()
            
            # Check for the required config
            assert 'billing_address_collection="required"' in content or "billing_address_collection='required'" in content, \
                "stripe_billing.py should have billing_address_collection='required'"
            
            assert 'tax_id_collection' in content, \
                "stripe_billing.py should include tax_id_collection config"
            
            assert 'customer_update' in content, \
                "stripe_billing.py should include customer_update config"
            
            print("✓ Stripe checkout configuration includes billing_address_collection, tax_id_collection, customer_update")
        except FileNotFoundError:
            pytest.skip("stripe_billing.py not found")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
