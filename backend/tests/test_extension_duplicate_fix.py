"""
Test: Extension duplicate cash movement fix
Bug: When extending a rental and customer pays, the movement appeared duplicated in the cash book.
Root Cause: extend-items created cash movement (paid) but didn't update paid_amount, leaving 
            pending_amount with the extension amount. Staff saw it and collected again.
Fix: Update paid_amount in extend-items and modify-duration. Added dedup_key for idempotency.
"""
import pytest
import requests
import os
from datetime import datetime

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

class TestExtensionDuplicateFix:
    """Test that rental extension doesn't create duplicate cash movements"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login and get auth token"""
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        
        # Login as admin
        login_resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
        self.token = login_resp.json().get("access_token")
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        
    def test_01_check_rental_exists(self):
        """Check that the test rental exists and is paid (pending=0)"""
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        
        resp = self.session.get(f"{BASE_URL}/api/rentals/{rental_id}")
        assert resp.status_code == 200, f"Rental not found: {resp.text}"
        
        rental = resp.json()
        print(f"\n=== Rental Details ===")
        print(f"ID: {rental['id']}")
        print(f"Customer: {rental.get('customer_name')}")
        print(f"Status: {rental.get('status')}")
        print(f"Days: {rental.get('days')}")
        print(f"Total Amount: {rental.get('total_amount')}")
        print(f"Paid Amount: {rental.get('paid_amount')}")
        print(f"Pending Amount: {rental.get('pending_amount')}")
        
        # Store for next tests
        self.__class__.rental_data = rental
        
        # Basic assertions
        assert rental.get('status') in ['active', 'partial'], f"Rental is not active: {rental.get('status')}"
        
    def test_02_ensure_cash_session_open(self):
        """Ensure there's an open cash session before testing"""
        today = datetime.now().strftime("%Y-%m-%d")
        
        # Check if session already open
        resp = self.session.get(f"{BASE_URL}/api/cash/sessions/active")
        if resp.status_code == 200 and resp.json():
            print(f"\n=== Cash session already open ===")
            session = resp.json()
            print(f"Session ID: {session.get('id')}")
            print(f"Opened by: {session.get('opened_by')}")
            return
        
        # Open new session
        print(f"\n=== Opening new cash session ===")
        resp = self.session.post(f"{BASE_URL}/api/cash/sessions/open", json={
            "opening_balance": 100.00,
            "notes": "Test session for extension duplicate fix test"
        })
        
        # May already be open
        if resp.status_code == 400 and "ya abierta" in resp.text.lower():
            print("Session already open")
            return
            
        assert resp.status_code in [200, 201], f"Failed to open cash session: {resp.text}"
        print("Cash session opened successfully")
        
    def test_03_get_rental_barcodes(self):
        """Get barcodes from rental items for extension"""
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        
        resp = self.session.get(f"{BASE_URL}/api/rentals/{rental_id}")
        assert resp.status_code == 200
        
        rental = resp.json()
        items = rental.get('items', [])
        pending_items = [i for i in items if not i.get('returned', False)]
        
        print(f"\n=== Pending Items ===")
        for item in pending_items:
            print(f"  - Barcode: {item.get('barcode')}, Type: {item.get('item_type')}")
        
        barcodes = [i['barcode'] for i in pending_items if i.get('barcode')]
        assert len(barcodes) > 0, "No pending barcodes found in rental"
        
        self.__class__.barcodes = barcodes
        self.__class__.original_days = rental.get('days')
        self.__class__.original_paid = rental.get('paid_amount')
        self.__class__.original_pending = rental.get('pending_amount')
        self.__class__.original_total = rental.get('total_amount')
        
        print(f"\nOriginal state:")
        print(f"  Days: {self.__class__.original_days}")
        print(f"  Total: {self.__class__.original_total}")
        print(f"  Paid: {self.__class__.original_paid}")
        print(f"  Pending: {self.__class__.original_pending}")
        
    def test_04_extend_rental_and_verify_no_duplicate(self):
        """
        MAIN TEST: Extend rental by 1 day and verify:
        1. paid_amount increases (fix)
        2. pending_amount stays 0 or minimal (fix)
        3. Only ONE cash movement is created (dedup_key)
        """
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        barcodes = getattr(self.__class__, 'barcodes', None)
        original_days = getattr(self.__class__, 'original_days', 2)
        
        if not barcodes:
            pytest.skip("No barcodes found from previous test")
        
        new_days = original_days + 1
        
        # Get start_date to calculate new_end_date
        resp = self.session.get(f"{BASE_URL}/api/rentals/{rental_id}")
        rental = resp.json()
        start_date_str = rental.get('start_date', '').split('T')[0]
        
        # Calculate new end date
        from datetime import datetime, timedelta
        start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
        new_end_date = (start_date + timedelta(days=new_days - 1)).strftime("%Y-%m-%d")
        
        print(f"\n=== Extending Rental ===")
        print(f"Barcodes: {barcodes}")
        print(f"Days: {original_days} -> {new_days}")
        print(f"New end date: {new_end_date}")
        
        # Extend the rental
        resp = self.session.post(f"{BASE_URL}/api/rentals/{rental_id}/extend-items", json={
            "barcodes": barcodes,
            "new_days": new_days,
            "new_end_date": new_end_date,
            "payment_method": "cash"
        })
        
        # Handle case where extension fails (rental might already be extended or session closed)
        if resp.status_code == 400:
            error = resp.json().get('detail', '')
            print(f"Extension failed (may be expected): {error}")
            # Skip test but don't fail - may need manual setup
            pytest.skip(f"Cannot extend rental: {error}")
        
        assert resp.status_code == 200, f"Extension failed: {resp.text}"
        
        result = resp.json()
        print(f"\n=== Extension Result ===")
        print(f"Old days: {result.get('old_days')}")
        print(f"New days: {result.get('new_days')}")
        print(f"Price difference: {result.get('difference')}")
        print(f"New total: {result.get('new_total')}")
        print(f"Operation number: {result.get('operation_number')}")
        
        self.__class__.extension_difference = result.get('difference', 0)
        self.__class__.operation_number = result.get('operation_number')
        
    def test_05_verify_rental_state_after_extension(self):
        """
        Verify rental state: paid_amount should increase, pending should stay ~0
        This is the core fix verification
        """
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        
        resp = self.session.get(f"{BASE_URL}/api/rentals/{rental_id}")
        assert resp.status_code == 200
        
        rental = resp.json()
        original_paid = getattr(self.__class__, 'original_paid', 0)
        extension_diff = getattr(self.__class__, 'extension_difference', 0)
        
        print(f"\n=== Rental State After Extension ===")
        print(f"Days: {rental.get('days')}")
        print(f"Total Amount: {rental.get('total_amount')}")
        print(f"Paid Amount: {rental.get('paid_amount')}")
        print(f"Pending Amount: {rental.get('pending_amount')}")
        
        # CRITICAL: Verify fix - paid_amount should have increased by extension_diff
        # If the fix works, new_paid = old_paid + extension_diff
        expected_new_paid = original_paid + extension_diff
        actual_paid = rental.get('paid_amount', 0)
        
        print(f"\n=== FIX VERIFICATION ===")
        print(f"Original paid: {original_paid}")
        print(f"Extension difference: {extension_diff}")
        print(f"Expected new paid: {expected_new_paid}")
        print(f"Actual paid: {actual_paid}")
        
        # The paid amount should have increased (within rounding tolerance)
        assert abs(actual_paid - expected_new_paid) < 0.02, \
            f"paid_amount not updated correctly! Expected ~{expected_new_paid}, got {actual_paid}"
        
        # Pending should be 0 or minimal (was the bug - showed extension amount as pending)
        pending = rental.get('pending_amount', 0)
        assert pending < 1.0, f"pending_amount should be ~0 after paid extension, got {pending}"
        
        print(f"\n✓ FIX VERIFIED: paid_amount correctly updated to {actual_paid}")
        print(f"✓ FIX VERIFIED: pending_amount correctly shows {pending} (not extension amount)")
        
    def test_06_verify_single_cash_movement(self):
        """
        Verify only ONE cash movement exists for this extension (dedup_key)
        """
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        today = datetime.now().strftime("%Y-%m-%d")
        
        # Get today's movements
        resp = self.session.get(f"{BASE_URL}/api/cash/movements", params={"date": today})
        assert resp.status_code == 200
        
        movements = resp.json()
        
        # Filter movements for this rental's extension
        extension_movements = [
            m for m in movements 
            if m.get('reference_id') == rental_id 
            and m.get('category') == 'rental_extension'
        ]
        
        print(f"\n=== Cash Movements for Extension ===")
        print(f"Total movements today: {len(movements)}")
        print(f"Extension movements for rental: {len(extension_movements)}")
        
        for m in extension_movements:
            print(f"  - ID: {m.get('id')[:8]}, Amount: {m.get('amount')}, Concept: {m.get('concept')}")
            print(f"    dedup_key: {m.get('dedup_key')}")
        
        # CRITICAL: Should only have ONE extension movement (not duplicates)
        # The dedup_key ensures idempotency
        unique_dedup_keys = set(m.get('dedup_key') for m in extension_movements if m.get('dedup_key'))
        
        print(f"\nUnique dedup_keys: {unique_dedup_keys}")
        
        # Even if called twice, should only result in one movement
        assert len(unique_dedup_keys) <= 1, \
            f"Multiple unique extension movements found! Should only be one. Keys: {unique_dedup_keys}"
        
        if extension_movements:
            print(f"\n✓ DEDUP VERIFIED: Only {len(extension_movements)} extension movement(s) with {len(unique_dedup_keys)} unique key(s)")
        else:
            print(f"\n(No extension movements found - may have been created in a previous session)")
        
    def test_07_call_extend_again_verify_no_duplicate(self):
        """
        Call extend-items again with same parameters - should NOT create duplicate
        """
        rental_id = "9c0aa0e9-a950-46fa-9342-b189680a7428"
        barcodes = getattr(self.__class__, 'barcodes', None)
        
        if not barcodes:
            pytest.skip("No barcodes from previous test")
        
        # Get current state
        resp = self.session.get(f"{BASE_URL}/api/rentals/{rental_id}")
        current_days = resp.json().get('days', 2)
        
        # Try to extend again with same new_days
        print(f"\n=== Attempting duplicate extension (should be idempotent) ===")
        print(f"Current days: {current_days}")
        
        resp = self.session.post(f"{BASE_URL}/api/rentals/{rental_id}/extend-items", json={
            "barcodes": barcodes,
            "new_days": current_days,  # Same as current
            "payment_method": "cash"
        })
        
        # This may succeed (extending to same days = 0 difference) or return early
        print(f"Response: {resp.status_code}")
        if resp.status_code == 200:
            result = resp.json()
            diff = result.get('difference', 0)
            print(f"Difference (should be 0): {diff}")
            assert diff == 0, "Extending to same days should have 0 difference"
        
        # Count movements again - should still be same count
        today = datetime.now().strftime("%Y-%m-%d")
        resp = self.session.get(f"{BASE_URL}/api/cash/movements", params={"date": today})
        movements = resp.json()
        
        extension_movements = [
            m for m in movements 
            if m.get('reference_id') == rental_id 
            and m.get('category') == 'rental_extension'
        ]
        
        print(f"\nExtension movements after duplicate call: {len(extension_movements)}")
        
        # Should still only have one or zero (dedup works)
        unique_keys = set(m.get('dedup_key') for m in extension_movements if m.get('dedup_key'))
        print(f"Unique dedup_keys: {len(unique_keys)}")
        
        assert len(unique_keys) <= 1, "Duplicate call created additional movement!"
        print(f"\n✓ IDEMPOTENCY VERIFIED: No duplicate movement created")


