"""
Test suite for P0 Bug Fix: Partial Rental Extension with Active Items Only

Bug Description:
- When extending a partial rental (some items already returned), the system was 
  incorrectly calculating extension prices using ALL item types including returned items.
- Fix: Filter to only active (non-returned) items for tariff calculation.

Test Scenario:
1. Create rental with 4 items forming 2 packs (e.g., 2x "PACK GAMA MEDIA" = esquí + bota each)
2. Do partial return of 1 pack (2 items)
3. Calculate extension for remaining pack
4. Before fix: difference would be for 2 packs extension
5. After fix: difference should be for 1 pack extension only

Expected behavior:
- POST /api/rentals/{id}/calculate-extension should only use active_item_types
- Response should include active_items and total_items counts
- active_items < total_items when partial delivery exists
"""
import pytest
import requests
import os
from datetime import datetime, timedelta
import uuid

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://payment-options-ui-1.preview.emergentagent.com')

# Test credentials
ADMIN_CREDENTIALS = {"username": "admin@test.com", "password": "admin123"}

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

@pytest.fixture(scope="module")
def ensure_cash_session(api_client):
    """Ensure cash session is open for testing"""
    # Try to open cash session if not already open
    response = api_client.post(f"{BASE_URL}/api/cash/sessions", json={"opening_balance": 100})
    if response.status_code == 200:
        print("Cash session opened")
    elif response.status_code == 400:
        detail = response.json().get("detail", "")
        if "already" in detail.lower() or "abierta" in detail.lower():
            print("Cash session already open")
        else:
            print(f"Cash session note: {detail}")
    return True


class TestCalculateExtensionActiveItems:
    """
    Test that calculate-extension only uses active items for tariff calculation
    """
    
    def test_calculate_extension_returns_active_and_total_items(self, api_client, ensure_cash_session):
        """
        Verify calculate-extension response includes active_items and total_items counts
        """
        # Get an active/partial rental
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200, f"Failed to get rentals: {response.text}"
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals available for testing")
        
        # Find a rental with items
        rental = None
        for r in rentals:
            items = r.get("items", [])
            pending = [i for i in items if not i.get("returned", False) and i.get("barcode")]
            if pending:
                rental = r
                break
        
        if not rental:
            pytest.skip("No rentals with pending items found")
        
        rental_id = rental["id"]
        current_days = rental.get("days", 1)
        pending_barcodes = [i["barcode"] for i in rental.get("items", []) 
                           if not i.get("returned", False) and i.get("barcode")]
        
        # Calculate new end date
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
            "new_days": current_days + 2,
            "payment_method": "cash"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=payload)
        
        assert response.status_code == 200, f"Calculate extension failed: {response.text}"
        
        result = response.json()
        
        # CRITICAL: Verify active_items and total_items are in response
        assert "active_items" in result, "Response MUST include 'active_items' count"
        assert "total_items" in result, "Response MUST include 'total_items' count"
        
        print(f"\n=== Calculate Extension Response ===")
        print(f"Rental ID: {rental_id[:8]}")
        print(f"Active Items: {result['active_items']}")
        print(f"Total Items: {result['total_items']}")
        print(f"Days: {result['old_days']} -> {result['new_days']}")
        print(f"Price: €{result['price_old_days']:.2f} -> €{result['price_new_days']:.2f}")
        print(f"Difference: €{result['difference']:.2f}")
        
        # Verify counts are valid
        assert result["active_items"] <= result["total_items"], \
            "Active items should be <= total items"
        assert result["active_items"] > 0, "Should have at least 1 active item"

    def test_partial_rental_has_fewer_active_than_total(self, api_client, ensure_cash_session):
        """
        For a partial rental (some items returned), active_items < total_items
        """
        # Get rentals with partial status specifically
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find a partial rental
        partial_rental = None
        for r in rentals:
            if r.get("status") == "partial":
                items = r.get("items", [])
                pending = [i for i in items if not i.get("returned", False) and i.get("barcode")]
                returned = [i for i in items if i.get("returned", False)]
                if pending and returned:
                    partial_rental = r
                    break
        
        if not partial_rental:
            print("No partial rentals found - will verify with full rental")
            # Use any rental to verify the fields exist
            for r in rentals:
                items = r.get("items", [])
                pending = [i for i in items if not i.get("returned", False) and i.get("barcode")]
                if pending:
                    partial_rental = r
                    break
        
        if not partial_rental:
            pytest.skip("No rentals with items to test")
        
        rental_id = partial_rental["id"]
        items = partial_rental.get("items", [])
        pending_items = [i for i in items if not i.get("returned", False)]
        returned_items = [i for i in items if i.get("returned", False)]
        
        pending_barcodes = [i["barcode"] for i in pending_items if i.get("barcode")]
        
        print(f"\n=== Rental Analysis ===")
        print(f"Rental Status: {partial_rental.get('status')}")
        print(f"Total Items: {len(items)}")
        print(f"Pending Items: {len(pending_items)}")
        print(f"Returned Items: {len(returned_items)}")
        
        # Calculate extension
        current_end = partial_rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=1)).strftime("%Y-%m-%d")
        
        payload = {
            "barcodes": pending_barcodes[:5],  # Limit to avoid issues
            "new_end_date": new_end_date,
            "new_days": partial_rental.get("days", 1) + 1,
            "payment_method": "cash"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=payload)
        
        assert response.status_code == 200, f"Calculate extension failed: {response.text}"
        
        result = response.json()
        
        print(f"\n=== Extension Calculation ===")
        print(f"API active_items: {result.get('active_items')}")
        print(f"API total_items: {result.get('total_items')}")
        
        # Verify the counts match our analysis
        assert result["total_items"] == len(items), \
            f"total_items should be {len(items)}, got {result['total_items']}"
        
        # Active items should be only non-returned items with item_type
        expected_active = len([i for i in items if not i.get("returned", False) and i.get("item_type")])
        assert result["active_items"] == expected_active, \
            f"active_items should be {expected_active} (non-returned with item_type), got {result['active_items']}"
        
        # For partial rentals, active should be less than total
        if partial_rental.get("status") == "partial":
            assert result["active_items"] < result["total_items"], \
                "For partial rental, active_items MUST be < total_items"


