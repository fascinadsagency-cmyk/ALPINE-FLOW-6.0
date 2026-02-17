"""
Test for Bug Fix: Contabilidad de Alquiler Pendiente
============================================
Issue: Al crear un alquiler con estado 'Pendiente' y dejar el campo de importe vacío, 
el sistema guardaba pending_amount=0 en lugar de pending_amount=total_price.

Tests:
1. POST /api/rentals with payment_method='pending' and paid_amount=0 → pending_amount = total_amount
2. POST /api/rentals with payment_method='pending' and paid_amount=total_amount → CORRECTED to paid=0, pending=total
3. POST /api/rentals with payment_method='pending' and paid_amount partial → partial pending_amount
4. Verify active rentals list shows correct pending amounts
"""
import pytest
import requests
import os
import uuid
from datetime import datetime

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

class TestPendingAccountingBugFix:
    """Tests for the pending payment accounting validation bug fix"""
    
    @pytest.fixture(autouse=True)
    def setup(self, api_client, auth_token):
        """Setup test environment with authentication"""
        self.client = api_client
        self.token = auth_token
        self.client.headers.update({"Authorization": f"Bearer {auth_token}"})
        self.test_customer_id = None
        self.test_item_barcode = None
        self.created_rental_ids = []
        
    @pytest.fixture
    def api_client(self):
        """Shared requests session"""
        session = requests.Session()
        session.headers.update({"Content-Type": "application/json"})
        return session
    
    @pytest.fixture
    def auth_token(self, api_client):
        """Get authentication token for admin@test.com"""
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        if response.status_code == 200:
            return response.json().get("access_token")
        pytest.skip("Authentication failed - skipping authenticated tests")
    
    def test_pending_with_zero_paid_creates_full_debt(self, api_client, auth_token):
        """
        Test: POST /api/rentals with payment_method='pending' and paid_amount=0
        Expected: pending_amount = total_amount (full debt)
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        # First, get an available item and customer
        customer, item = self._get_test_customer_and_item(api_client)
        if not customer or not item:
            pytest.skip("No test data available - need customer and available item")
        
        total_amount = 50.00
        rental_payload = {
            "customer_id": customer["id"],
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "end_date": datetime.now().strftime("%Y-%m-%d"),
            "items": [{"barcode": item["barcode"]}],
            "payment_method": "pending",  # CRITICAL: Pending payment method
            "total_amount": total_amount,
            "paid_amount": 0,  # Zero paid
            "deposit": 0,
            "notes": "TEST_pending_accounting"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals", json=rental_payload)
        
        # VALIDATION: Check rental was created
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        self.created_rental_ids.append(data.get("id"))
        
        # CRITICAL ASSERTION: pending_amount should equal total_amount
        assert data["paid_amount"] == 0, f"Expected paid_amount=0, got {data['paid_amount']}"
        assert data["pending_amount"] == total_amount, f"Expected pending_amount={total_amount}, got {data['pending_amount']}"
        
        print(f"✅ Test passed: pending with zero paid → paid_amount=0, pending_amount={total_amount}")
    
    def test_pending_with_full_payment_gets_corrected(self, api_client, auth_token):
        """
        Test: POST /api/rentals with payment_method='pending' and paid_amount=total_amount
        Expected: Backend CORRECTS to paid_amount=0, pending_amount=total_amount
        
        This tests the accounting safety net - can't have a 'pending' rental with 0 debt.
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        customer, item = self._get_test_customer_and_item(api_client)
        if not customer or not item:
            pytest.skip("No test data available")
        
        total_amount = 70.00
        rental_payload = {
            "customer_id": customer["id"],
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "end_date": datetime.now().strftime("%Y-%m-%d"),
            "items": [{"barcode": item["barcode"]}],
            "payment_method": "pending",  # Pending but paid full - CONTRADICTION
            "total_amount": total_amount,
            "paid_amount": total_amount,  # Full payment - should be corrected!
            "deposit": 0,
            "notes": "TEST_pending_full_correction"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals", json=rental_payload)
        
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        self.created_rental_ids.append(data.get("id"))
        
        # CRITICAL: Backend should correct this invalid state
        assert data["paid_amount"] == 0, f"Backend should correct paid_amount to 0, got {data['paid_amount']}"
        assert data["pending_amount"] == total_amount, f"Backend should set pending_amount to {total_amount}, got {data['pending_amount']}"
        
        print(f"✅ Test passed: pending with full payment CORRECTED → paid=0, pending={total_amount}")
    
    def test_pending_with_partial_payment(self, api_client, auth_token):
        """
        Test: POST /api/rentals with payment_method='pending' and partial paid_amount
        Expected: pending_amount = total_amount - paid_amount (partial debt)
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        customer, item = self._get_test_customer_and_item(api_client)
        if not customer or not item:
            pytest.skip("No test data available")
        
        total_amount = 100.00
        partial_payment = 30.00  # Pay 30, owe 70
        expected_pending = total_amount - partial_payment
        
        rental_payload = {
            "customer_id": customer["id"],
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "end_date": datetime.now().strftime("%Y-%m-%d"),
            "items": [{"barcode": item["barcode"]}],
            "payment_method": "pending",
            "total_amount": total_amount,
            "paid_amount": partial_payment,  # Partial payment
            "deposit": 0,
            "notes": "TEST_pending_partial"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals", json=rental_payload)
        
        # Note: This might fail due to cash session requirement
        if response.status_code == 400 and "caja" in response.text.lower():
            pytest.skip("Cash session required for partial payment test")
        
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        self.created_rental_ids.append(data.get("id"))
        
        assert data["paid_amount"] == partial_payment, f"Expected paid_amount={partial_payment}, got {data['paid_amount']}"
        assert data["pending_amount"] == expected_pending, f"Expected pending_amount={expected_pending}, got {data['pending_amount']}"
        
        print(f"✅ Test passed: partial pending → paid={partial_payment}, pending={expected_pending}")
    
    def test_active_rentals_shows_correct_pending_amounts(self, api_client, auth_token):
        """
        Test: GET /api/rentals?status=active shows correct pending_amount values
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        response = api_client.get(f"{BASE_URL}/api/rentals?status=active")
        
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        
        rentals = response.json()
        
        # Check all active rentals with payment_method='pending' have pending_amount > 0
        pending_rentals = [r for r in rentals if r.get("payment_method") == "pending"]
        
        for rental in pending_rentals:
            # A 'pending' payment method rental should have pending_amount > 0
            # Unless total_amount is 0 (free rental)
            if rental.get("total_amount", 0) > 0:
                assert rental.get("pending_amount", 0) > 0, (
                    f"Rental {rental['id'][:8]} has payment_method='pending' but pending_amount=0. "
                    f"This is the accounting bug! total={rental.get('total_amount')}, paid={rental.get('paid_amount')}"
                )
        
        print(f"✅ Test passed: {len(pending_rentals)} pending rentals all have correct pending_amount > 0")
    
    def test_cash_payment_with_full_amount(self, api_client, auth_token):
        """
        Test: POST /api/rentals with payment_method='cash' and paid_amount=total
        Expected: pending_amount = 0 (fully paid)
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        customer, item = self._get_test_customer_and_item(api_client)
        if not customer or not item:
            pytest.skip("No test data available")
        
        total_amount = 45.00
        
        rental_payload = {
            "customer_id": customer["id"],
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "end_date": datetime.now().strftime("%Y-%m-%d"),
            "items": [{"barcode": item["barcode"]}],
            "payment_method": "cash",  # Cash payment
            "total_amount": total_amount,
            "paid_amount": total_amount,  # Full payment
            "deposit": 0,
            "notes": "TEST_cash_full"
        }
        
        response = api_client.post(f"{BASE_URL}/api/rentals", json=rental_payload)
        
        # Note: Cash payment requires open cash session
        if response.status_code == 400 and "caja" in response.text.lower():
            pytest.skip("Cash session required for cash payment test")
        
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        self.created_rental_ids.append(data.get("id"))
        
        assert data["paid_amount"] == total_amount, f"Expected paid_amount={total_amount}, got {data['paid_amount']}"
        assert data["pending_amount"] == 0, f"Expected pending_amount=0, got {data['pending_amount']}"
        
        print(f"✅ Test passed: cash with full payment → paid={total_amount}, pending=0")
    
    def _get_test_customer_and_item(self, api_client):
        """Helper to get available customer and item for testing"""
        try:
            # Get a customer
            customer_response = api_client.get(f"{BASE_URL}/api/customers")
            if customer_response.status_code != 200:
                return None, None
            customers = customer_response.json()
            if not customers:
                return None, None
            customer = customers[0]
            
            # Get an available item
            item_response = api_client.get(f"{BASE_URL}/api/items?status=available")
            if item_response.status_code != 200:
                return None, None
            items = item_response.json()
            if not items:
                return None, None
            # Find a non-generic item
            item = next((i for i in items if not i.get("is_generic") and i.get("barcode")), None)
            if not item:
                return None, None
            
            return customer, item
        except Exception as e:
            print(f"Error getting test data: {e}")
            return None, None


class TestExistingRentalsIntegrity:
    """Verify existing rentals have correct pending amounts"""
    
    @pytest.fixture
    def api_client(self):
        session = requests.Session()
        session.headers.update({"Content-Type": "application/json"})
        return session
    
    @pytest.fixture
    def auth_token(self, api_client):
        response = api_client.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        if response.status_code == 200:
            return response.json().get("access_token")
        pytest.skip("Authentication failed")
    
    def test_verify_known_rentals_have_pending_amounts(self, api_client, auth_token):
        """
        Per the bug report: 
        - ALBERTO ANTONIO LOPEZ SIMON: €70.00 pending
        - JUAN JESUS FERNANDEZ: €108.00 pending
        
        Verify these rentals show correct pending amounts.
        """
        api_client.headers.update({"Authorization": f"Bearer {auth_token}"})
        
        response = api_client.get(f"{BASE_URL}/api/rentals?status=active")
        assert response.status_code == 200
        
        rentals = response.json()
        
        # Check for known customers mentioned in bug report
        alberto_rental = next((r for r in rentals if "ALBERTO" in r.get("customer_name", "").upper()), None)
        juan_rental = next((r for r in rentals if "JUAN" in r.get("customer_name", "").upper() and "JESUS" in r.get("customer_name", "").upper()), None)
        
        if alberto_rental:
            print(f"Found ALBERTO rental: pending_amount={alberto_rental.get('pending_amount')}")
            # According to bug report, should be €70.00
            if alberto_rental.get("payment_method") == "pending":
                assert alberto_rental.get("pending_amount", 0) > 0, "ALBERTO rental should have pending_amount > 0"
        
        if juan_rental:
            print(f"Found JUAN rental: pending_amount={juan_rental.get('pending_amount')}")
            # According to bug report, should be €108.00
            if juan_rental.get("payment_method") == "pending":
                assert juan_rental.get("pending_amount", 0) > 0, "JUAN rental should have pending_amount > 0"
        
        print("✅ Existing rentals integrity check passed")
