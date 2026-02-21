"""
Test suite for financial bug fix: Returns/Devoluciones refund hard cap.
Tests the calculate-refund endpoint and process_refund endpoint.
KEY INVARIANT: refund_amount MUST always be <= paid_amount (hard cap)
Test rental: 275f66cb-1b81-4e42-8c81-efe494766749 (4 days, paid €74.00)
"""
import pytest
import requests
import os

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")

TEST_RENTAL_ID = "275f66cb-1b81-4e42-8c81-efe494766749"
PAID_AMOUNT = 74.00
TOTAL_DAYS = 4

@pytest.fixture(scope="module")
def auth_token():
    """Authenticate and return JWT token."""
    response = requests.post(f"{BASE_URL}/api/auth/login", json={
        "username": "admin@test.com",
        "password": "admin123"
    })
    if response.status_code != 200:
        pytest.skip(f"Auth failed: {response.status_code} - {response.text}")
    data = response.json()
    token = data.get("access_token") or data.get("token")
    if not token:
        pytest.skip("No token in auth response")
    return token


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    """Return auth headers."""
    return {"Authorization": f"Bearer {auth_token}", "Content-Type": "application/json"}


class TestCalculateRefundEndpoint:
    """Tests for GET /api/rentals/{id}/calculate-refund?days_to_refund=N"""

    def test_calculate_refund_endpoint_exists(self, auth_headers):
        """Endpoint must return 200 for a valid rental."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": 1},
            headers=auth_headers
        )
        print(f"Response status: {response.status_code}")
        print(f"Response body: {response.text}")
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

    def test_calculate_refund_returns_expected_fields(self, auth_headers):
        """Response must include all key financial fields."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": 1},
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        print(f"Response data: {data}")
        assert "refund_amount" in data, "Missing refund_amount"
        assert "paid_amount" in data, "Missing paid_amount"
        assert "days_to_refund" in data, "Missing days_to_refund"
        assert "days_used" in data, "Missing days_used"

    def test_refund_1_day_proportional(self, auth_headers):
        """days_to_refund=1 → refund should be proportional (≈ 74/4 = 18.50)"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": 1},
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        refund = data["refund_amount"]
        paid = data["paid_amount"]
        print(f"days_to_refund=1: refund={refund}, paid={paid}")

        # HARD CAP: refund MUST NOT exceed paid
        assert refund <= paid, f"HARD CAP VIOLATION: refund ({refund}) > paid ({paid})"
        assert refund >= 0, f"Refund cannot be negative: {refund}"
        # For 1 day out of 4, refund should be roughly 18.50 (± tariff variance)
        assert refund < paid, "1-day refund should be less than full paid amount"

    def test_refund_all_days_equals_paid(self, auth_headers):
        """days_to_refund=total_days → refund should equal paid_amount (100% refund)"""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": TOTAL_DAYS},
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        refund = data["refund_amount"]
        paid = data["paid_amount"]
        print(f"days_to_refund={TOTAL_DAYS}: refund={refund}, paid={paid}")

        # HARD CAP: refund MUST NOT exceed paid
        assert refund <= paid, f"HARD CAP VIOLATION: refund ({refund}) > paid ({paid})"
        # Full refund should equal paid amount (100% refund case)
        assert refund == paid, f"Full refund should equal paid_amount. Expected {paid}, got {refund}"

    def test_refund_never_exceeds_paid_amount_hard_cap(self, auth_headers):
        """CRITICAL: Hard cap test — even for days > total_days, refund MUST NOT exceed paid."""
        # Test with days = total_days (should be capped at paid_amount)
        for days in [TOTAL_DAYS, TOTAL_DAYS + 1, TOTAL_DAYS + 10]:
            response = requests.get(
                f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
                params={"days_to_refund": days},
                headers=auth_headers
            )
            if response.status_code == 200:
                data = response.json()
                refund = data["refund_amount"]
                paid = data["paid_amount"]
                print(f"days_to_refund={days}: refund={refund}, paid={paid}")
                assert refund <= paid, f"HARD CAP VIOLATION for days={days}: refund ({refund}) > paid ({paid})"

    def test_refund_always_non_negative(self, auth_headers):
        """Refund amount must always be >= 0."""
        for days in [1, 2, 3, 4]:
            response = requests.get(
                f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
                params={"days_to_refund": days},
                headers=auth_headers
            )
            if response.status_code == 200:
                data = response.json()
                refund = data["refund_amount"]
                print(f"days_to_refund={days}: refund={refund}")
                assert refund >= 0, f"Negative refund for days={days}: {refund}"

    def test_refund_zero_days_handled_gracefully(self, auth_headers):
        """days_to_refund=0 should be handled gracefully (400 or 0 refund)."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": 0},
            headers=auth_headers
        )
        print(f"days_to_refund=0: status={response.status_code}, body={response.text}")
        # Either 400 (validation error) or 200 with refund=0 is acceptable
        assert response.status_code in [200, 400, 422], f"Unexpected status: {response.status_code}"
        if response.status_code == 200:
            data = response.json()
            assert data.get("refund_amount", 0) >= 0, "Refund must not be negative"


