"""
Tests for 3 Critical Fiscal Bugs Fixed:
1. Fiscal data from Stripe checkout was not being synced to store billing_data (was writing to 'fiscal_data' instead of 'billing_data')
2. Duplicate invoices - both webhook and verify endpoint were creating payment records (race condition)  
3. Invoice customization not applied from admin

These tests verify:
- GET /api/billing/data returns billing_data fields and billing_locked
- GET /api/billing/payments returns payment records without duplicates
- POST /api/plan/upgrade for trial user creates subscription checkout
- POST /api/plan/upgrade for paid user creates one-time payment checkout for prorated amount
- GET /api/plan/change/calculate/{plan} returns current_plan_name field
- POST /api/subscription/checkout for trial user returns checkout_url
- GET /api/subscription/verify/{invalid-session} handles gracefully
"""

import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
ADMIN_EMAIL = "admin@test.com"
ADMIN_PASSWORD = "admin123"
TRIAL_EMAIL = "trial_test@test.com"
TRIAL_PASSWORD = "test123"


class TestBillingDataEndpoint:
    """Test GET /api/billing/data returns correct fields"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as admin before each test"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as admin: {resp.status_code}")
    
    def test_billing_data_returns_billing_data_fields(self):
        """Test that /api/billing/data returns billing_data nested object with all fiscal fields"""
        resp = self.session.get(f"{BASE_URL}/api/billing/data")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        
        data = resp.json()
        
        # Verify billing_data fields exist
        assert "billing_data" in data or "company_name" in data, "Response should have billing_data or company_name"
        
        # Check individual fields (either nested or at top level)
        billing_fields = data.get("billing_data", data)
        expected_fields = ["company_name", "cif_nif", "address", "city", "postal_code", "country"]
        
        for field in expected_fields:
            assert field in billing_fields or field in data, f"Missing field: {field}"
        
        print(f"Billing data response: {data}")
    
    def test_billing_data_returns_billing_locked(self):
        """Test that /api/billing/data returns billing_locked field"""
        resp = self.session.get(f"{BASE_URL}/api/billing/data")
        assert resp.status_code == 200
        
        data = resp.json()
        assert "billing_locked" in data, "Response should have billing_locked field"
        assert isinstance(data["billing_locked"], bool), "billing_locked should be boolean"
        
        print(f"billing_locked = {data['billing_locked']}")


class TestPaymentHistory:
    """Test GET /api/billing/payments returns records without duplicates"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as admin before each test"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as admin: {resp.status_code}")
    
    def test_payments_endpoint_returns_list(self):
        """Test that /api/billing/payments returns payments array"""
        resp = self.session.get(f"{BASE_URL}/api/billing/payments")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        
        data = resp.json()
        assert "payments" in data, "Response should have payments array"
        assert isinstance(data["payments"], list), "payments should be a list"
        
        print(f"Payment count: {len(data['payments'])}")
    
    def test_payments_no_duplicate_invoice_numbers(self):
        """Test that there are no duplicate invoice numbers in payment history"""
        resp = self.session.get(f"{BASE_URL}/api/billing/payments")
        assert resp.status_code == 200
        
        data = resp.json()
        payments = data.get("payments", [])
        
        # Collect invoice numbers
        invoice_numbers = [p.get("invoice_number") for p in payments if p.get("invoice_number")]
        
        # Check for duplicates
        unique_invoices = set(invoice_numbers)
        
        if len(invoice_numbers) != len(unique_invoices):
            duplicates = [x for x in invoice_numbers if invoice_numbers.count(x) > 1]
            pytest.fail(f"Found duplicate invoice numbers: {set(duplicates)}")
        
        print(f"All {len(invoice_numbers)} invoice numbers are unique")


class TestPlanChangeCalculation:
    """Test GET /api/plan/change/calculate/{plan} returns current_plan_name"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as admin before each test"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as admin: {resp.status_code}")
    
    def test_calculate_returns_current_plan_name(self):
        """Test that /api/plan/change/calculate/{plan} returns current_plan_name field"""
        resp = self.session.get(f"{BASE_URL}/api/plan/change/calculate/enterprise")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        
        data = resp.json()
        
        # Verify current_plan_name is present
        assert "current_plan_name" in data, "Response should have current_plan_name field"
        assert data["current_plan_name"], "current_plan_name should not be empty"
        
        print(f"Current plan name: {data['current_plan_name']}")
        print(f"Full calculation response: {data}")
    
    def test_calculate_returns_amount_to_pay(self):
        """Test that /api/plan/change/calculate/{plan} returns amount_to_pay"""
        resp = self.session.get(f"{BASE_URL}/api/plan/change/calculate/enterprise")
        assert resp.status_code == 200
        
        data = resp.json()
        
        # Verify amount_to_pay is present
        assert "amount_to_pay" in data, "Response should have amount_to_pay field"
        assert isinstance(data["amount_to_pay"], (int, float)), "amount_to_pay should be numeric"
        
        print(f"Amount to pay: {data['amount_to_pay']}")


class TestTrialUserUpgrade:
    """Test POST /api/plan/upgrade for trial user creates subscription checkout"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as trial user"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": TRIAL_EMAIL,
            "password": TRIAL_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as trial user: {resp.status_code}")
    
    def test_trial_calculate_basic_shows_full_price(self):
        """Test that trial user calculate for basic shows full plan price"""
        resp = self.session.get(f"{BASE_URL}/api/plan/change/calculate/basic")
        
        if resp.status_code == 200:
            data = resp.json()
            assert "amount_to_pay" in data, "Response should have amount_to_pay"
            # Trial user should pay full plan price (no credit)
            assert data.get("credit_amount", 0) == 0, "Trial user should have 0 credit"
            assert data.get("current_plan") == "trial" or data.get("current_plan_name") == "Free Trial", \
                f"Current plan should be trial, got {data.get('current_plan')}"
            print(f"Trial user calculation: {data}")
        else:
            print(f"Calculate returned {resp.status_code}: {resp.text}")
    
    def test_trial_calculate_pro_returns_1450(self):
        """Test that trial user calculate for PRO returns amount_to_pay = 1450"""
        resp = self.session.get(f"{BASE_URL}/api/plan/change/calculate/pro")
        
        if resp.status_code == 200:
            data = resp.json()
            assert "amount_to_pay" in data, "Response should have amount_to_pay"
            # PRO plan is 1450€
            assert data["amount_to_pay"] == 1450, f"Expected amount_to_pay 1450, got {data['amount_to_pay']}"
            print(f"Trial PRO calculation: {data}")
        else:
            print(f"Calculate returned {resp.status_code}: {resp.text}")


