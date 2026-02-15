"""
Test module for Undo Return functionality
Tests for:
- GET /api/rentals/recent/completed - list recently completed returns (last 12h)
- POST /api/rentals/{id}/undo-return - revert a return back to active rental
"""
import pytest
import requests
import os
from datetime import datetime, timedelta

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
TEST_CREDENTIALS = {
    "username": "admin@test.com",
    "password": "admin123"
}


@pytest.fixture(scope="module")
def auth_token():
    """Get authentication token"""
    response = requests.post(f"{BASE_URL}/api/auth/login", json=TEST_CREDENTIALS)
    assert response.status_code == 200, f"Login failed: {response.text}"
    return response.json()["access_token"]


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    """Get auth headers"""
    return {"Authorization": f"Bearer {auth_token}"}


class TestRecentCompletedReturns:
    """Tests for GET /api/rentals/recent/completed endpoint"""
    
    def test_endpoint_accessible(self, auth_headers):
        """Test that the endpoint is accessible with auth"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/recent/completed",
            headers=auth_headers
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
    def test_returns_list(self, auth_headers):
        """Test that endpoint returns a list"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/recent/completed",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list), f"Expected list, got {type(data)}"
        
    def test_return_has_required_fields(self, auth_headers):
        """Test that each return has required fields"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/recent/completed",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        
        # If there are recent returns, check their structure
        if len(data) > 0:
            rental = data[0]
            required_fields = ["id", "customer_name", "items", "has_cash_movement"]
            for field in required_fields:
                assert field in rental, f"Missing field: {field}"
            print(f"Found {len(data)} recent returns")
            print(f"First return: {rental.get('customer_name')} - {len(rental.get('items', []))} items")
        else:
            print("No recent returns found (expected if no returns in last 12h)")
            
    def test_cash_movement_info(self, auth_headers):
        """Test that cash movement info is included"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/recent/completed",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        
        if len(data) > 0:
            rental = data[0]
            assert "has_cash_movement" in rental
            assert "cash_movement_total" in rental
            assert isinstance(rental["has_cash_movement"], bool)
            print(f"Has cash movement: {rental['has_cash_movement']}, Total: {rental.get('cash_movement_total')}")

    def test_requires_authentication(self):
        """Test that endpoint requires authentication"""
        response = requests.get(f"{BASE_URL}/api/rentals/recent/completed")
        assert response.status_code in [401, 403], f"Expected 401/403 without auth, got {response.status_code}"


class TestUndoReturn:
    """Tests for POST /api/rentals/{id}/undo-return endpoint"""
    
    def test_undo_nonexistent_rental(self, auth_headers):
        """Test undo on non-existent rental returns 404"""
        response = requests.post(
            f"{BASE_URL}/api/rentals/nonexistent-id-12345/undo-return",
            json={"confirm_cash_adjustment": False},
            headers=auth_headers
        )
        assert response.status_code == 404, f"Expected 404, got {response.status_code}: {response.text}"
        
    def test_undo_requires_authentication(self):
        """Test that undo endpoint requires authentication"""
        response = requests.post(
            f"{BASE_URL}/api/rentals/some-id/undo-return",
            json={"confirm_cash_adjustment": False}
        )
        assert response.status_code in [401, 403], f"Expected 401/403 without auth, got {response.status_code}"
    
    def test_undo_active_rental_fails(self, auth_headers):
        """Test that trying to undo an active rental fails"""
        # First get an active rental
        response = requests.get(
            f"{BASE_URL}/api/rentals/pending/returns",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        
        # Try to undo an active rental (should fail)
        active_rentals = data.get("today", []) + data.get("other_days", [])
        if active_rentals:
            rental_id = active_rentals[0]["id"]
            response = requests.post(
                f"{BASE_URL}/api/rentals/{rental_id}/undo-return",
                json={"confirm_cash_adjustment": False},
                headers=auth_headers
            )
            # Should fail because rental is not "returned" status
            assert response.status_code == 400, f"Expected 400 for active rental, got {response.status_code}"
            print(f"Correctly rejected undo on active rental")
        else:
            pytest.skip("No active rentals to test with")

    def test_undo_recent_return_workflow(self, auth_headers):
        """Test the complete undo workflow with a recent return"""
        # Get recent completed returns
        response = requests.get(
            f"{BASE_URL}/api/rentals/recent/completed",
            headers=auth_headers
        )
        assert response.status_code == 200
        recent_returns = response.json()
        
        if not recent_returns:
            pytest.skip("No recent returns available to test undo")
            
        # Get the first recent return
        rental = recent_returns[0]
        rental_id = rental["id"]
        customer_name = rental.get("customer_name", "Unknown")
        
        print(f"Testing undo for: {customer_name} ({rental_id[:8]})")
        
        # If has cash movements, we need to confirm
        confirm_cash = rental.get("has_cash_movement", False)
        
        # Try to undo
        response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/undo-return",
            json={"confirm_cash_adjustment": confirm_cash},
            headers=auth_headers
        )
        
        # Could succeed (200) or fail if items are unavailable (400)
        if response.status_code == 200:
            data = response.json()
            assert data.get("success") == True
            print(f"Successfully undid return for {customer_name}")
            
            # Verify rental is now active
            verify_response = requests.get(
                f"{BASE_URL}/api/rentals/{rental_id}",
                headers=auth_headers
            )
            if verify_response.status_code == 200:
                updated_rental = verify_response.json()
                assert updated_rental["status"] == "active", f"Expected status 'active', got '{updated_rental['status']}'"
                print(f"Verified rental is now active")
                
        elif response.status_code == 400:
            error_detail = response.json().get("detail", {})
            if isinstance(error_detail, dict) and error_detail.get("code") == "ITEMS_UNAVAILABLE":
                print(f"Undo blocked - items not available: {error_detail.get('items', [])}")
            else:
                print(f"Undo blocked: {error_detail}")
        else:
            pytest.fail(f"Unexpected status code: {response.status_code}: {response.text}")


class TestPendingReturnsEndpoint:
    """Test the pending returns endpoint that shows active rentals"""
    
    def test_pending_returns_accessible(self, auth_headers):
        """Test pending returns endpoint works"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/pending/returns",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        
        assert "today" in data, "Missing 'today' key"
        assert "other_days" in data, "Missing 'other_days' key"
        
        print(f"Pending today: {len(data['today'])}")
        print(f"Pending other days: {len(data['other_days'])}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
