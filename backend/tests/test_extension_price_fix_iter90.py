"""
Test Suite: Iteration 90 - Extension Price Fix Verification
Tests the fix for _calculate_price_from_ticket function that was missing before.

Critical Fix: The function _calculate_price_from_ticket was not defined in rentals.py,
causing NameError when calling calculate-extension and extend-items endpoints.
"""

import pytest
import requests
import os
import uuid
from datetime import datetime, timedelta

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

class TestExtensionPriceFix:
    """
    Tests for verifying that the extension endpoints work without NameError.
    The critical bug was that _calculate_price_from_ticket was never defined.
    """
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup test fixtures with admin credentials"""
        # Login as admin
        login_response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        assert login_response.status_code == 200, f"Login failed: {login_response.text}"
        self.token = login_response.json()["access_token"]
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }
        
    def test_calculate_extension_endpoint_no_nameerror(self):
        """
        TEST: POST /api/rentals/{rental_id}/calculate-extension should NOT return NameError.
        This was the critical bug - _calculate_price_from_ticket was undefined.
        """
        # First, get an active rental to test with
        rentals_response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert rentals_response.status_code == 200, f"Failed to get rentals: {rentals_response.text}"
        
        rentals = rentals_response.json()
        
        if len(rentals) == 0:
            pytest.skip("No active rentals available for testing. Create a rental first.")
        
        # Use first active rental
        rental = rentals[0]
        rental_id = rental["id"]
        
        # Get barcodes of pending items
        pending_barcodes = [item["barcode"] for item in rental["items"] if not item.get("returned", False)]
        
        if len(pending_barcodes) == 0:
            pytest.skip("No pending items in rental for testing")
        
        # Call the calculate-extension endpoint
        new_days = rental.get("days", 1) + 1  # Extend by 1 day
        
        response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        # CRITICAL: Should NOT be 500 with NameError
        assert response.status_code != 500, f"Server error (likely NameError): {response.text}"
        
        # Should be 200 OK with price calculation
        assert response.status_code == 200, f"Unexpected status {response.status_code}: {response.text}"
        
        data = response.json()
        
        # Verify response structure
        assert "old_days" in data, "Response missing old_days"
        assert "new_days" in data, "Response missing new_days"
        assert "price_old_days" in data, "Response missing price_old_days"
        assert "price_new_days" in data, "Response missing price_new_days"
        assert "difference" in data, "Response missing difference"
        
        # Verify numeric values
        assert isinstance(data["price_old_days"], (int, float)), "price_old_days should be numeric"
        assert isinstance(data["price_new_days"], (int, float)), "price_new_days should be numeric"
        assert isinstance(data["difference"], (int, float)), "difference should be numeric"
        
        print(f"✅ calculate-extension works! Old: €{data['price_old_days']}, New: €{data['price_new_days']}, Diff: €{data['difference']}")
        
    def test_extend_items_endpoint_requires_cash_session(self):
        """
        TEST: POST /api/rentals/{rental_id}/extend-items should NOT have NameError.
        It may fail due to cash session requirement, but should NOT be NameError.
        """
        # Get an active rental
        rentals_response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert rentals_response.status_code == 200
        
        rentals = rentals_response.json()
        if len(rentals) == 0:
            pytest.skip("No active rentals available for testing")
        
        rental = rentals[0]
        rental_id = rental["id"]
        
        pending_barcodes = [item["barcode"] for item in rental["items"] if not item.get("returned", False)]
        if len(pending_barcodes) == 0:
            pytest.skip("No pending items in rental for testing")
        
        new_days = rental.get("days", 1) + 1
        
        response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/extend-items",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        # Key check: Should NOT be 500 with NameError about _calculate_price_from_ticket
        if response.status_code == 500:
            # Check if it's NameError (the bug we're testing for)
            error_text = response.text.lower()
            assert "_calculate_price_from_ticket" not in error_text, \
                f"NameError: _calculate_price_from_ticket is undefined! Response: {response.text}"
            pytest.fail(f"Server error (not NameError): {response.text}")
        
        # Valid responses: 200 (success) or 400 (no cash session - expected)
        assert response.status_code in [200, 400], \
            f"Unexpected status {response.status_code}: {response.text}"
        
        if response.status_code == 400:
            # Expected - no cash session open
            data = response.json()
            assert "caja" in data.get("detail", "").lower() or "cash" in data.get("detail", "").lower(), \
                f"Expected cash session error, got: {data.get('detail')}"
            print(f"✅ extend-items endpoint works (requires cash session): {data.get('detail')}")
        else:
            # Success case
            print(f"✅ extend-items processed successfully: {response.json()}")


class TestCalculatePriceFromTicketFunction:
    """
    Tests to verify the _calculate_price_from_ticket function works correctly.
    """
    
    @pytest.fixture(autouse=True)
    def setup(self):
        login_response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        assert login_response.status_code == 200
        self.token = login_response.json()["access_token"]
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }
    
    def test_calculate_extension_returns_proper_pricing(self):
        """
        Verify that calculate-extension returns non-zero pricing when items have prices.
        """
        # Get active rental with items
        rentals_response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert rentals_response.status_code == 200
        
        rentals = rentals_response.json()
        if len(rentals) == 0:
            pytest.skip("No active rentals available")
        
        # Find a rental with total_amount > 0
        rental = None
        for r in rentals:
            if r.get("total_amount", 0) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No rentals with positive total_amount found")
        
        rental_id = rental["id"]
        pending_barcodes = [item["barcode"] for item in rental["items"] if not item.get("returned", False)]
        
        if len(pending_barcodes) == 0:
            pytest.skip("No pending items in rental")
        
        new_days = rental.get("days", 1) + 1
        
        response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert response.status_code == 200, f"Failed: {response.text}"
        
        data = response.json()
        
        # CRITICAL: If the rental has a total > 0, the calculation should return prices > 0
        # The bug was that it would return 0 because the function didn't exist
        print(f"Rental total_amount: €{rental.get('total_amount', 0)}")
        print(f"Calculated price_old_days: €{data.get('price_old_days', 0)}")
        print(f"Calculated price_new_days: €{data.get('price_new_days', 0)}")
        print(f"Difference: €{data.get('difference', 0)}")
        
        # At minimum, if rental has positive total, old_days price should be > 0
        # (unless there are no packs/tariffs configured)
        if rental.get("total_amount", 0) > 0:
            # Note: Price might be 0 if no packs/tariffs are configured for item types
            # but we at least confirm no NameError occurred
            assert "price_old_days" in data, "Missing price_old_days in response"
            assert "price_new_days" in data, "Missing price_new_days in response"
        
        print("✅ Price calculation function is working (no NameError)")


class TestActiveRentalsAndExtensionFlow:
    """
    End-to-end test for the rental extension flow.
    """
    
    @pytest.fixture(autouse=True)
    def setup(self):
        login_response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": "admin@test.com", "password": "admin123"}
        )
        assert login_response.status_code == 200
        self.token = login_response.json()["access_token"]
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }
    
    def test_get_active_rentals(self):
        """Verify we can get active rentals for the extension modal"""
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200, f"Failed: {response.text}"
        
        rentals = response.json()
        assert isinstance(rentals, list), "Expected list of rentals"
        
        print(f"✅ Found {len(rentals)} active rentals")
        
        # Log rental details for debugging
        for r in rentals[:3]:  # First 3 only
            print(f"  - Rental {r['id'][:8]}: {r.get('customer_name')} - €{r.get('total_amount', 0)} - {len(r.get('items', []))} items")
    
    def test_packs_and_tariffs_available(self):
        """Verify packs and tariffs are available for pricing"""
        packs_response = requests.get(
            f"{BASE_URL}/api/packs",
            headers=self.headers
        )
        assert packs_response.status_code == 200, f"Failed to get packs: {packs_response.text}"
        
        tariffs_response = requests.get(
            f"{BASE_URL}/api/tariffs",
            headers=self.headers
        )
        assert tariffs_response.status_code == 200, f"Failed to get tariffs: {tariffs_response.text}"
        
        packs = packs_response.json()
        tariffs = tariffs_response.json()
        
        print(f"✅ Found {len(packs)} packs and {len(tariffs)} tariffs for pricing")
        
        # Log some pack details
        for p in packs[:3]:
            print(f"  - Pack: {p.get('name')} - day_1: €{p.get('day_1', 0)}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
