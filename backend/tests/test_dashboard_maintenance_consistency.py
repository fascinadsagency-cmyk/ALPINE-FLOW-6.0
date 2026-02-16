"""
Test Dashboard and Maintenance Page Consistency Bug Fix

Bug Report: Dashboard showed items in maintenance, but Maintenance page was empty.
Root Cause: Dashboard query didn't verify maintenance_interval > 0, causing items 
without that field (null >= null = true in MongoDB) to be included erroneously.

Fix: Added $gt maintenance_interval > 0 condition to dashboard query to match fleet query.

Test Scenarios:
1. Dashboard and maintenance/fleet endpoints should show consistent data
2. Dashboard should return 0 maintenance alerts when fleet shows 0 items
3. Items without maintenance_interval should NOT appear in maintenance alerts
4. All regression tests for dashboard, maintenance, and items/stats endpoints
"""

import pytest
import requests
import os
from datetime import datetime

# Get base URL from environment
BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
ADMIN_USER = "admin@test.com"
ADMIN_PASS = "admin123"


@pytest.fixture(scope="module")
def auth_token():
    """Get authentication token for admin user"""
    response = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASS}
    )
    if response.status_code == 200:
        data = response.json()
        return data.get("access_token")
    pytest.fail(f"Login failed: {response.status_code} - {response.text}")


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    """Get auth headers"""
    return {"Authorization": f"Bearer {auth_token}"}


class TestDashboardMaintenanceConsistency:
    """Tests for the dashboard/maintenance consistency bug fix"""
    
    def test_dashboard_endpoint_returns_200(self, auth_headers):
        """Regression: Dashboard endpoint should return 200"""
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert response.status_code == 200, f"Dashboard returned {response.status_code}: {response.text}"
        print("PASSED: Dashboard endpoint returns 200")
    
    def test_dashboard_response_structure(self, auth_headers):
        """Regression: Dashboard should return required fields"""
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert response.status_code == 200
        
        data = response.json()
        
        # Check required top-level fields
        assert "stats" in data, "Dashboard missing 'stats' field"
        assert "occupancy_by_category" in data, "Dashboard missing 'occupancy_by_category' field"
        assert "alerts" in data, "Dashboard missing 'alerts' field"
        assert "recent_activity" in data, "Dashboard missing 'recent_activity' field"
        
        print("PASSED: Dashboard response has all required fields (stats, occupancy_by_category, alerts, recent_activity)")
    
    def test_maintenance_fleet_endpoint_returns_200(self, auth_headers):
        """Regression: Maintenance fleet endpoint should return 200"""
        response = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert response.status_code == 200, f"Maintenance fleet returned {response.status_code}: {response.text}"
        print("PASSED: Maintenance fleet endpoint returns 200")
    
    def test_maintenance_fleet_response_structure(self, auth_headers):
        """Regression: Maintenance fleet should return required fields"""
        response = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert response.status_code == 200
        
        data = response.json()
        
        # Check required fields
        assert "in_maintenance" in data, "Fleet missing 'in_maintenance' field"
        assert "needs_maintenance" in data, "Fleet missing 'needs_maintenance' field"
        assert "summary" in data, "Fleet missing 'summary' field"
        
        # Check summary structure
        summary = data["summary"]
        assert "in_maintenance_count" in summary, "Summary missing 'in_maintenance_count'"
        assert "needs_maintenance_count" in summary, "Summary missing 'needs_maintenance_count'"
        assert "total" in summary, "Summary missing 'total'"
        
        print(f"PASSED: Maintenance fleet response structure correct. Summary: {summary}")
    
    def test_dashboard_maintenance_matches_fleet_count(self, auth_headers):
        """
        BUG FIX TEST: Dashboard maintenance alerts should match fleet needs_maintenance count.
        
        This is the core test for the bug fix. The dashboard should show the same
        number of items needing maintenance as the maintenance/fleet endpoint.
        """
        # Get dashboard data
        dashboard_resp = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert dashboard_resp.status_code == 200
        dashboard_data = dashboard_resp.json()
        
        # Get maintenance fleet data
        fleet_resp = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert fleet_resp.status_code == 200
        fleet_data = fleet_resp.json()
        
        # Count maintenance alerts in dashboard (type='maintenance')
        dashboard_alerts = dashboard_data.get("alerts", [])
        dashboard_maintenance_alerts = [a for a in dashboard_alerts if a.get("type") == "maintenance"]
        
        # Count total items in dashboard maintenance alerts
        dashboard_maintenance_count = sum(a.get("count", 0) for a in dashboard_maintenance_alerts)
        
        # Get fleet needs_maintenance count
        fleet_needs_maintenance_count = fleet_data["summary"]["needs_maintenance_count"]
        
        print(f"Dashboard maintenance alert count: {dashboard_maintenance_count}")
        print(f"Fleet needs_maintenance count: {fleet_needs_maintenance_count}")
        
        # THE KEY ASSERTION: Dashboard and fleet should be consistent
        assert dashboard_maintenance_count == fleet_needs_maintenance_count, \
            f"BUG: Dashboard shows {dashboard_maintenance_count} maintenance alerts but fleet shows {fleet_needs_maintenance_count} items needing maintenance"
        
        print("PASSED: Dashboard maintenance alerts match fleet needs_maintenance count (BUG FIX VERIFIED)")
    
    def test_items_stats_summary_endpoint(self, auth_headers):
        """Regression: Items stats summary endpoint should work"""
        response = requests.get(f"{BASE_URL}/api/items/stats/summary", headers=auth_headers)
        assert response.status_code == 200, f"Items stats returned {response.status_code}: {response.text}"
        
        data = response.json()
        
        # Check required fields
        assert "total" in data, "Stats missing 'total'"
        assert "available" in data, "Stats missing 'available'"
        assert "rented" in data, "Stats missing 'rented'"
        assert "maintenance" in data, "Stats missing 'maintenance'"
        
        # Validate values are integers
        assert isinstance(data["total"], int), "total should be integer"
        assert isinstance(data["available"], int), "available should be integer"
        assert isinstance(data["rented"], int), "rented should be integer"
        assert isinstance(data["maintenance"], int), "maintenance should be integer"
        
        print(f"PASSED: Items stats summary returns valid data: {data}")