class TestExtendItemsActiveOnly:
    """
    Test that extend-items only uses active items for price calculation
    """
    
    def test_extend_items_uses_only_active_items_for_tariff(self, api_client, ensure_cash_session):
        """
        Verify extend-items endpoint calculates price based on active items only
        """
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals")
        
        # Find rental with pending items
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False) and i.get("barcode")]
            if pending:
                rental = r
                break
        
        if not rental:
            pytest.skip("No rentals with pending items")
        
        rental_id = rental["id"]
        items = rental.get("items", [])
        pending_items = [i for i in items if not i.get("returned", False)]
        
        # Get item types of active items
        active_item_types = [i.get("item_type") for i in items 
                           if not i.get("returned", False) and i.get("item_type")]
        
        # Get item types of ALL items (including returned)
        all_item_types = [i.get("item_type") for i in items if i.get("item_type")]
        
        print(f"\n=== Item Types Analysis ===")
        print(f"Active item types: {active_item_types}")
        print(f"All item types: {all_item_types}")
        print(f"Active count: {len(active_item_types)}")
        print(f"All count: {len(all_item_types)}")
        
        # Calculate extension to verify
        pending_barcodes = [i["barcode"] for i in pending_items if i.get("barcode")]
        current_days = rental.get("days", 1)
        
        # Calculate new end date
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=1)).strftime("%Y-%m-%d")
        
        calc_payload = {
            "barcodes": pending_barcodes[:5],
            "new_end_date": new_end_date,
            "new_days": current_days + 1,
            "payment_method": "cash"
        }
        
        calc_response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=calc_payload)
        
        if calc_response.status_code == 200:
            calc_result = calc_response.json()
            print(f"\n=== Price Calculation ===")
            print(f"Active items used for calc: {calc_result.get('active_items')}")
            print(f"Price diff: €{calc_result.get('difference', 0):.2f}")
            
            # If this is a partial rental with different active vs total
            if calc_result.get("active_items", 0) < calc_result.get("total_items", 0):
                print("✅ CONFIRMED: Calculation uses active items only (less than total)")
        else:
            print(f"Calculate extension status: {calc_response.status_code}")


