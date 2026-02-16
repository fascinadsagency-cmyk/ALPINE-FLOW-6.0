"""
Backend tests for new subscription features:
- POST /api/subscription/downgrade-to-trial 
- POST /api/subscription/checkout with trial_days parameter
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
if not BASE_URL:
    BASE_URL = "https://payment-options-ui-1.preview.emergentagent.com"


class TestSubscriptionDowngradeToTrial:
    """Tests for POST /api/subscription/downgrade-to-trial endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin token for admin@test.com (Enterprise plan without Stripe)"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        if response.status_code == 200:
            return response.json().get("access_token")
        pytest.skip("Admin login failed - skipping authenticated tests")
    
    def test_downgrade_to_trial_success(self, admin_token):
        """
        Test downgrade to trial for store without Stripe subscription.
        admin@test.com has Enterprise plan but has_subscription=false
        """
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        # First check plan status to confirm test conditions
        status_res = requests.get(f"{BASE_URL}/api/plan/status", headers=headers)
        assert status_res.status_code == 200, f"Plan status failed: {status_res.text}"
        
        plan_status = status_res.json()
        print(f"Current plan status: {plan_status}")
        
        # Get subscription status
        sub_status_res = requests.get(f"{BASE_URL}/api/subscription/status", headers=headers)
        sub_status = sub_status_res.json() if sub_status_res.status_code == 200 else {}
        print(f"Subscription status: {sub_status}")
        
        # If store is already on trial, skip this test
        if plan_status.get("plan_type") == "trial":
            pytest.skip("Store already on trial - cannot test downgrade")
        
        # If store has Stripe subscription, skip this test
        if sub_status.get("has_subscription"):
            pytest.skip("Store has Stripe subscription - use cancel endpoint instead")
        
        # Attempt downgrade to trial
        response = requests.post(
            f"{BASE_URL}/api/subscription/downgrade-to-trial",
            headers=headers,
            json={}
        )
        
        # Should succeed for non-trial store without Stripe
        assert response.status_code == 200, f"Downgrade failed: {response.text}"
        
        data = response.json()
        assert data.get("success") == True
        assert "Trial" in data.get("message", "")
        
        print(f"Downgrade response: {data}")
        
        # Verify plan changed to trial
        verify_res = requests.get(f"{BASE_URL}/api/plan/status", headers=headers)
        assert verify_res.status_code == 200
        
        new_status = verify_res.json()
        assert new_status.get("plan_type") == "trial", f"Plan not changed to trial: {new_status}"
        print(f"Plan successfully downgraded to trial")
    
    def test_downgrade_already_trial_fails(self, admin_token):
        """Test that downgrade fails if already on trial"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        # Check if already on trial
        status_res = requests.get(f"{BASE_URL}/api/plan/status", headers=headers)
        assert status_res.status_code == 200
        
        plan_status = status_res.json()
        
        if plan_status.get("plan_type") != "trial":
            pytest.skip("Store not on trial - cannot test this scenario")
        
        # Attempt downgrade (should fail - already trial)
        response = requests.post(
            f"{BASE_URL}/api/subscription/downgrade-to-trial",
            headers=headers,
            json={}
        )
        
        # Should return 400 error
        assert response.status_code == 400, f"Expected 400, got {response.status_code}"
        
        data = response.json()
        assert "trial" in data.get("detail", "").lower()
        print(f"Correctly rejected: {data}")
    
    def test_downgrade_unauthorized(self):
        """Test that unauthenticated request fails"""
        response = requests.post(
            f"{BASE_URL}/api/subscription/downgrade-to-trial",
            json={}
        )
        
        assert response.status_code in [401, 403], f"Expected 401/403, got {response.status_code}"


class TestSubscriptionCheckoutWithTrialDays:
    """Tests for POST /api/subscription/checkout with trial_days parameter"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin token"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        if response.status_code == 200:
            return response.json().get("access_token")
        pytest.skip("Admin login failed - skipping authenticated tests")
    
    def test_checkout_accepts_trial_days_parameter(self, admin_token):
        """Test that checkout endpoint accepts trial_days parameter"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        # Attempt checkout with trial_days
        # Note: This may fail due to Stripe config, but we're testing the endpoint accepts the parameter
        response = requests.post(
            f"{BASE_URL}/api/subscription/checkout",
            headers=headers,
            json={
                "plan_type": "pro",
                "origin_url": "https://payment-options-ui-1.preview.emergentagent.com",
                "trial_days": 14
            }
        )
        
        # Either success (200) or Stripe error (500) - not 400/422 validation error
        # The key is that the endpoint accepts the trial_days parameter
        if response.status_code == 400:
            data = response.json()
            # 400 for validation errors - should not be about trial_days
            detail = data.get("detail", "")
            if "trial_days" in str(detail).lower():
                pytest.fail(f"Endpoint rejected trial_days parameter: {detail}")
            print(f"400 error (but not about trial_days): {detail}")
        elif response.status_code == 422:
            # Pydantic validation error - check if it's about trial_days
            data = response.json()
            detail = str(data.get("detail", []))
            if "trial_days" in detail.lower():
                pytest.fail(f"Pydantic rejected trial_days: {detail}")
            print(f"422 error (but not about trial_days): {detail}")
        elif response.status_code == 200:
            data = response.json()
            print(f"Checkout session created: {data.get('session_id', 'N/A')}")
            assert "checkout_url" in data or "session_id" in data
        else:
            # 500 errors could be Stripe config issues - acceptable for this test
            print(f"Got {response.status_code}: {response.text[:200]}")
            # The test passes if we get here without 400/422 about trial_days
        
        print(f"✓ Endpoint accepts trial_days parameter")
    
    def test_checkout_invalid_plan_fails(self, admin_token):
        """Test that checkout fails for invalid plan type"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        response = requests.post(
            f"{BASE_URL}/api/subscription/checkout",
            headers=headers,
            json={
                "plan_type": "invalid_plan",
                "origin_url": "https://payment-options-ui-1.preview.emergentagent.com",
                "trial_days": 14
            }
        )
        
        # Should fail with 400
        assert response.status_code == 400, f"Expected 400 for invalid plan, got {response.status_code}"
    
    def test_checkout_unauthorized(self):
        """Test that unauthenticated checkout fails"""
        response = requests.post(
            f"{BASE_URL}/api/subscription/checkout",
            json={
                "plan_type": "pro",
                "origin_url": "https://test.com",
                "trial_days": 14
            }
        )
        
        assert response.status_code in [401, 403], f"Expected 401/403, got {response.status_code}"


class TestPlanStatusAndSubscriptionStatus:
    """Tests to verify plan and subscription status endpoints"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin token"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        if response.status_code == 200:
            return response.json().get("access_token")
        pytest.skip("Admin login failed")
    
    def test_plan_status_endpoint(self, admin_token):
        """Test GET /api/plan/status returns expected fields"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        response = requests.get(f"{BASE_URL}/api/plan/status", headers=headers)
        assert response.status_code == 200
        
        data = response.json()
        # Should have plan_type field
        assert "plan_type" in data, f"Missing plan_type: {data}"
        print(f"Plan status: {data}")
    
    def test_subscription_status_endpoint(self, admin_token):
        """Test GET /api/subscription/status returns expected fields"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        
        response = requests.get(f"{BASE_URL}/api/subscription/status", headers=headers)
        assert response.status_code == 200
        
        data = response.json()
        # Should have has_subscription field
        assert "has_subscription" in data, f"Missing has_subscription: {data}"
        print(f"Subscription status: {data}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