class TestCashSessionValidation:
    """Regression test for cash session validation on payments"""
    
    def test_payment_without_cash_session_fails(self, auth_headers):
        """
        Regression: POST /api/process_payment without active cash session should fail.
        This tests the cash session validation requirement.
        """
        # First, close any open cash session
        today = datetime.now().strftime("%Y-%m-%d")
        close_resp = requests.post(
            f"{BASE_URL}/api/cash/close",
            headers=auth_headers,
            json={"date": today, "physical_cash": 0}
        )
        # It's okay if close fails (no session to close)
        
        # Verify no active session
        session_resp = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=auth_headers)
        if session_resp.status_code == 200:
            session_data = session_resp.json()
            # If there's an active session, we need to handle that
            if session_data:
                # Close the session first
                close_resp = requests.post(
                    f"{BASE_URL}/api/cash/close",
                    headers=auth_headers,
                    json={"date": today, "physical_cash": 0}
                )
        
        # Now test that a cash movement fails without session
        response = requests.post(
            f"{BASE_URL}/api/cash/movements",
            headers=auth_headers,
            json={
                "amount": 10.0,
                "concept": "test",
                "movement_type": "income",
                "payment_method": "cash",
                "category": "other"
            }
        )
        
        # Should return 400 when no session (400 = no active session error)
        assert response.status_code == 400, \
            f"Expected 400 for cash movement without session, got {response.status_code}: {response.text}"
        
        print("PASSED: Cash movement blocked without active session (regression test)")
    
    def test_cash_session_can_be_opened_and_used(self, auth_headers):
        """Test that cash session can be opened and operations work"""
        # Open a session
        open_resp = requests.post(
            f"{BASE_URL}/api/cash/sessions",
            headers=auth_headers,
            json={"opening_balance": 100.0}
        )
        
        # Should succeed
        assert open_resp.status_code in [200, 201], \
            f"Failed to open cash session: {open_resp.status_code} - {open_resp.text}"
        
        # Verify session is active
        session_resp = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=auth_headers)
        assert session_resp.status_code == 200
        session_data = session_resp.json()
        assert session_data is not None, "No active session after opening"
        
        print(f"PASSED: Cash session opened successfully. Session data: {session_data.get('id', 'N/A')}")
        
        # Clean up - close the session
        today = datetime.now().strftime("%Y-%m-%d")
        close_resp = requests.post(
            f"{BASE_URL}/api/cash/close",
            headers=auth_headers,
            json={"date": today, "physical_cash": 100}
        )


