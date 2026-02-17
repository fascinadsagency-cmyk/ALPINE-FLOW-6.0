"""
Backend API Test Suite - Post-Refactoring Validation
Tests all API endpoints after the server.py refactoring to route modules.

Covers:
- Authentication (auth.py)
- Customers (customers.py)
- Inventory - items, item-types, tariffs, packs (inventory.py)
- Rentals (rentals.py)
- Cash register (cash.py)
- Dashboard and reports (dashboard.py)
- Maintenance (maintenance.py)
- Settings (settings.py)
- Billing (billing.py)
- Sources (sources.py)
- Super admin (superadmin.py)
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
ADMIN_EMAIL = "admin@test.com"
ADMIN_PASSWORD = "admin123"
SUPER_ADMIN_USERNAME = "admin_master"
SUPER_ADMIN_PASSWORD = "admin123"


class TestHealthAndBasics:
    """Basic health check and root endpoints"""
    
    def test_health_check(self):
        """GET /api/health - Health check endpoint"""
        response = requests.get(f"{BASE_URL}/api/health")
        assert response.status_code == 200, f"Health check failed: {response.text}"
        data = response.json()
        assert data.get("status") == "healthy"
        print(f"✅ Health check passed: {data}")
    
    def test_root_endpoint(self):
        """GET /api/ - Root endpoint"""
        response = requests.get(f"{BASE_URL}/api/")
        assert response.status_code == 200, f"Root endpoint failed: {response.text}"
        data = response.json()
        assert "message" in data
        print(f"✅ Root endpoint passed: {data}")


class TestAuthentication:
    """Test authentication endpoints from routes/auth.py"""
    
    def test_admin_login(self):
        """POST /api/auth/login - Admin user login"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        assert response.status_code == 200, f"Admin login failed: {response.text}"
        data = response.json()
        assert "access_token" in data, "Missing access_token in response"
        assert "user" in data, "Missing user in response"
        assert data["user"]["role"] in ["admin", "super_admin"], f"Unexpected role: {data['user']['role']}"
        print(f"✅ Admin login passed: user={data['user']['username']}, role={data['user']['role']}")
        return data["access_token"]
    
    def test_super_admin_login(self):
        """POST /api/auth/login - Super admin login"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": SUPER_ADMIN_USERNAME,
            "password": SUPER_ADMIN_PASSWORD
        })
        assert response.status_code == 200, f"Super admin login failed: {response.text}"
        data = response.json()
        assert "access_token" in data, "Missing access_token"
        assert data["user"]["role"] == "super_admin", f"Expected super_admin role, got: {data['user']['role']}"
        print(f"✅ Super admin login passed: user={data['user']['username']}")
        return data["access_token"]
    
    def test_login_invalid_credentials(self):
        """POST /api/auth/login - Invalid credentials should fail"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "invalid@test.com",
            "password": "wrongpassword"
        })
        assert response.status_code == 401, f"Expected 401 for invalid credentials, got: {response.status_code}"
        print("✅ Invalid login correctly rejected with 401")
    
    def test_auth_me(self, admin_token):
        """GET /api/auth/me - Get current user profile"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/auth/me", headers=headers)
        assert response.status_code == 200, f"Auth/me failed: {response.text}"
        data = response.json()
        assert "id" in data
        assert "username" in data
        assert "role" in data
        print(f"✅ Auth/me passed: {data['username']}")


class TestDashboard:
    """Test dashboard endpoints from routes/dashboard.py"""
    
    def test_dashboard(self, admin_token):
        """GET /api/dashboard - Dashboard data"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=headers)
        assert response.status_code == 200, f"Dashboard failed: {response.text}"
        data = response.json()
        assert "stats" in data
        assert "alerts" in data
        print(f"✅ Dashboard passed: stats={data['stats'].keys()}")
    
    def test_reports_stats(self, admin_token):
        """GET /api/reports/stats - Report statistics"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/reports/stats", headers=headers)
        assert response.status_code == 200, f"Reports stats failed: {response.text}"
        data = response.json()
        assert "today_rentals" in data
        assert "revenue_today" in data
        print(f"✅ Reports stats passed: today_rentals={data['today_rentals']}, revenue={data['revenue_today']}")
    
    def test_dashboard_returns_control(self, admin_token):
        """GET /api/dashboard/returns-control - Returns control data"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/dashboard/returns-control", headers=headers)
        assert response.status_code == 200, f"Returns control failed: {response.text}"
        data = response.json()
        assert "total_pending" in data
        print(f"✅ Returns control passed: pending={data['total_pending']}")
    
    def test_dashboard_analytics(self, admin_token):
        """GET /api/dashboard/analytics - Analytics data"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/dashboard/analytics?period=week", headers=headers)
        assert response.status_code == 200, f"Analytics failed: {response.text}"
        data = response.json()
        assert "weekly_calendar" in data
        print(f"✅ Analytics passed: calendar days={len(data['weekly_calendar'])}")
    
    def test_lookup(self, admin_token):
        """GET /api/lookup/{code} - Global lookup"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/lookup/SKI", headers=headers)
        assert response.status_code == 200, f"Lookup failed: {response.text}"
        data = response.json()
        assert "found" in data
        print(f"✅ Lookup passed: found={data['found']}")