class TestProcessRefundHardCap:
    """Tests for POST /api/rentals/{id}/refund — server-side recalculation and hard cap."""

    def test_process_refund_requires_auth(self):
        """Process refund must reject unauthenticated requests."""
        response = requests.post(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/refund",
            json={"days_to_refund": 1, "refund_amount": 999.99, "payment_method": "cash"}
        )
        assert response.status_code in [401, 403], f"Expected 401/403 without auth, got {response.status_code}"

    def test_process_refund_recalculates_server_side(self, auth_headers):
        """
        CRITICAL: Send artificially high refund_amount — backend must cap it.
        If cash session check fails (no open session), that's expected — 
        the logic should still show it validates the amount BEFORE session check.
        The test verifies: no 500 errors, and if it succeeds, refund <= paid.
        """
        artificially_high_amount = 9999.99  # Way more than paid_amount of 74.00
        response = requests.post(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/refund",
            json={
                "days_to_refund": 1,
                "refund_amount": artificially_high_amount,
                "payment_method": "cash",
                "reason": "TEST: Hard cap verification"
            },
            headers=auth_headers
        )
        print(f"Process refund (high amount) status: {response.status_code}")
        print(f"Process refund response: {response.text}")

        # Acceptable outcomes:
        # 200: Processed with safe_refund (MUST be <= 74.00)
        # 400: No open cash session OR rental already has no refundable days (both valid)
        # NOT acceptable: 500 (server error), or 200 with amount > paid
        assert response.status_code != 500, f"Server error: {response.text}"

        if response.status_code == 200:
            data = response.json()
            refunded = data.get("refund_amount") or data.get("safe_refund") or data.get("amount")
            print(f"Refunded amount: {refunded}")
            if refunded is not None:
                assert refunded <= PAID_AMOUNT, f"HARD CAP VIOLATION: refunded ({refunded}) > paid ({PAID_AMOUNT})"

    def test_calculate_refund_monotonic(self, auth_headers):
        """More days refunded → larger refund amount (monotonic relationship)."""
        refunds = []
        for days in [1, 2, 3]:
            response = requests.get(
                f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
                params={"days_to_refund": days},
                headers=auth_headers
            )
            if response.status_code == 200:
                refunds.append(response.json()["refund_amount"])
                print(f"days={days}: refund={refunds[-1]}")

        if len(refunds) >= 2:
            for i in range(1, len(refunds)):
                assert refunds[i] >= refunds[i-1], \
                    f"Refund not monotonic: {refunds[i-1]} (days={i}) > {refunds[i]} (days={i+1})"

    def test_calculate_refund_paid_amount_reflects_rental(self, auth_headers):
        """paid_amount in response must match the actual rental paid_amount."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}/calculate-refund",
            params={"days_to_refund": 1},
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        paid = data["paid_amount"]
        print(f"paid_amount from calculate-refund: {paid}")
        # Should reflect the rental's paid_amount (€74.00)
        assert paid > 0, "paid_amount should be > 0"
        assert paid <= 200, "paid_amount seems unrealistically high (sanity check)"


class TestRentalEndpointSanity:
    """Sanity checks for the test rental and auth."""

    def test_auth_login_works(self):
        """Admin login must succeed."""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        print(f"Auth status: {response.status_code}")
        assert response.status_code == 200, f"Auth failed: {response.text}"
        data = response.json()
        assert "access_token" in data or "token" in data, "No token in response"

    def test_get_test_rental(self, auth_headers):
        """Test rental must exist and have expected properties."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/{TEST_RENTAL_ID}",
            headers=auth_headers
        )
        print(f"Rental status: {response.status_code}")
        if response.status_code == 404:
            pytest.skip("Test rental not found — may have been modified or deleted")
        assert response.status_code == 200
        data = response.json()
        print(f"Rental: days={data.get('days')}, paid={data.get('paid_amount')}, total={data.get('total_amount')}, status={data.get('status')}")
        assert data.get("days", 0) > 0, "Rental must have days"
        assert data.get("paid_amount", 0) >= 0, "paid_amount must be >= 0"
        assert data.get("status") in ["active", "partial"], f"Rental must be active/partial, got {data.get('status')}"

    def test_pending_returns_loads(self, auth_headers):
        """GET /api/rentals/pending/returns must return active rentals."""
        response = requests.get(
            f"{BASE_URL}/api/rentals/pending/returns",
            headers=auth_headers
        )
        print(f"Pending returns status: {response.status_code}")
        assert response.status_code == 200
        data = response.json()
        assert "today" in data and "other_days" in data, "Response must have today and other_days keys"
        all_rentals = data["today"] + data["other_days"]
        print(f"Total pending rentals: {len(all_rentals)}")
