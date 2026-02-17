"""
Test file for billing page bugs - iteration 70
Tests:
1. Plan cards button states (PLAN ACTUAL, UPGRADE, PLAN INFERIOR)
2. Badge positioning (POPULAR vs discount badge)
3. billing_locked functionality (Guardar button, input fields, warning message)
4. Plan comparison logic (plan_type matching)
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

class TestBillingAPIEndpoints:
    """Test billing-related API endpoints"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup - login and get token"""
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        
        # Login as admin@test.com (on PRO plan)
        login_response = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert login_response.status_code == 200, f"Login failed: {login_response.text}"
        data = login_response.json()
        self.token = data.get("access_token")
        assert self.token, "No access_token in login response"
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
    
    def test_plan_status_returns_current_plan(self):
        """Test that /plan/status returns the current plan_type"""
        response = self.session.get(f"{BASE_URL}/api/plan/status")
        assert response.status_code == 200
        
        data = response.json()
        assert "plan_type" in data, "plan_type not in response"
        assert data["plan_type"] == "pro", f"Expected plan_type 'pro', got '{data.get('plan_type')}'"
        assert "plan_name" in data, "plan_name not in response"
        print(f"✓ Current plan: {data['plan_type']} ({data.get('plan_name', 'N/A')})")
    
    def test_available_plans_returns_plan_ids(self):
        """Test that /plan/available returns plans with id field for matching"""
        response = self.session.get(f"{BASE_URL}/api/plan/available")
        assert response.status_code == 200
        
        data = response.json()
        assert "plans" in data, "plans not in response"
        plans = data["plans"]
        assert len(plans) == 3, f"Expected 3 plans, got {len(plans)}"
        
        # Verify each plan has required fields for UI matching
        for plan in plans:
            assert "id" in plan, f"Plan missing 'id' field: {plan}"
            assert "name" in plan, f"Plan missing 'name' field: {plan}"
            assert "price" in plan, f"Plan missing 'price' field: {plan}"
        
        plan_ids = [p["id"] for p in plans]
        assert "basic" in plan_ids, "basic plan not found"
        assert "pro" in plan_ids, "pro plan not found"
        assert "enterprise" in plan_ids, "enterprise plan not found"
        print(f"✓ Available plans: {plan_ids}")
    
    def test_plan_comparison_logic(self):
        """Test plan comparison - plan_type from API matches plan.id from available plans"""
        # Get current plan
        status_response = self.session.get(f"{BASE_URL}/api/plan/status")
        assert status_response.status_code == 200
        current_plan_type = status_response.json().get("plan_type")
        
        # Get available plans
        plans_response = self.session.get(f"{BASE_URL}/api/plan/available")
        assert plans_response.status_code == 200
        plans = plans_response.json().get("plans", [])
        
        # Verify the current plan_type matches exactly one plan.id
        matching_plans = [p for p in plans if p["id"] == current_plan_type]
        assert len(matching_plans) == 1, f"Expected exactly 1 matching plan, got {len(matching_plans)}"
        print(f"✓ Plan comparison: plan_type '{current_plan_type}' matches plan.id correctly")
    
    def test_billing_data_returns_billing_locked(self):
        """Test that /billing/data returns billing_locked field"""
        response = self.session.get(f"{BASE_URL}/api/billing/data")
        assert response.status_code == 200
        
        data = response.json()
        assert "billing_locked" in data, "billing_locked not in response"
        print(f"✓ billing_locked value: {data['billing_locked']}")
    
    def test_billing_data_fields(self):
        """Test that /billing/data returns all fiscal data fields"""
        response = self.session.get(f"{BASE_URL}/api/billing/data")
        assert response.status_code == 200
        
        data = response.json()
        expected_fields = ["company_name", "cif_nif", "address", "city", "postal_code", "country"]
        
        for field in expected_fields:
            assert field in data, f"Field '{field}' not in billing data response"
        
        print(f"✓ All billing data fields present")
    
    def test_plan_upgrade_calculation_for_higher_plan(self):
        """Test upgrade calculation from PRO to Enterprise"""
        response = self.session.get(f"{BASE_URL}/api/plan/change/calculate/enterprise")
        assert response.status_code == 200
        
        data = response.json()
        assert "current_plan" in data, "current_plan not in response"
        assert "new_plan" in data, "new_plan not in response"
        assert "is_upgrade" in data, "is_upgrade not in response"
        assert data["is_upgrade"] == True, "PRO to Enterprise should be an upgrade"
        assert data["current_plan"] == "pro", f"Expected current_plan 'pro', got '{data.get('current_plan')}'"
        assert data["new_plan"] == "enterprise", f"Expected new_plan 'enterprise', got '{data.get('new_plan')}'"
        print(f"✓ Upgrade calculation: amount_to_pay = {data.get('amount_to_pay', 0)}€")
    
    def test_plan_downgrade_calculation_for_lower_plan(self):
        """Test downgrade calculation from PRO to Basic"""
        response = self.session.get(f"{BASE_URL}/api/plan/change/calculate/basic")
        assert response.status_code == 200
        
        data = response.json()
        assert "is_upgrade" in data, "is_upgrade not in response"
        # Basic (950€) < PRO (1450€), so this is NOT an upgrade
        assert data["is_upgrade"] == False, "PRO to Basic should NOT be an upgrade"
        print(f"✓ Downgrade to basic: is_upgrade = {data['is_upgrade']}")


class TestBillingLockedBehavior:
    """Test billing_locked behavior with MongoDB manipulation"""
    
    def setup_method(self):
        """Setup - login and get token"""
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        
        login_response = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert login_response.status_code == 200
        data = login_response.json()
        self.token = data.get("access_token")
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
    
    def test_billing_update_blocked_when_locked(self):
        """Test that PUT /billing/data is blocked when billing_locked=true"""
        from pymongo import MongoClient
        client = MongoClient('mongodb://localhost:27017')
        db = client['test_database']
        
        try:
            # Set billing_locked to true
            db.stores.update_one({'store_id': 1}, {'$set': {'billing_locked': True}})
            
            # Try to update billing data - should fail with 403
            response = self.session.put(f"{BASE_URL}/api/billing/data", json={
                "company_name": "Test Update Blocked"
            })
            
            # Should return 403 Forbidden when billing_locked is true
            assert response.status_code == 403, f"Expected 403 when billing_locked=true, got {response.status_code}"
            print("✓ PUT /billing/data correctly blocked when billing_locked=true")
            
        finally:
            # Reset billing_locked to false
            db.stores.update_one({'store_id': 1}, {'$set': {'billing_locked': False}})
            client.close()


class TestPlanRecommendedBadge:
    """Test that the POPULAR badge is correctly configured"""
    
    def setup_method(self):
        """Setup - get available plans"""
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
    
    def test_pro_plan_has_recommended_flag(self):
        """Test that PRO plan has recommended: true"""
        response = self.session.get(f"{BASE_URL}/api/plan/available")
        assert response.status_code == 200
        
        data = response.json()
        plans = data.get("plans", [])
        
        pro_plan = next((p for p in plans if p["id"] == "pro"), None)
        assert pro_plan is not None, "PRO plan not found"
        assert pro_plan.get("recommended") == True, "PRO plan should have recommended=true"
        
        # Check that other plans don't have recommended flag
        for plan in plans:
            if plan["id"] != "pro":
                recommended = plan.get("recommended", False)
                assert recommended == False, f"{plan['id']} should not have recommended=true"
        
        print("✓ Only PRO plan has recommended=true for POPULAR badge")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