class TestInventory:
    """Test inventory endpoints from routes/inventory.py"""
    
    def test_get_items(self, admin_token):
        """GET /api/items - List items"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/items?limit=10", headers=headers)
        assert response.status_code == 200, f"Get items failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get items passed: count={len(data)}")
    
    def test_get_item_types(self, admin_token):
        """GET /api/item-types - List item types"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/item-types", headers=headers)
        assert response.status_code == 200, f"Get item types failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get item types passed: count={len(data)}")
    
    def test_get_tariffs(self, admin_token):
        """GET /api/tariffs - List tariffs"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/tariffs", headers=headers)
        assert response.status_code == 200, f"Get tariffs failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get tariffs passed: count={len(data)}")
    
    def test_get_packs(self, admin_token):
        """GET /api/packs - List packs"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/packs", headers=headers)
        assert response.status_code == 200, f"Get packs failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get packs passed: count={len(data)}")
    
    def test_items_stats(self, admin_token):
        """GET /api/items/stats - Item statistics"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/items/stats", headers=headers)
        assert response.status_code == 200, f"Items stats failed: {response.text}"
        data = response.json()
        print(f"✅ Items stats passed: {data}")


class TestCustomers:
    """Test customer endpoints from routes/customers.py"""
    
    def test_get_customers(self, admin_token):
        """GET /api/customers - List customers"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/customers?limit=10", headers=headers)
        assert response.status_code == 200, f"Get customers failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get customers passed: count={len(data)}")


class TestRentals:
    """Test rental endpoints from routes/rentals.py"""
    
    def test_get_rentals(self, admin_token):
        """GET /api/rentals - List rentals"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/rentals?limit=5", headers=headers)
        assert response.status_code == 200, f"Get rentals failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get rentals passed: count={len(data)}")
    
    def test_pending_returns(self, admin_token):
        """GET /api/rentals/pending/returns - Pending returns"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=headers)
        assert response.status_code == 200, f"Pending returns failed: {response.text}"
        data = response.json()
        # Response is a dict with 'today' and 'other_days' lists
        assert isinstance(data, dict), f"Expected dict, got {type(data)}"
        assert "today" in data or "other_days" in data, "Missing expected keys"
        print(f"✅ Pending returns passed: today={len(data.get('today', []))}, other={len(data.get('other_days', []))}")


class TestCash:
    """Test cash register endpoints from routes/cash.py"""
    
    def test_active_session(self, admin_token):
        """GET /api/cash/sessions/active - Active cash session"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=headers)
        # Can be 200 (session exists) or 404 (no session)
        assert response.status_code in [200, 404], f"Active session failed: {response.text}"
        print(f"✅ Active session check passed: status={response.status_code}")
    
    def test_cash_closings(self, admin_token):
        """GET /api/cash/closings - Cash closings history"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/cash/closings?limit=5", headers=headers)
        assert response.status_code == 200, f"Cash closings failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Cash closings passed: count={len(data)}")
    
    def test_cash_summary(self, admin_token):
        """GET /api/cash/summary - Cash summary"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/cash/summary", headers=headers)
        assert response.status_code == 200, f"Cash summary failed: {response.text}"
        data = response.json()
        print(f"✅ Cash summary passed")


class TestSources:
    """Test sources endpoints from routes/sources.py"""
    
    def test_get_sources(self, admin_token):
        """GET /api/sources - List sources/proveedores"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/sources", headers=headers)
        assert response.status_code == 200, f"Get sources failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get sources passed: count={len(data)}")


