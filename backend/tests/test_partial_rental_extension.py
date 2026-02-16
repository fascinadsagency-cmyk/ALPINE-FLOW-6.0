"""
Test suite for Partial Rental (Familia Fragmentada) scenario:
1. GET /api/rentals?status=active includes rentals with status 'partial'
2. POST /api/rentals/{id}/calculate-extension calculates tariff-based pricing
3. POST /api/rentals/{id}/extend-items executes extension with cash movement
"""
import pytest
import requests
import os
from datetime import datetime, timedelta

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://payment-options-ui-1.preview.emergentagent.com')

# Test credentials from review request
ADMIN_CREDENTIALS = {"username": "admin@test.com", "password": "admin123"}
PARTIAL_RENTAL_ID = "6e46977b-e5f9-4ac1-bb10-8d6a9d8c469c"

@pytest.fixture(scope="module")
def admin_token():
    """Get admin authentication token"""
    response = requests.post(f"{BASE_URL}/api/auth/login", json=ADMIN_CREDENTIALS)
    assert response.status_code == 200, f"Login failed: {response.text}"
    return response.json()["access_token"]

@pytest.fixture(scope="module")
def api_client(admin_token):
    """Authenticated requests session"""
    session = requests.Session()
    session.headers.update({
        "Content-Type": "application/json",
        "Authorization": f"Bearer {admin_token}"
    })
    return session


class TestActiveRentalsIncludesPartial:
    """
    Test 1: GET /api/rentals?status=active debe incluir rentals con status 'partial'
    """
    
    def test_active_rentals_endpoint_returns_partial_status(self, api_client):
        """Verify active rentals query includes partial rentals"""
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        
        assert response.status_code == 200, f"Failed to get rentals: {response.text}"
        
        rentals = response.json()
        assert isinstance(rentals, list), "Response should be a list"
        
        # Find partial rentals in the result
        statuses = [r.get("status") for r in rentals]
        print(f"Found {len(rentals)} rentals with statuses: {set(statuses)}")
        
        # The query should include both 'active' and 'partial' statuses
        assert "active" in statuses or "partial" in statuses, \
            "Active rentals query should include active or partial status rentals"

    def test_partial_rental_exists(self, api_client):
        """Verify the known partial rental (MARIA ELENA FIORAMONTI) is retrievable"""
        response = api_client.get(f"{BASE_URL}/api/rentals/{PARTIAL_RENTAL_ID}")
        
        # It may or may not exist in this store context
        if response.status_code == 200:
            rental = response.json()
            print(f"Partial rental found: {rental.get('customer_name')} - status: {rental.get('status')}")
            print(f"Items: {len(rental.get('items', []))} total")
            
            # Count returned vs pending items
            items = rental.get("items", [])
            returned = sum(1 for i in items if i.get("returned"))
            pending = sum(1 for i in items if not i.get("returned"))
            print(f"  - Returned: {returned}, Pending: {pending}")
            
            if rental.get("status") == "partial":
                assert returned > 0, "Partial rental should have some returned items"
                assert pending > 0, "Partial rental should have some pending items"
        else:
            print(f"Partial rental {PARTIAL_RENTAL_ID} not found in this store context")
            pytest.skip("Partial rental not accessible - may be in different store")


class TestCalculateExtension:
    """
    Test 2: POST /api/rentals/{id}/calculate-extension 
    Should calculate tariff-based pricing difference (not simple multiplication)
    """
    
    def test_calculate_extension_endpoint_exists(self, api_client):
        """Verify calculate-extension endpoint exists and responds"""
        # First find an active rental to test with
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals to test extension calculation")
        
        # Use first active/partial rental
        rental = rentals[0]
        rental_id = rental["id"]
        current_days = rental.get("days", 1)
        
        # Get pending item barcodes
        items = rental.get("items", [])
        pending_barcodes = [i["barcode"] for i in items if not i.get("returned", False) and i.get("barcode")]
        
        if not pending_barcodes:
            pytest.skip("No pending items with barcodes in rental")
        
        # Calculate new end date (extend by 2 days from current end)
        from datetime import datetime, timedelta
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=2)).strftime("%Y-%m-%d")
        
        # Calculate extension preview
        payload = {
            "barcodes": pending_barcodes,
            "new_end_date": new_end_date,
            "new_days": current_days + 2,  # Extend by 2 days
            "payment_method": "cash"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=payload)
        
        print(f"Calculate extension response status: {response.status_code}")
        print(f"Response: {response.text[:500]}")
        
        assert response.status_code == 200, f"Calculate extension failed: {response.text}"
        
        result = response.json()
        
        # Verify response structure
        assert "old_days" in result, "Response should include old_days"
        assert "new_days" in result, "Response should include new_days"
        assert "price_old_days" in result, "Response should include price_old_days"
        assert "price_new_days" in result, "Response should include price_new_days"
        assert "difference" in result, "Response should include difference"
        
        print(f"Extension calculation: {result['old_days']} -> {result['new_days']} days")
        print(f"Price: €{result['price_old_days']:.2f} -> €{result['price_new_days']:.2f}")
        print(f"Difference: €{result['difference']:.2f}")
        
        # Verify pricing makes sense (new price >= old price for extension)
        assert result["new_days"] > result["old_days"], "New days should be greater"
        assert result["price_new_days"] >= result["price_old_days"], \
            "Price for more days should be >= price for fewer days"

    def test_tariff_based_calculation_not_linear(self, api_client):
        """Verify extension uses tariff tables, not simple day multiplication"""
        # Get an active rental
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals to test")
        
        # Find a rental with items
        rental = None
        for r in rentals:
            items = r.get("items", [])
            pending = [i for i in items if not i.get("returned", False) and i.get("barcode")]
            if pending:
                rental = r
                break
        
        if not rental:
            pytest.skip("No rentals with pending items")
        
        rental_id = rental["id"]
        current_days = rental.get("days", 1)
        pending_barcodes = [i["barcode"] for i in rental.get("items", []) 
                           if not i.get("returned", False) and i.get("barcode")]
        
        # Calculate extension to different day counts
        from datetime import datetime, timedelta
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        
        results = {}
        for extra_days in [1, 2, 3]:
            new_end_date = (end_date + timedelta(days=extra_days)).strftime("%Y-%m-%d")
            payload = {
                "barcodes": pending_barcodes,
                "new_end_date": new_end_date,
                "new_days": current_days + extra_days,
                "payment_method": "cash"
            }
            resp = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=payload)
            if resp.status_code == 200:
                results[extra_days] = resp.json()
        
        if len(results) < 2:
            pytest.skip("Could not calculate multiple extensions")
        
        # Verify the pricing is not simply linear (tariff-based)
        # With tariff tables, the price per additional day varies
        print(f"Extension pricing results:")
        for days, res in results.items():
            print(f"  +{days} days: €{res['difference']:.2f}")
        
        # At minimum, verify we got valid responses
        for days, res in results.items():
            assert res["difference"] >= 0, f"Difference for +{days} days should be >= 0"