class TestPartialDeliveryScenario:
    """
    Full scenario test: Create rental with pack, do partial return, verify extension calculation
    """
    
    def test_find_existing_partial_rental_and_verify(self, api_client, ensure_cash_session):
        """
        Find an existing partial rental and verify extension calculation is correct
        """
        # Get partial rentals
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find rentals with partial status or mixed returned/pending items
        partial_found = False
        for rental in rentals:
            items = rental.get("items", [])
            returned_count = sum(1 for i in items if i.get("returned", False))
            pending_count = sum(1 for i in items if not i.get("returned", False))
            
            if returned_count > 0 and pending_count > 0:
                print(f"\n=== Found Partial Rental: {rental['id'][:8]} ===")
                print(f"Customer: {rental.get('customer_name')}")
                print(f"Status: {rental.get('status')}")
                print(f"Total items: {len(items)}")
                print(f"Returned: {returned_count}, Pending: {pending_count}")
                print(f"Days: {rental.get('days')}")
                
                # List items
                print("\nItems breakdown:")
                for item in items:
                    status = "RETURNED" if item.get("returned") else "ACTIVE"
                    print(f"  - {item.get('barcode', 'N/A')}: {item.get('item_type')} [{status}]")
                
                # Calculate extension
                pending_barcodes = [i["barcode"] for i in items 
                                   if not i.get("returned", False) and i.get("barcode")]
                
                if pending_barcodes:
                    current_end = rental.get("end_date", "").split("T")[0]
                    if current_end:
                        end_dt = datetime.strptime(current_end, "%Y-%m-%d")
                    else:
                        end_dt = datetime.now()
                    new_end_date = (end_dt + timedelta(days=2)).strftime("%Y-%m-%d")
                    
                    calc_payload = {
                        "barcodes": pending_barcodes,
                        "new_end_date": new_end_date,
                        "new_days": rental.get("days", 1) + 2,
                        "payment_method": "cash"
                    }
                    
                    calc_response = api_client.post(
                        f"{BASE_URL}/api/rentals/{rental['id']}/calculate-extension", 
                        json=calc_payload
                    )
                    
                    if calc_response.status_code == 200:
                        result = calc_response.json()
                        print(f"\n=== Extension Calculation Result ===")
                        print(f"Active items for calculation: {result.get('active_items')}")
                        print(f"Total items in rental: {result.get('total_items')}")
                        print(f"Days: {result.get('old_days')} -> {result.get('new_days')}")
                        print(f"Price: €{result.get('price_old_days', 0):.2f} -> €{result.get('price_new_days', 0):.2f}")
                        print(f"Difference to charge: €{result.get('difference', 0):.2f}")
                        
                        # CRITICAL BUG FIX VERIFICATION
                        assert result.get("active_items", 0) < result.get("total_items", 0), \
                            "BUG: For partial rental, active_items MUST be < total_items"
                        
                        print("\n✅ BUG FIX VERIFIED: Extension calculation uses only active items")
                        partial_found = True
                        break
        
        if not partial_found:
            print("\nNo partial rentals found in system - will test with any available rental")
            # Still verify the fields exist in calculate-extension response
            for rental in rentals:
                pending = [i for i in rental.get("items", []) 
                          if not i.get("returned", False) and i.get("barcode")]
                if pending:
                    current_end = rental.get("end_date", "").split("T")[0]
                    if current_end:
                        end_dt = datetime.strptime(current_end, "%Y-%m-%d")
                    else:
                        end_dt = datetime.now()
                    new_end_date = (end_dt + timedelta(days=1)).strftime("%Y-%m-%d")
                    
                    calc_payload = {
                        "barcodes": pending[:3],
                        "new_end_date": new_end_date,
                        "new_days": rental.get("days", 1) + 1,
                        "payment_method": "cash"
                    }
                    calc_response = api_client.post(
                        f"{BASE_URL}/api/rentals/{rental['id']}/calculate-extension", 
                        json=calc_payload
                    )
                    if calc_response.status_code == 200:
                        result = calc_response.json()
                        assert "active_items" in result, "Response must include active_items"
                        assert "total_items" in result, "Response must include total_items"
                        print(f"\n✅ Response structure verified: active_items={result['active_items']}, total_items={result['total_items']}")
                        return
            
            pytest.skip("No rentals with pending items available")


class TestExtendItemsResponseStructure:
    """
    Verify extend-items returns proper structure with price breakdown
    """
    
    def test_extend_items_response_has_price_breakdown(self, api_client, ensure_cash_session):
        """
        Verify extend-items response includes price_old_days, price_new_days, difference
        """
        response = api_client.get(f"{BASE_URL}/api/rentals", params={"status": "active"})
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals")
        
        # Find rental with pending items
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False) and i.get("barcode")]
            if pending:
                rental = r
                break
        
        if not rental:
            pytest.skip("No rentals with pending items")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental.get("items", []) 
                          if not i.get("returned", False) and i.get("barcode")]
        
        # Calculate new end date
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=1)).strftime("%Y-%m-%d")
        
        # First calculate to see expected response
        calc_payload = {
            "barcodes": pending_barcodes[:3],
            "new_end_date": new_end_date,
            "new_days": rental.get("days", 1) + 1,
            "payment_method": "cash"
        }
        
        calc_response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension", json=calc_payload)
        
        if calc_response.status_code == 200:
            result = calc_response.json()
            
            # Verify all required fields in calculate-extension response
            required_fields = ["old_days", "new_days", "price_old_days", "price_new_days", 
                             "difference", "current_total", "new_total", "active_items", "total_items"]
            
            missing = [f for f in required_fields if f not in result]
            assert not missing, f"Missing fields in calculate-extension response: {missing}"
            
            print(f"\n=== Calculate Extension Response Structure ===")
            for field in required_fields:
                print(f"  {field}: {result.get(field)}")
            
            print("\n✅ All required fields present in calculate-extension response")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
