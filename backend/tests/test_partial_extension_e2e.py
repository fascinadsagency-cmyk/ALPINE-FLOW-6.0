"""
Test P0 Bug Fix: Partial Rental Extension Active Items Only
Full E2E test that creates partial rental scenario and verifies bug fix

Bug: When extending partial rental, system was including returned items in tariff calculation.
Fix: Backend now filters to only active items for calculate-extension and extend-items.

Test creates:
1. A rental with 4 items (e.g., 2 ski + 2 boots)
2. Partial return of 2 items
3. Verify calculate-extension uses only the 2 remaining active items
"""
import pytest
import requests
import os
from datetime import datetime, timedelta
import uuid
import time

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://invoice-checkout-dev.preview.emergentagent.com')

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
    response = api_client.post(f"{BASE_URL}/api/cash/sessions", json={"opening_balance": 100})
    if response.status_code == 200:
        print("Cash session opened")
    elif response.status_code == 400:
        detail = response.json().get("detail", "")
        if "already" in detail.lower() or "abierta" in detail.lower():
            print("Cash session already open")
    return True


@pytest.fixture(scope="module")
def test_customer(api_client):
    """Get or create a test customer"""
    test_dni = f"TEST{uuid.uuid4().hex[:6].upper()}"
    
    # Try to create a new test customer
    customer_data = {
        "dni": test_dni,
        "name": f"Test Partial Extension {test_dni}",
        "phone": "666000123",
        "email": f"test_{test_dni.lower()}@test.com",
        "address": "Test Address",
        "city": "Test City"
    }
    
    response = api_client.post(f"{BASE_URL}/api/customers", json=customer_data)
    if response.status_code == 200:
        customer = response.json()
        print(f"Created test customer: {customer['id'][:8]}")
        return customer
    else:
        # Use an existing customer
        response = api_client.get(f"{BASE_URL}/api/customers")
        customers = response.json()
        if customers:
            print(f"Using existing customer: {customers[0]['name']}")
            return customers[0]
        pytest.skip("Cannot create or find a test customer")


@pytest.fixture(scope="module")
def available_items(api_client):
    """Get available items for rental"""
    response = api_client.get(f"{BASE_URL}/api/items?status=available&limit=20")
    assert response.status_code == 200
    items = response.json()
    
    # Find 4 items (preferably 2 different types)
    result = []
    types_found = set()
    for item in items:
        if len(result) >= 4:
            break
        if item.get("barcode") and item.get("item_type"):
            result.append(item)
            types_found.add(item.get("item_type"))
    
    if len(result) < 4:
        pytest.skip(f"Not enough available items for test (found {len(result)})")
    
    print(f"Found {len(result)} items for test: {[i['barcode'] for i in result]}")
    print(f"Item types: {list(types_found)}")
    return result