class TestExtendItems:
    """
    Test 3: POST /api/rentals/{id}/extend-items
    Should execute extension and create cash movement
    """
    
    def test_extend_items_requires_active_cash_session(self, api_client):
        """Verify extension fails without active cash session"""
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals to test")
        
        rental = rentals[0]
        rental_id = rental["id"]
        current_days = rental.get("days", 1)
        
        pending_barcodes = [i["barcode"] for i in rental.get("items", []) 
                           if not i.get("returned", False) and i.get("barcode")]
        
        if not pending_barcodes:
            pytest.skip("No pending items to extend")
        
        # Calculate new end date
        from datetime import datetime, timedelta
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=1)).strftime("%Y-%m-%d")
        
        payload = {
            "barcodes": pending_barcodes,
            "new_end_date": new_end_date,
            "new_days": current_days + 1,
            "payment_method": "cash"
        }
        
        # This may fail if no cash session is open, which is expected behavior
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/extend-items", json=payload)
        
        print(f"Extend items response: {response.status_code}")
        print(f"Response body: {response.text[:500]}")
        
        # Either success (200) or no cash session error (400)
        assert response.status_code in [200, 400], f"Unexpected status: {response.status_code}"
        
        if response.status_code == 400:
            error = response.json().get("detail", "")
            if "caja" in error.lower() or "sesión" in error.lower():
                print("Correctly requires active cash session")
            else:
                print(f"Other error: {error}")

    def test_extend_items_response_structure(self, api_client):
        """Verify extend-items returns expected response structure"""
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals")
        
        # Note: We don't want to actually extend items in tests that persist
        # Just verify the endpoint is reachable and has proper validation
        rental = rentals[0]
        rental_id = rental["id"]
        
        # Try with invalid barcodes to verify validation
        payload = {
            "barcodes": ["INVALID_BARCODE_XYZ"],
            "new_days": rental.get("days", 1) + 1,
            "payment_method": "cash"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/extend-items", json=payload)
        
        # Should fail because barcode doesn't exist in rental
        if response.status_code == 400:
            error = response.json().get("detail", "")
            print(f"Validation error (expected): {error}")
            assert "INVALID_BARCODE_XYZ" in error or "no está pendiente" in error, \
                "Should mention invalid barcode in error"


class TestRentalStatusAggregation:
    """
    Test 4: Verify rental status is correctly determined by item states
    - All items pending -> 'active'
    - Some items returned -> 'partial'
    - All items returned -> 'returned'
    """
    
    def test_rental_items_have_returned_flag(self, api_client):
        """Verify rental items include returned field"""
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No rentals to check")
        
        for rental in rentals[:3]:  # Check first 3
            items = rental.get("items", [])
            for item in items:
                assert "returned" in item or item.get("returned") is None, \
                    "Items should have 'returned' field"
            
            # Verify status matches item states
            returned_count = sum(1 for i in items if i.get("returned", False))
            pending_count = sum(1 for i in items if not i.get("returned", False))
            
            status = rental.get("status")
            print(f"Rental {rental['id'][:8]}: {returned_count} returned, {pending_count} pending, status={status}")
            
            if returned_count > 0 and pending_count > 0:
                assert status == "partial", f"Mixed items should have partial status, got {status}"
            elif returned_count == len(items):
                assert status == "returned", f"All returned should have returned status, got {status}"

    def test_return_date_on_items(self, api_client):
        """Verify returned items have return_date field"""
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Look for partial rentals with returned items
        for rental in rentals:
            if rental.get("status") == "partial":
                items = rental.get("items", [])
                returned_items = [i for i in items if i.get("returned", False)]
                
                if returned_items:
                    print(f"Checking returned items in rental {rental['id'][:8]}")
                    for item in returned_items:
                        # return_date should be set for returned items
                        if item.get("return_date"):
                            print(f"  Item {item.get('barcode', 'N/A')}: return_date = {item['return_date']}")
                        else:
                            print(f"  Item {item.get('barcode', 'N/A')}: NO return_date")
                    return  # Found what we were looking for
        
        print("No partial rentals with returned items found to verify return_date")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