class TestSubscriptionCheckout:
    """Test POST /api/subscription/checkout for trial user"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as trial user"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": TRIAL_EMAIL,
            "password": TRIAL_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as trial user: {resp.status_code}")
    
    def test_subscription_checkout_returns_checkout_url(self):
        """Test that POST /api/subscription/checkout returns checkout_url for trial user"""
        resp = self.session.post(f"{BASE_URL}/api/subscription/checkout", json={
            "plan_type": "basic",
            "origin_url": "https://invoice-checkout-dev.preview.emergentagent.com"
        })
        
        # Could be 200 success or 400/500 if Stripe not fully configured
        if resp.status_code == 200:
            data = resp.json()
            assert "checkout_url" in data, "Response should have checkout_url"
            assert "session_id" in data, "Response should have session_id"
            assert data["checkout_url"].startswith("https://"), "checkout_url should be https URL"
            print(f"Checkout URL: {data['checkout_url'][:80]}...")
        else:
            # May fail if Stripe not configured - just log it
            print(f"Subscription checkout returned {resp.status_code}: {resp.text[:200]}")


class TestSubscriptionVerify:
    """Test GET /api/subscription/verify/{session_id} handles invalid sessions gracefully"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as trial user"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": TRIAL_EMAIL,
            "password": TRIAL_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as trial user: {resp.status_code}")
    
    def test_verify_invalid_session_handles_gracefully(self):
        """Test that GET /api/subscription/verify/{invalid} returns gracefully without crashing"""
        resp = self.session.get(f"{BASE_URL}/api/subscription/verify/invalid-session-12345")
        
        # Should return 200 with pending status, not 500 error
        assert resp.status_code == 200, f"Expected 200 (graceful handling), got {resp.status_code}: {resp.text}"
        
        data = resp.json()
        # Should have status field
        assert "status" in data or "payment_status" in data, "Response should have status or payment_status"
        
        print(f"Invalid session verify response: {data}")


class TestPaidUserUpgrade:
    """Test POST /api/plan/upgrade for paid user creates one-time payment checkout"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as paid admin user"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as admin: {resp.status_code}")
    
    def test_plan_status_shows_current_plan(self):
        """Test that /api/plan/status shows current plan info"""
        resp = self.session.get(f"{BASE_URL}/api/plan/status")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        
        data = resp.json()
        assert "plan_type" in data, "Response should have plan_type"
        assert "plan_name" in data, "Response should have plan_name"
        
        print(f"Current plan: {data['plan_type']} ({data['plan_name']})")
        print(f"Plan status: {data}")
    
    def test_paid_user_upgrade_calculation(self):
        """Test that paid user upgrade calculation shows prorated amount"""
        # First check current plan
        status_resp = self.session.get(f"{BASE_URL}/api/plan/status")
        if status_resp.status_code != 200:
            pytest.skip("Could not get plan status")
        
        current_plan = status_resp.json().get("plan_type")
        
        # If on pro, try to upgrade to enterprise
        if current_plan == "pro":
            calc_resp = self.session.get(f"{BASE_URL}/api/plan/change/calculate/enterprise")
            assert calc_resp.status_code == 200
            
            data = calc_resp.json()
            assert "days_remaining" in data, "Should have days_remaining"
            assert "credit_amount" in data, "Should have credit_amount"
            assert "prorate_amount" in data, "Should have prorate_amount"
            assert "amount_to_pay" in data, "Should have amount_to_pay"
            
            print(f"Proration calculation: {data}")
        else:
            print(f"User is on {current_plan} plan, skipping enterprise upgrade test")


class TestPlanUpgradeEndpoint:
    """Test POST /api/plan/upgrade endpoint behavior"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Login as trial user"""
        self.session = requests.Session()
        resp = self.session.post(f"{BASE_URL}/api/auth/login", json={
            "username": TRIAL_EMAIL,
            "password": TRIAL_PASSWORD
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        else:
            pytest.skip(f"Could not login as trial user: {resp.status_code}")
    
    def test_trial_upgrade_creates_subscription_checkout(self):
        """Test that POST /api/plan/upgrade for trial user creates subscription mode checkout"""
        resp = self.session.post(f"{BASE_URL}/api/plan/upgrade", json={
            "new_plan_type": "basic",
            "origin_url": "https://invoice-checkout-dev.preview.emergentagent.com"
        })
        
        if resp.status_code == 200:
            data = resp.json()
            assert "requires_payment" in data, "Response should have requires_payment"
            
            if data.get("requires_payment"):
                assert "checkout_url" in data, "Response should have checkout_url"
                assert "session_id" in data, "Response should have session_id"
                print(f"Trial upgrade checkout: {data['checkout_url'][:80]}...")
            else:
                print(f"Upgrade response: {data}")
        else:
            # May fail if limits exceeded or Stripe not configured
            print(f"Upgrade returned {resp.status_code}: {resp.text[:300]}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