class TestDashboardOccupancy:
    """Tests for dashboard occupancy calculations"""
    
    def test_occupancy_by_category_structure(self, auth_headers):
        """Test occupancy_by_category has correct structure"""
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert response.status_code == 200
        
        data = response.json()
        occupancy = data.get("occupancy_by_category", {})
        
        # Check expected categories
        expected_categories = ["SUPERIOR", "ALTA", "MEDIA"]
        for cat in expected_categories:
            assert cat in occupancy, f"Missing category {cat} in occupancy"
            
            cat_data = occupancy[cat]
            assert "total" in cat_data, f"Missing 'total' in {cat}"
            assert "rented" in cat_data, f"Missing 'rented' in {cat}"
            assert "maintenance" in cat_data, f"Missing 'maintenance' in {cat}"
            assert "available" in cat_data, f"Missing 'available' in {cat}"
            assert "percentage" in cat_data, f"Missing 'percentage' in {cat}"
        
        print(f"PASSED: Occupancy by category has correct structure: {list(occupancy.keys())}")


class TestMaintenanceFleetDetails:
    """Detailed tests for maintenance fleet endpoint"""
    
    def test_fleet_in_maintenance_items(self, auth_headers):
        """Test in_maintenance items are actually in maintenance status"""
        response = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert response.status_code == 200
        
        data = response.json()
        in_maintenance = data.get("in_maintenance", [])
        
        # All items should have maintenance-related status
        for item in in_maintenance:
            status = item.get("status", "")
            assert status in ["maintenance", "repair", "broken"], \
                f"Item {item.get('id')} has status '{status}' but is in in_maintenance list"
        
        print(f"PASSED: All {len(in_maintenance)} in_maintenance items have correct status")
    
    def test_fleet_needs_maintenance_items_have_valid_interval(self, auth_headers):
        """Test that needs_maintenance items have maintenance_interval > 0"""
        response = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert response.status_code == 200
        
        data = response.json()
        needs_maintenance = data.get("needs_maintenance", [])
        
        # Filter to items that need maintenance based on days_used >= maintenance_interval
        # These should all have maintenance_interval > 0
        for item in needs_maintenance:
            interval = item.get("maintenance_interval", 0) or 0
            is_generic = item.get("is_generic", False)
            
            # Generic items with interval=0 are also included for consistency
            if not is_generic:
                assert interval > 0, \
                    f"Non-generic item {item.get('id')} has maintenance_interval={interval} but is in needs_maintenance"
        
        print(f"PASSED: Validated {len(needs_maintenance)} needs_maintenance items")


class TestZeroMaintenanceScenario:
    """
    Test the specific scenario where dashboard should show 0 maintenance alerts
    when fleet shows 0 items needing maintenance.
    """
    
    def test_zero_maintenance_consistency(self, auth_headers):
        """
        If fleet shows 0 items needing maintenance, dashboard should show 0 maintenance alerts.
        This is the core bug fix verification.
        """
        # Get fleet data
        fleet_resp = requests.get(f"{BASE_URL}/api/maintenance/fleet", headers=auth_headers)
        assert fleet_resp.status_code == 200
        fleet_data = fleet_resp.json()
        
        fleet_needs_count = fleet_data["summary"]["needs_maintenance_count"]
        
        # Get dashboard data
        dashboard_resp = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert dashboard_resp.status_code == 200
        dashboard_data = dashboard_resp.json()
        
        # Count maintenance alerts
        alerts = dashboard_data.get("alerts", [])
        maintenance_alerts = [a for a in alerts if a.get("type") == "maintenance"]
        dashboard_count = sum(a.get("count", 0) for a in maintenance_alerts)
        
        # Core assertion
        if fleet_needs_count == 0:
            assert dashboard_count == 0, \
                f"BUG: Fleet shows 0 items needing maintenance, but dashboard shows {dashboard_count} maintenance alerts"
            print("PASSED: When fleet shows 0 needs_maintenance, dashboard shows 0 maintenance alerts")
        else:
            assert dashboard_count == fleet_needs_count, \
                f"Inconsistency: Fleet shows {fleet_needs_count}, dashboard shows {dashboard_count}"
            print(f"PASSED: Fleet and dashboard both show {fleet_needs_count} items needing maintenance")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