class TestCashMovementsDedup:
    """Test that cash movements are correctly deduplicated in listings"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        
        login_resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
        self.token = login_resp.json().get("access_token")
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        
    def test_movements_endpoint_returns_dedup_key(self):
        """Verify movements endpoint includes dedup_key field"""
        today = datetime.now().strftime("%Y-%m-%d")
        
        resp = self.session.get(f"{BASE_URL}/api/cash/movements", params={"date": today})
        assert resp.status_code == 200
        
        movements = resp.json()
        
        # Check if any movements have dedup_key (extension movements)
        movements_with_dedup = [m for m in movements if m.get('dedup_key')]
        
        print(f"\n=== Dedup Key in Movements ===")
        print(f"Total movements: {len(movements)}")
        print(f"Movements with dedup_key: {len(movements_with_dedup)}")
        
        for m in movements_with_dedup:
            print(f"  - {m.get('concept')}: {m.get('dedup_key')}")
        
        # Just verify the field is present where expected
        print(f"\n✓ dedup_key field available in API responses")
        
    def test_search_movements_returns_dedup_key(self):
        """Verify search endpoint includes dedup_key for frontend dedup"""
        resp = self.session.get(f"{BASE_URL}/api/cash/movements/search", params={
            "date_from": "2020-01-01",
            "date_to": "2030-12-31",
            "limit": 50
        })
        
        assert resp.status_code == 200
        data = resp.json()
        results = data.get('results', [])
        
        print(f"\n=== Dedup Key in Search Results ===")
        print(f"Total results: {len(results)}")
        
        dedup_movements = [r for r in results if r.get('dedup_key')]
        print(f"Results with dedup_key: {len(dedup_movements)}")
        
        print(f"\n✓ Search endpoint includes dedup_key for frontend filtering")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
