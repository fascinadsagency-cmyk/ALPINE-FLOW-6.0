"""
Test subscription cancellation and reactivation flow
Tests for:
1. POST /api/subscription/reactivate - returns 400 if no Stripe subscription
2. POST /api/subscription/downgrade-to-trial - should NOT return "Usa la cancelación de suscripción para planes con Stripe"
3. GET /api/subscription/status - should work
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')


def get_auth_token(username, password):
    """Login and get auth token"""
    response = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"username": username, "password": password}
    )
    if response.status_code == 200:
        return response.json().get("access_token")
    return None


class TestSubscriptionEndpoints:
    """Tests for subscription cancel/reactivate endpoints"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup auth for tests"""
        # Use admin@test.com (store 1 - regular admin)
        self.admin_token = get_auth_token("admin@test.com", "admin123")
        self.admin_headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Use admin_master (super_admin)
        self.super_token = get_auth_token("admin_master", "admin123")
        self.super_headers = {"Authorization": f"Bearer {self.super_token}"}
    
    def test_subscription_status_endpoint_exists(self):
        """Test that GET /api/subscription/status returns 200"""
        response = requests.get(
            f"{BASE_URL}/api/subscription/status",
            headers=self.admin_headers
        )
        # Should return 200 and have expected fields
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert "has_subscription" in data or "plan_type" in data, f"Response missing expected fields: {data}"
        print(f"✓ /subscription/status returned: {data}")
    
    def test_reactivate_without_stripe_subscription_returns_400(self):
        """
        POST /api/subscription/reactivate should return 400 with 
        'No hay suscripción activa de Stripe' when user has no Stripe subscription
        """
        response = requests.post(
            f"{BASE_URL}/api/subscription/reactivate",
            headers=self.admin_headers,
            json={}
        )
        # Should return 400 because test user has no Stripe subscription
        assert response.status_code == 400, f"Expected 400, got {response.status_code}: {response.text}"
        data = response.json()
        # The error message should indicate no active Stripe subscription
        detail = data.get("detail", "")
        assert "No hay suscripción activa de Stripe" in detail or "no está pendiente de cancelación" in detail, \
            f"Unexpected error message: {detail}"
        print(f"✓ /subscription/reactivate correctly returns 400: {detail}")
    
    def test_downgrade_to_trial_no_blocking_error(self):
        """
        POST /api/subscription/downgrade-to-trial should NOT return
        'Usa la cancelación de suscripción para planes con Stripe' error.
        
        If user is on trial -> should say 'Ya estás en modo Trial'
        If user has Stripe subscription -> should proceed with Stripe cancel
        If user has paid plan without Stripe sub -> should downgrade directly
        """
        response = requests.post(
            f"{BASE_URL}/api/subscription/downgrade-to-trial",
            headers=self.admin_headers,
            json={}
        )
        
        # The response should NOT contain the blocking error message
        blocking_msg = "Usa la cancelación de suscripción para planes con Stripe"
        
        if response.status_code == 400:
            detail = response.json().get("detail", "")
            # 400 is acceptable ONLY if it says "Ya estás en modo Trial" (user already on trial)
            # It should NOT contain the blocking message
            assert blocking_msg not in detail, \
                f"FAIL: Endpoint still returns blocking error: '{detail}'"
            print(f"✓ /subscription/downgrade-to-trial returned 400 (acceptable): {detail}")
        elif response.status_code == 200:
            data = response.json()
            # Should have success message
            assert data.get("success") == True or "message" in data, \
                f"Unexpected success response: {data}"
            print(f"✓ /subscription/downgrade-to-trial succeeded: {data}")
        else:
            # Other errors (500, etc) are failures
            pytest.fail(f"Unexpected status {response.status_code}: {response.text}")
    
    def test_cancel_subscription_endpoint_exists(self):
        """Test POST /api/subscription/cancel exists and handles properly"""
        response = requests.post(
            f"{BASE_URL}/api/subscription/cancel",
            headers=self.admin_headers,
            json={}
        )
        # Should return either success or 400/ValueError (no subscription)
        # but endpoint should exist (not 404)
        assert response.status_code != 404, f"Endpoint /subscription/cancel not found"
        print(f"✓ /subscription/cancel exists, returned {response.status_code}: {response.text[:200]}")
    
    def test_plan_status_returns_correct_fields(self):
        """Test GET /api/plan/status returns expected fields for billing page"""
        response = requests.get(
            f"{BASE_URL}/api/plan/status",
            headers=self.admin_headers
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        data = response.json()
        
        # Should have these fields for the billing page
        expected_fields = ["plan_type", "is_trial"]
        for field in expected_fields:
            assert field in data, f"Missing field '{field}' in plan/status response"
        
        print(f"✓ /plan/status returned: plan_type={data.get('plan_type')}, is_trial={data.get('is_trial')}")


class TestBillingPageAPIs:
    """Tests for APIs called by the /facturacion billing page"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        self.token = get_auth_token("admin@test.com", "admin123")
        self.headers = {"Authorization": f"Bearer {self.token}"}
    
    def test_billing_data_endpoint(self):
        """GET /api/billing/data"""
        response = requests.get(f"{BASE_URL}/api/billing/data", headers=self.headers)
        assert response.status_code == 200, f"billing/data failed: {response.status_code}"
        print(f"✓ /billing/data returned 200")
    
    def test_billing_payments_endpoint(self):
        """GET /api/billing/payments"""
        response = requests.get(f"{BASE_URL}/api/billing/payments", headers=self.headers)
        assert response.status_code == 200, f"billing/payments failed: {response.status_code}"
        print(f"✓ /billing/payments returned 200")
    
    def test_plan_available_endpoint(self):
        """GET /api/plan/available"""
        response = requests.get(f"{BASE_URL}/api/plan/available", headers=self.headers)
        assert response.status_code == 200, f"plan/available failed: {response.status_code}"
        data = response.json()
        assert "plans" in data, f"Missing 'plans' in response"
        print(f"✓ /plan/available returned {len(data['plans'])} plans")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