class TestPartialRentalExtensionBugFix:
    """
    E2E test for partial rental extension bug fix
    """
    
    def test_create_rental_partial_return_and_calculate_extension(
        self, api_client, ensure_cash_session, test_customer, available_items
    ):
        """
        Full scenario test:
        1. Create rental with 4 items
        2. Do partial return (2 items)
        3. Verify calculate-extension uses only active items
        """
        
        # Step 1: Create a rental with 4 items
        start_date = datetime.now().strftime("%Y-%m-%d")
        end_date = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
        
        rental_items = []
        for item in available_items[:4]:
            rental_items.append({
                "barcode": item["barcode"],
                "unit_price": 15.0  # Fixed price per item
            })
        
        rental_data = {
            "customer_id": test_customer["id"],
            "start_date": start_date,
            "end_date": end_date,
            "items": rental_items,
            "payment_method": "cash",
            "total_amount": 60.0,  # 4 items * 15€
            "paid_amount": 60.0,
            "deposit": 0,
            "notes": "Test rental for partial extension bug fix"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals", json=rental_data)
        assert response.status_code == 200, f"Failed to create rental: {response.text}"
        
        rental = response.json()
        rental_id = rental["id"]
        print(f"\n✅ Step 1: Created rental {rental_id[:8]} with 4 items")
        print(f"   Items: {[i['barcode'] for i in rental['items']]}")
        
        # Get initial items details
        initial_items = rental["items"]
        assert len(initial_items) == 4, f"Expected 4 items, got {len(initial_items)}"
        
        # Step 2: Perform partial return (return first 2 items)
        items_to_return = [initial_items[0]["barcode"], initial_items[1]["barcode"]]
        
        return_data = {
            "barcodes": items_to_return
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals/{rental_id}/return", json=return_data)
        assert response.status_code == 200, f"Failed to return items: {response.text}"
        
        return_result = response.json()
        rental_after_return = return_result.get("rental", {})
        
        print(f"\n✅ Step 2: Partial return of items: {items_to_return}")
        print(f"   Rental status after return: {rental_after_return.get('status')}")
        
        # Verify rental is now partial
        response = api_client.get(f"{BASE_URL}/api/rentals/{rental_id}")
        assert response.status_code == 200
        updated_rental = response.json()
        
        returned_count = sum(1 for i in updated_rental["items"] if i.get("returned", False))
        pending_count = sum(1 for i in updated_rental["items"] if not i.get("returned", False))
        
        print(f"   Returned items: {returned_count}, Pending items: {pending_count}")
        
        assert updated_rental.get("status") == "partial", \
            f"Expected status 'partial', got '{updated_rental.get('status')}'"
        assert returned_count == 2, f"Expected 2 returned items, got {returned_count}"
        assert pending_count == 2, f"Expected 2 pending items, got {pending_count}"
        
        # Step 3: Calculate extension and verify it uses only active items
        pending_barcodes = [i["barcode"] for i in updated_rental["items"] 
                          if not i.get("returned", False)]
        
        current_days = updated_rental.get("days", 5)
        new_days = current_days + 2  # Extend by 2 days
        new_end_date = (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d")
        
        calc_payload = {
            "barcodes": pending_barcodes,
            "new_end_date": new_end_date,
            "new_days": new_days,
            "payment_method": "cash"
        }
        
        response = api_client.post(
            f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension",
            json=calc_payload
        )
        assert response.status_code == 200, f"Calculate extension failed: {response.text}"
        
        calc_result = response.json()
        
        print(f"\n✅ Step 3: Calculate extension result:")
        print(f"   Active items: {calc_result.get('active_items')}")
        print(f"   Total items: {calc_result.get('total_items')}")
        print(f"   Days: {calc_result.get('old_days')} -> {calc_result.get('new_days')}")
        print(f"   Price: €{calc_result.get('price_old_days', 0):.2f} -> €{calc_result.get('price_new_days', 0):.2f}")
        print(f"   Difference: €{calc_result.get('difference', 0):.2f}")
        
        # CRITICAL VERIFICATION: active_items < total_items for partial rental
        assert calc_result.get("active_items", 0) < calc_result.get("total_items", 0), \
            f"BUG NOT FIXED: active_items ({calc_result.get('active_items')}) should be < total_items ({calc_result.get('total_items')})"
        
        assert calc_result.get("active_items") == 2, \
            f"Expected 2 active items, got {calc_result.get('active_items')}"
        
        assert calc_result.get("total_items") == 4, \
            f"Expected 4 total items, got {calc_result.get('total_items')}"
        
        print("\n🎉 BUG FIX VERIFIED: Extension calculation correctly uses only active items!")
        print(f"   (2 active items used instead of 4 total items)")
        
        # Cleanup: Return remaining items to restore system state
        remaining_barcodes = [i["barcode"] for i in updated_rental["items"] 
                            if not i.get("returned", False)]
        
        if remaining_barcodes:
            cleanup_response = api_client.post(
                f"{BASE_URL}/api/rentals/{rental_id}/return",
                json={"barcodes": remaining_barcodes}
            )
            if cleanup_response.status_code == 200:
                print(f"\n✅ Cleanup: Returned remaining {len(remaining_barcodes)} items")


class TestCalculateExtensionResponseFields:
    """
    Verify the calculate-extension endpoint returns required fields
    """
    
    def test_response_includes_active_and_total_items(self, api_client, ensure_cash_session):
        """
        Verify calculate-extension response has active_items and total_items
        """
        response = api_client.get(f"{BASE_URL}/api/rentals?status=active")
        assert response.status_code == 200
        
        rentals = response.json()
        if not rentals:
            pytest.skip("No active rentals for testing")
        
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) 
                      if not i.get("returned", False) and i.get("barcode")]
            if pending:
                rental = r
                break
        
        if not rental:
            pytest.skip("No rentals with pending items")
        
        pending_barcodes = [i["barcode"] for i in rental.get("items", []) 
                          if not i.get("returned", False) and i.get("barcode")]
        
        current_end = rental.get("end_date", "").split("T")[0]
        if current_end:
            end_date = datetime.strptime(current_end, "%Y-%m-%d")
        else:
            end_date = datetime.now()
        new_end_date = (end_date + timedelta(days=1)).strftime("%Y-%m-%d")
        
        payload = {
            "barcodes": pending_barcodes[:5],
            "new_end_date": new_end_date,
            "new_days": rental.get("days", 1) + 1,
            "payment_method": "cash"
        }
        
        response = api_client.post(
            f"{BASE_URL}/api/rentals/{rental['id']}/calculate-extension",
            json=payload
        )
        
        assert response.status_code == 200, f"Request failed: {response.text}"
        
        result = response.json()
        
        # Verify required fields
        required_fields = [
            "old_days", "new_days", "price_old_days", "price_new_days",
            "difference", "current_total", "new_total", "active_items", "total_items"
        ]
        
        missing = [f for f in required_fields if f not in result]
        assert not missing, f"Missing required fields: {missing}"
        
        print(f"\n✅ All required fields present in calculate-extension response")
        print(f"   active_items: {result['active_items']}")
        print(f"   total_items: {result['total_items']}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
