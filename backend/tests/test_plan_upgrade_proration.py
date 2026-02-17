"""
Test Plan Upgrade Proration - Critical Bug Fix Tests
Tests for prorated plan upgrades charging proportional difference for remaining days.
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
ADMIN_EMAIL = "admin@test.com"
ADMIN_PASSWORD = "admin123"
SUPER_ADMIN_USER = "admin_master"
SUPER_ADMIN_PASSWORD = "admin123"


class TestPlanStatus:
    """Test /api/plan/status endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin authentication token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200, f"Admin login failed: {response.text}"
        return response.json().get("access_token")
    
    def test_plan_status_returns_current_plan(self, admin_token):
        """Test that /api/plan/status returns current plan information"""
        response = requests.get(f"{BASE_URL}/api/plan/status", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        assert response.status_code == 200, f"Plan status failed: {response.text}"
        data = response.json()
        
        # Verify required fields
        assert "plan_type" in data
        assert "plan_name" in data
        assert "is_trial" in data
        assert "current_items" in data
        assert "current_customers" in data
        assert "current_users" in data
        assert "max_items" in data
        assert "max_customers" in data
        assert "max_users" in data
        
        print(f"Current plan: {data['plan_type']} - {data['plan_name']}")
        print(f"Is trial: {data['is_trial']}")
        return data


class TestPlanChangeCalculation:
    """Test /api/plan/change/calculate/{plan} endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin authentication token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200
        return response.json().get("access_token")
    
    def test_calculate_upgrade_to_enterprise(self, admin_token):
        """Test prorated calculation for upgrading to enterprise"""
        response = requests.get(f"{BASE_URL}/api/plan/change/calculate/enterprise", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        assert response.status_code == 200, f"Calculate failed: {response.text}"
        data = response.json()
        
        # Verify required fields for proration calculation
        assert "current_plan" in data
        assert "new_plan" in data
        assert "days_remaining" in data, "days_remaining field missing"
        assert "credit_amount" in data, "credit_amount field missing"
        assert "prorate_amount" in data, "prorate_amount field missing"
        assert "amount_to_pay" in data, "amount_to_pay field missing"
        assert "is_upgrade" in data
        assert "can_change" in data
        assert "blockers" in data
        
        print(f"\n=== Upgrade to Enterprise Calculation ===")
        print(f"Current plan: {data.get('current_plan')} ({data.get('current_plan_name', 'N/A')})")
        print(f"New plan: {data.get('new_plan')} ({data.get('new_plan_name', 'N/A')})")
        print(f"Days remaining: {data['days_remaining']}")
        print(f"Credit amount: {data['credit_amount']} EUR")
        print(f"Prorate amount: {data['prorate_amount']} EUR")
        print(f"Amount to pay: {data['amount_to_pay']} EUR")
        print(f"Is upgrade: {data['is_upgrade']}")
        print(f"Can change: {data['can_change']}")
        
        # If current plan is not trial, verify proration logic
        if data['current_plan'] != 'trial':
            assert data['days_remaining'] >= 0, "Days remaining should be non-negative"
            assert data['credit_amount'] >= 0, "Credit amount should be non-negative"
            assert data['prorate_amount'] >= 0, "Prorate amount should be non-negative"
            
            # For upgrade, amount_to_pay = prorate_amount - credit_amount
            if data['is_upgrade']:
                expected = max(0, round(data['prorate_amount'] - data['credit_amount'], 2))
                # Allow small floating point differences
                assert abs(data['amount_to_pay'] - expected) < 0.01, \
                    f"Amount to pay {data['amount_to_pay']} != expected {expected}"
        
        return data
    
    def test_calculate_downgrade_to_basic(self, admin_token):
        """Test calculation for downgrade shows 0 amount_to_pay"""
        # First get current plan
        status_response = requests.get(f"{BASE_URL}/api/plan/status", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        current_plan = status_response.json().get("plan_type", "trial")
        
        response = requests.get(f"{BASE_URL}/api/plan/change/calculate/basic", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        assert response.status_code == 200, f"Calculate failed: {response.text}"
        data = response.json()
        
        print(f"\n=== Downgrade to Basic Calculation ===")
        print(f"Current plan: {data.get('current_plan')}")
        print(f"Amount to pay: {data['amount_to_pay']} EUR")
        print(f"Is upgrade: {data['is_upgrade']}")
        
        # If current plan is higher than basic, this should be a downgrade
        plan_order = {"trial": 0, "basic": 1, "pro": 2, "enterprise": 3}
        if plan_order.get(current_plan, 0) > plan_order["basic"]:
            # Downgrade should result in 0 amount to pay (or negative credit)
            assert data['amount_to_pay'] == 0, \
                f"Downgrade should have 0 amount_to_pay, got {data['amount_to_pay']}"
            assert data['is_upgrade'] == False, "Should be marked as downgrade"
        
        return data


class TestPlanUpgradeEndpoint:
    """Test /api/plan/upgrade endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin authentication token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200
        return response.json().get("access_token")
    
    def test_upgrade_to_enterprise_returns_checkout_url(self, admin_token):
        """Test that upgrading to enterprise returns requires_payment and checkout_url"""
        # Get current plan first
        status_response = requests.get(f"{BASE_URL}/api/plan/status", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        current_plan = status_response.json().get("plan_type")
        
        # Skip if already on enterprise
        if current_plan == "enterprise":
            pytest.skip("Already on enterprise plan")
        
        response = requests.post(f"{BASE_URL}/api/plan/upgrade", 
            json={
                "new_plan_type": "enterprise",
                "origin_url": BASE_URL
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should succeed or return blockers
        assert response.status_code in [200, 400], f"Upgrade failed: {response.text}"
        data = response.json()
        
        print(f"\n=== Upgrade to Enterprise Response ===")
        print(f"Response: {data}")
        
        if response.status_code == 200:
            # For upgrades requiring payment
            if data.get("requires_payment"):
                assert "checkout_url" in data, "checkout_url missing for upgrade requiring payment"
                assert data["checkout_url"].startswith("https://checkout.stripe.com"), \
                    f"Invalid checkout URL: {data.get('checkout_url')}"
                assert "session_id" in data, "session_id missing"
                assert "amount_to_pay" in data, "amount_to_pay missing"
                assert "calculation" in data, "calculation details missing"
                print(f"Checkout URL: {data['checkout_url'][:80]}...")
                print(f"Amount to pay: {data['amount_to_pay']} EUR")
            else:
                # No payment needed (downgrade)
                assert data.get("success") == True
                print(f"Plan changed without payment: {data.get('message')}")
        else:
            # Check for blockers
            if "blockers" in data.get("detail", {}):
                print(f"Blockers: {data['detail']['blockers']}")
        
        return data
    
    def test_downgrade_to_basic_requires_no_payment(self, admin_token):
        """Test that downgrading to basic returns requires_payment=false"""
        # Get current plan first
        status_response = requests.get(f"{BASE_URL}/api/plan/status", headers={
            "Authorization": f"Bearer {admin_token}"
        })
        current_plan = status_response.json().get("plan_type")
        
        # Skip if on basic or trial
        if current_plan in ["basic", "trial"]:
            pytest.skip(f"Already on {current_plan} plan, can't downgrade further")
        
        response = requests.post(f"{BASE_URL}/api/plan/upgrade", 
            json={
                "new_plan_type": "basic",
                "origin_url": BASE_URL
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Could succeed or have blockers
        print(f"\n=== Downgrade to Basic Response ===")
        print(f"Status: {response.status_code}")
        print(f"Response: {response.json()}")
        
        if response.status_code == 200:
            data = response.json()
            # Downgrade should not require payment
            assert data.get("requires_payment") == False, \
                "Downgrade should not require payment"
            assert data.get("success") == True
        
        return response.json()


class TestSubscriptionVerify:
    """Test /api/subscription/verify/{session_id} endpoint"""
    
    @pytest.fixture
    def admin_token(self):
        """Get admin authentication token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200
        return response.json().get("access_token")
    
    def test_verify_invalid_session_handles_gracefully(self, admin_token):
        """Test that verifying an invalid session ID handles gracefully"""
        invalid_session = "cs_invalid_session_12345"
        
        response = requests.get(f"{BASE_URL}/api/subscription/verify/{invalid_session}", 
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        print(f"\n=== Verify Invalid Session Response ===")
        print(f"Status: {response.status_code}")
        print(f"Response: {response.json()}")
        
        # Should return 200 with pending status, not crash
        assert response.status_code == 200, \
            f"Should handle gracefully, got {response.status_code}: {response.text}"
        
        data = response.json()
        # Should return pending/error status, not crash
        assert "status" in data or "payment_status" in data
        
        return data


class TestAvailablePlans:
    """Test /api/plan/available endpoint"""
    
    def test_get_available_plans(self):
        """Test that available plans endpoint returns all plans"""
        response = requests.get(f"{BASE_URL}/api/plan/available")
        assert response.status_code == 200, f"Failed: {response.text}"
        data = response.json()
        
        assert "plans" in data
        plans = data["plans"]
        
        # Should have 3 plans
        assert len(plans) >= 3, f"Expected at least 3 plans, got {len(plans)}"
        
        plan_ids = [p["id"] for p in plans]
        assert "basic" in plan_ids
        assert "pro" in plan_ids
        assert "enterprise" in plan_ids
        
        print(f"\n=== Available Plans ===")
        for plan in plans:
            print(f"- {plan['id']}: {plan['name']} - {plan['price']} EUR/year")
        
        return data


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
