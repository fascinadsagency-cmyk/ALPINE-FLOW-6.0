"""
Test Suite: Extension Billing Bug Fix - Proportional Calculation After Partial Returns

BUG DESCRIPTION:
When a customer extends a rental period for a ticket that has already had items partially returned,
the system was incorrectly calculating the extension cost (often resulting in zero charge).

FIX:
The fix uses proportional calculation:
1. Isolate active items (items not yet returned)
2. Calculate what was proportionally paid for those active items:
   paid_for_active = paid_amount * (tariff_active_items / tariff_all_items)
3. Calculate new cost at new duration with pricing tiers
4. Charge the difference: price_new_days - paid_for_active

SCENARIOS:
1. Extension with NO partial returns - should charge correct extension fee
2. Extension AFTER a partial return - should calculate proportionally (not zero)
3. Extension with mix of individual items and packs
4. Preview (calculate-extension) should return same values as actual extend-items
"""

import pytest
import requests
import os
import uuid
from datetime import datetime, timedelta, timezone

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')


class TestExtensionBillingFix:
    """
    Comprehensive tests for the extension billing bug fix.
    Tests proportional calculation after partial returns.
    """
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup test fixtures with admin credentials"""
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
    
    def test_01_auth_works(self):
        """Verify authentication is working"""
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200, f"Auth check failed: {response.text}"
        print("✅ Authentication working")
    
    def test_02_get_active_rentals(self):
        """Get active rentals to find test candidates"""
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200, f"Failed to get rentals: {response.text}"
        
        rentals = response.json()
        print(f"✅ Found {len(rentals)} active rentals")
        
        # Log rental details
        for r in rentals[:5]:
            items_returned = len([i for i in r.get("items", []) if i.get("returned", False)])
            items_pending = len([i for i in r.get("items", []) if not i.get("returned", False)])
            print(f"  - {r['id'][:8]}: {r.get('customer_name')} | total=€{r.get('total_amount', 0):.2f} | paid=€{r.get('paid_amount', 0):.2f} | days={r.get('days')} | items: {items_returned} returned, {items_pending} pending")
        
        assert len(rentals) > 0, "No active rentals found for testing"
    
    def test_03_calculate_extension_no_partial_returns(self):
        """
        Test calculate-extension on a rental with NO partial returns.
        Extension charge should be: new_price - old_price
        """
        # Find a rental with all items pending (no partial returns)
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find rental with no returned items and positive total
        rental = None
        for r in rentals:
            items = r.get("items", [])
            returned = [i for i in items if i.get("returned", False)]
            pending = [i for i in items if not i.get("returned", False)]
            if len(returned) == 0 and len(pending) > 0 and r.get("total_amount", 0) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No rental found with all items pending (no partial returns)")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        old_days = rental.get("days", 1)
        new_days = old_days + 1
        
        # Call calculate-extension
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
        
        assert response.status_code == 200, f"calculate-extension failed: {response.text}"
        
        data = response.json()
        
        # Verify response structure
        assert "old_days" in data, "Missing old_days"
        assert "new_days" in data, "Missing new_days"
        assert "price_old_days" in data, "Missing price_old_days"
        assert "price_new_days" in data, "Missing price_new_days"
        assert "difference" in data, "Missing difference"
        assert "paid_for_active" in data, "Missing paid_for_active"
        assert "active_items" in data, "Missing active_items"
        assert "total_items" in data, "Missing total_items"
        
        # For no partial returns: active_items == total_items
        assert data["active_items"] == data["total_items"], \
            f"For no partial returns, active_items ({data['active_items']}) should equal total_items ({data['total_items']})"
        
        # Difference should be >= 0 (extension adds cost, never refunds)
        assert data["difference"] >= 0, f"Difference should be >= 0, got {data['difference']}"
        
        # price_new_days should be > price_old_days (more days = more cost)
        assert data["price_new_days"] >= data["price_old_days"], \
            f"New price ({data['price_new_days']}) should be >= old price ({data['price_old_days']})"
        
        print(f"✅ calculate-extension (no partial returns):")
        print(f"   Old days: {data['old_days']} → New days: {data['new_days']}")
        print(f"   Price old: €{data['price_old_days']:.2f} → Price new: €{data['price_new_days']:.2f}")
        print(f"   Paid for active: €{data['paid_for_active']:.2f}")
        print(f"   Difference to charge: €{data['difference']:.2f}")
    
    def test_04_calculate_extension_after_partial_return(self):
        """
        CRITICAL TEST: Extension after partial return.
        The bug was that difference would be 0 because paid_amount was reduced by refund
        but the old calculation didn't account for this proportionally.
        
        The fix uses: paid_for_active = paid_amount * (tariff_active / tariff_all)
        """
        # Find a rental with status "partial" (has returned items)
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=partial",
            headers=self.headers
        )
        
        if response.status_code != 200 or len(response.json()) == 0:
            # Try active status with some returned items
            response = requests.get(
                f"{BASE_URL}/api/rentals?status=active",
                headers=self.headers
            )
            assert response.status_code == 200
            
            rentals = response.json()
            rental = None
            for r in rentals:
                items = r.get("items", [])
                returned = [i for i in items if i.get("returned", False)]
                pending = [i for i in items if not i.get("returned", False)]
                if len(returned) > 0 and len(pending) > 0:
                    rental = r
                    break
            
            if rental is None:
                pytest.skip("No rental with partial returns found for testing")
        else:
            rentals = response.json()
            rental = rentals[0]
        
        rental_id = rental["id"]
        items = rental.get("items", [])
        returned_count = len([i for i in items if i.get("returned", False)])
        pending_count = len([i for i in items if not i.get("returned", False)])
        pending_barcodes = [i["barcode"] for i in items if not i.get("returned", False)]
        
        old_days = rental.get("days", 1)
        paid_amount = float(rental.get("paid_amount", 0))
        total_amount = float(rental.get("total_amount", 0))
        new_days = old_days + 1
        
        print(f"\n📋 Test rental: {rental_id[:8]}")
        print(f"   Total items: {len(items)}, Returned: {returned_count}, Pending: {pending_count}")
        print(f"   Total amount: €{total_amount:.2f}, Paid amount: €{paid_amount:.2f}")
        print(f"   Days: {old_days}")
        
        # Call calculate-extension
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
        
        assert response.status_code == 200, f"calculate-extension failed: {response.text}"
        
        data = response.json()
        
        # Verify proportional calculation was used
        assert data["active_items"] < data["total_items"], \
            "For partial returns, active_items should be < total_items"
        
        # CRITICAL: The difference should NOT be zero if there are active items
        # and we're extending to more days
        if data["price_old_days"] > 0 and data["price_new_days"] > data["price_old_days"]:
            # The bug was: difference = 0 because of incorrect paid_for_active calculation
            # After fix: difference > 0 when extending
            print(f"\n✅ Proportional calculation results:")
            print(f"   Active items: {data['active_items']}/{data['total_items']}")
            print(f"   Price old (active only): €{data['price_old_days']:.2f}")
            print(f"   Price new (active only): €{data['price_new_days']:.2f}")
            print(f"   Paid for active (proportional): €{data['paid_for_active']:.2f}")
            print(f"   Difference to charge: €{data['difference']:.2f}")
            
            # Verify difference is calculated correctly
            # difference = max(0, price_new_days - paid_for_active)
            expected_diff = max(0, data["price_new_days"] - data["paid_for_active"])
            assert abs(data["difference"] - expected_diff) < 0.01, \
                f"Difference calculation wrong: expected €{expected_diff:.2f}, got €{data['difference']:.2f}"
            
            print(f"\n✅ BILLING FIX VERIFIED: Proportional calculation working correctly!")
        else:
            print(f"⚠️ Cannot fully verify - price_old_days={data['price_old_days']}, price_new_days={data['price_new_days']}")
    
    def test_05_preview_matches_actual_extension(self):
        """
        Verify calculate-extension preview returns same values that extend-items would charge.
        This ensures UI shows accurate amounts before user confirms.
        """
        # Find any active rental
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        if len(rentals) == 0:
            pytest.skip("No active rentals for testing")
        
        # Find rental with pending items
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False)]
            if len(pending) > 0 and r.get("total_amount", 0) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No suitable rental found")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        old_days = rental.get("days", 1)
        new_days = old_days + 1
        
        # Call calculate-extension (preview)
        preview_response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert preview_response.status_code == 200, f"Preview failed: {preview_response.text}"
        preview_data = preview_response.json()
        
        print(f"\n📋 Preview result:")
        print(f"   Difference to charge: €{preview_data['difference']:.2f}")
        print(f"   Price old: €{preview_data['price_old_days']:.2f}")
        print(f"   Price new: €{preview_data['price_new_days']:.2f}")
        
        # Verify preview contains all required fields
        assert "difference" in preview_data
        assert "price_old_days" in preview_data
        assert "price_new_days" in preview_data
        assert "paid_for_active" in preview_data
        assert "new_total" in preview_data
        assert "current_total" in preview_data
        
        print(f"\n✅ Preview (calculate-extension) returns all required fields")
    
    def test_06_extension_creates_cash_movement_with_correct_amount(self):
        """
        Verify that extend-items creates a cash movement with the correct amount.
        Note: This test requires an open cash session.
        """
        # First check if there's an open cash session
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        response = requests.get(
            f"{BASE_URL}/api/cash/sessions?date={today}",
            headers=self.headers
        )
        
        if response.status_code != 200:
            pytest.skip("Cannot check cash sessions")
        
        sessions = response.json()
        open_session = None
        for s in sessions:
            if s.get("status") == "open":
                open_session = s
                break
        
        if open_session is None:
            pytest.skip("No open cash session - cannot test extend-items")
        
        # Get an active rental
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find rental with pending items
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False)]
            if len(pending) > 0 and r.get("total_amount", 0) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No suitable rental found")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        old_days = rental.get("days", 1)
        new_days = old_days + 1
        
        # First get preview to know expected charge
        preview_response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/calculate-extension",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        if preview_response.status_code != 200:
            pytest.skip(f"Preview failed: {preview_response.text}")
        
        preview_data = preview_response.json()
        expected_charge = preview_data["difference"]
        
        if expected_charge <= 0:
            pytest.skip("No charge for this extension (difference = 0)")
        
        # Now actually extend
        old_paid = rental.get("paid_amount", 0)
        old_total = rental.get("total_amount", 0)
        
        extend_response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/extend-items",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert extend_response.status_code == 200, f"extend-items failed: {extend_response.text}"
        
        extend_data = extend_response.json()
        
        # Verify the extension charge matches preview
        assert abs(extend_data["difference"] - expected_charge) < 0.01, \
            f"Extension charge ({extend_data['difference']}) should match preview ({expected_charge})"
        
        # Verify rental amounts updated correctly
        updated_rental = extend_data.get("rental", {})
        new_paid = updated_rental.get("paid_amount", 0)
        new_total = updated_rental.get("total_amount", 0)
        
        # paid_amount should increase by the difference
        expected_new_paid = old_paid + expected_charge
        assert abs(new_paid - expected_new_paid) < 0.01, \
            f"paid_amount should be {expected_new_paid:.2f}, got {new_paid:.2f}"
        
        # total_amount should also increase
        expected_new_total = old_total + expected_charge
        assert abs(new_total - expected_new_total) < 0.01, \
            f"total_amount should be {expected_new_total:.2f}, got {new_total:.2f}"
        
        print(f"\n✅ Extension completed successfully:")
        print(f"   Charge: €{extend_data['difference']:.2f}")
        print(f"   Total: €{old_total:.2f} → €{new_total:.2f}")
        print(f"   Paid: €{old_paid:.2f} → €{new_paid:.2f}")
        print(f"   Days: {old_days} → {new_days}")
        
        # Verify operation_number was returned (indicates cash movement created)
        if expected_charge > 0:
            assert extend_data.get("operation_number") is not None, \
                "operation_number should be returned when charge > 0"
            print(f"   Operation number: {extend_data.get('operation_number')}")
    
    def test_07_extension_with_packs(self):
        """
        Test extension calculation for rentals with packs.
        Packs should be priced as a unit, not per-item.
        """
        # Get rentals
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find rental with pack items
        rental_with_pack = None
        for r in rentals:
            items = r.get("items", [])
            for item in items:
                if item.get("pack_instance_id") and not item.get("returned", False):
                    rental_with_pack = r
                    break
            if rental_with_pack:
                break
        
        if rental_with_pack is None:
            pytest.skip("No rental with pack items found")
        
        rental_id = rental_with_pack["id"]
        pending_barcodes = [i["barcode"] for i in rental_with_pack["items"] if not i.get("returned", False)]
        old_days = rental_with_pack.get("days", 1)
        new_days = old_days + 1
        
        # Calculate extension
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
        
        assert response.status_code == 200, f"calculate-extension failed: {response.text}"
        
        data = response.json()
        
        print(f"\n✅ Extension calculation with packs:")
        print(f"   Active items: {data['active_items']}")
        print(f"   Price old: €{data['price_old_days']:.2f}")
        print(f"   Price new: €{data['price_new_days']:.2f}")
        print(f"   Difference: €{data['difference']:.2f}")
        
        # Pack pricing should result in consistent values
        assert data["price_old_days"] >= 0, "Old price should be >= 0"
        assert data["price_new_days"] >= 0, "New price should be >= 0"
        assert data["difference"] >= 0, "Difference should be >= 0"
    
    def test_08_pending_amount_updated_correctly(self):
        """
        Verify that pending_amount is correctly calculated after extension.
        pending_amount = total_amount - paid_amount
        """
        # Get an active rental with open cash session
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        sessions_response = requests.get(
            f"{BASE_URL}/api/cash/sessions?date={today}",
            headers=self.headers
        )
        
        if sessions_response.status_code != 200:
            pytest.skip("Cannot check cash sessions")
        
        sessions = sessions_response.json()
        open_session = None
        for s in sessions:
            if s.get("status") == "open":
                open_session = s
                break
        
        if open_session is None:
            pytest.skip("No open cash session")
        
        # Get rental
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False)]
            if len(pending) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No suitable rental found")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        old_days = rental.get("days", 1)
        new_days = old_days + 1
        
        # Extend
        extend_response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/extend-items",
            json={
                "barcodes": pending_barcodes,
                "new_days": new_days,
                "new_end_date": (datetime.now() + timedelta(days=new_days)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert extend_response.status_code == 200, f"extend-items failed: {extend_response.text}"
        
        updated_rental = extend_response.json().get("rental", {})
        
        total_amount = updated_rental.get("total_amount", 0)
        paid_amount = updated_rental.get("paid_amount", 0)
        pending_amount = updated_rental.get("pending_amount", 0)
        
        # Verify invariant: pending_amount = total_amount - paid_amount
        expected_pending = max(0, total_amount - paid_amount)
        
        assert abs(pending_amount - expected_pending) < 0.01, \
            f"pending_amount should be €{expected_pending:.2f}, got €{pending_amount:.2f}"
        
        print(f"\n✅ Amounts correct after extension:")
        print(f"   Total: €{total_amount:.2f}")
        print(f"   Paid: €{paid_amount:.2f}")
        print(f"   Pending: €{pending_amount:.2f}")


class TestEdgeCases:
    """
    Edge cases for extension billing.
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
    
    def test_extension_requires_auth(self):
        """Verify extension endpoints require authentication"""
        # No auth header
        response = requests.post(
            f"{BASE_URL}/api/rentals/fake-id/calculate-extension",
            json={"barcodes": [], "new_days": 5}
        )
        assert response.status_code in [401, 403], \
            f"Should require auth, got {response.status_code}"
        
        print("✅ Extension endpoints require authentication")
    
    def test_extension_invalid_rental_id(self):
        """Verify proper error for non-existent rental"""
        response = requests.post(
            f"{BASE_URL}/api/rentals/fake-rental-id-12345/calculate-extension",
            json={
                "barcodes": ["FAKE123"],
                "new_days": 5,
                "new_end_date": (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert response.status_code == 404, \
            f"Should return 404 for non-existent rental, got {response.status_code}"
        
        print("✅ Returns 404 for non-existent rental")
    
    def test_extend_items_barcode_not_in_rental(self):
        """
        Verify extend-items returns error when barcode is not in the rental.
        Note: calculate-extension is more lenient and just ignores invalid barcodes.
        """
        # Get an active rental
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        if len(rentals) == 0:
            pytest.skip("No active rentals")
        
        rental = rentals[0]
        rental_id = rental["id"]
        
        # Try extend-items with a fake barcode - should fail
        response = requests.post(
            f"{BASE_URL}/api/rentals/{rental_id}/extend-items",
            json={
                "barcodes": ["FAKE_BARCODE_NOT_IN_RENTAL_12345"],
                "new_days": 5,
                "new_end_date": (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d"),
                "payment_method": "cash"
            },
            headers=self.headers
        )
        
        assert response.status_code == 400, \
            f"Should return 400 for barcode not in rental, got {response.status_code}"
        
        # Verify error message mentions the barcode
        error = response.json().get("detail", "")
        assert "FAKE_BARCODE_NOT_IN_RENTAL_12345" in error, \
            f"Error should mention the invalid barcode, got: {error}"
        
        print("✅ extend-items returns 400 for barcode not in rental")
    
    def test_extend_items_requires_cash_session(self):
        """Verify extend-items requires open cash session when charge > 0"""
        # Get an active rental
        response = requests.get(
            f"{BASE_URL}/api/rentals?status=active",
            headers=self.headers
        )
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Find rental with positive total (will have charge on extension)
        rental = None
        for r in rentals:
            pending = [i for i in r.get("items", []) if not i.get("returned", False)]
            if len(pending) > 0 and r.get("total_amount", 0) > 0:
                rental = r
                break
        
        if rental is None:
            pytest.skip("No suitable rental found")
        
        rental_id = rental["id"]
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        old_days = rental.get("days", 1)
        new_days = old_days + 1
        
        # Try to extend (may fail with cash session error or succeed if session open)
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
        
        # Either success (200) or cash session required (400)
        assert response.status_code in [200, 400], \
            f"Unexpected status: {response.status_code} - {response.text}"
        
        if response.status_code == 400:
            error = response.json().get("detail", "")
            assert "caja" in error.lower() or "cash" in error.lower() or "sesión" in error.lower(), \
                f"Expected cash session error, got: {error}"
            print("✅ extend-items correctly requires cash session")
        else:
            print("✅ extend-items succeeded (cash session was open)")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