class TestMaintenance:
    """Test maintenance endpoints from routes/maintenance.py"""
    
    def test_get_maintenance(self, admin_token):
        """GET /api/maintenance - Maintenance items"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/maintenance", headers=headers)
        assert response.status_code == 200, f"Get maintenance failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get maintenance passed: count={len(data)}")
    
    def test_external_repairs(self, admin_token):
        """GET /api/external-repairs - External repairs"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/external-repairs", headers=headers)
        assert response.status_code == 200, f"External repairs failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ External repairs passed: count={len(data)}")


class TestSettings:
    """Test settings endpoints from routes/settings.py"""
    
    def test_get_settings(self, admin_token):
        """GET /api/settings - Store settings"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/settings", headers=headers)
        assert response.status_code == 200, f"Get settings failed: {response.text}"
        data = response.json()
        print(f"✅ Get settings passed")


class TestBilling:
    """Test billing endpoints from routes/billing.py"""
    
    def test_billing_data(self, admin_token):
        """GET /api/billing/data - Billing data"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/billing/data", headers=headers)
        assert response.status_code == 200, f"Billing data failed: {response.text}"
        data = response.json()
        print(f"✅ Billing data passed")
    
    def test_plan_status(self, admin_token):
        """GET /api/plan/status - Plan status"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/plan/status", headers=headers)
        assert response.status_code == 200, f"Plan status failed: {response.text}"
        data = response.json()
        print(f"✅ Plan status passed")


class TestSuperAdmin:
    """Test super admin endpoints from routes/superadmin.py"""
    
    def test_get_stores(self, super_admin_token):
        """GET /api/stores - List all stores (super admin)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/stores", headers=headers)
        assert response.status_code == 200, f"Get stores failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Get stores passed: count={len(data)}")
    
    def test_get_plans(self, super_admin_token):
        """GET /api/plans - List all plans (super admin)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/plans", headers=headers)
        assert response.status_code == 200, f"Get plans failed: {response.text}"
        data = response.json()
        assert "plans" in data
        print(f"✅ Get plans passed: plans={list(data['plans'].keys())}")
    
    def test_fiscal_data(self, super_admin_token):
        """GET /api/admin/fiscal-data - Fiscal data (super admin)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/admin/fiscal-data", headers=headers)
        assert response.status_code == 200, f"Fiscal data failed: {response.text}"
        data = response.json()
        print(f"✅ Fiscal data passed")
    
    def test_email_templates(self, super_admin_token):
        """GET /api/admin/email-templates - Email templates (super admin)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/admin/email-templates", headers=headers)
        assert response.status_code == 200, f"Email templates failed: {response.text}"
        data = response.json()
        assert "templates" in data
        print(f"✅ Email templates passed: count={len(data['templates'])}")
    
    def test_help_videos(self, admin_token):
        """GET /api/help/videos - Help videos"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/help/videos", headers=headers)
        assert response.status_code == 200, f"Help videos failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Help videos passed: count={len(data)}")
    
    def test_help_faqs(self, admin_token):
        """GET /api/help/faqs - Help FAQs (correct endpoint - plural)"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/help/faqs", headers=headers)
        assert response.status_code == 200, f"Help FAQs failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Help FAQs passed: count={len(data)}")
    
    def test_team_members(self, admin_token):
        """GET /api/team/members - Team members"""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = requests.get(f"{BASE_URL}/api/team/members", headers=headers)
        assert response.status_code == 200, f"Team members failed: {response.text}"
        data = response.json()
        assert isinstance(data, list)
        print(f"✅ Team members passed: count={len(data)}")


# ==================== PYTEST FIXTURES ====================

@pytest.fixture(scope="class")
def admin_token():
    """Get admin authentication token"""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": ADMIN_EMAIL,
        "password": ADMIN_PASSWORD
    })
    if response.status_code != 200:
        pytest.skip(f"Admin login failed: {response.text}")
    return response.json()["access_token"]


@pytest.fixture(scope="class")
def super_admin_token():
    """Get super admin authentication token"""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": SUPER_ADMIN_USERNAME,
        "password": SUPER_ADMIN_PASSWORD
    })
    if response.status_code != 200:
        pytest.skip(f"Super admin login failed: {response.text}")
    return response.json()["access_token"]


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
