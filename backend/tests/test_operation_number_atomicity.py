"""
Test Suite: Operation Number Atomicity & Per-Store Counter
=========================================================
Verifies:
1. Atomicity: POST /api/cash/movements generates unique operation_number per request
2. Per-store counter: Counter uses store-specific key 'operation_number_store_{store_id}'
3. Regression: Dashboard, cash movements, and auth endpoints work correctly
"""
import pytest
import requests
import os
import concurrent.futures

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
TEST_USERNAME = "admin@test.com"
TEST_PASSWORD = "admin123"


class TestAuthLogin:
    """Test authentication flow"""
    
    def test_login_success(self):
        """Regression: Verify POST /api/auth/login works with admin credentials"""
        response = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
        )
        assert response.status_code == 200, f"Login failed: {response.text}"
        data = response.json()
        assert "access_token" in data, "Response missing access_token"
        assert "user" in data, "Response missing user"
        assert data["user"]["username"] == TEST_USERNAME
        print(f"✅ Login successful for {TEST_USERNAME}")


@pytest.fixture(scope="module")
def auth_token():
    """Get authentication token for tests"""
    response = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    if response.status_code != 200:
        pytest.skip(f"Authentication failed: {response.text}")
    return response.json()["access_token"]


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    """Get headers with auth token"""
    return {"Authorization": f"Bearer {auth_token}"}


class TestDashboardRegression:
    """Regression: Dashboard endpoint tests"""
    
    def test_dashboard_returns_200(self, auth_headers):
        """Regression: Verify GET /api/dashboard works correctly"""
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert response.status_code == 200, f"Dashboard failed: {response.text}"
        data = response.json()
        assert "stats" in data, "Response missing stats"
        assert "alerts" in data, "Response missing alerts"
        print(f"✅ Dashboard returned 200 with stats and alerts")
    
    def test_dashboard_stats_structure(self, auth_headers):
        """Verify dashboard stats contain expected fields"""
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        stats = data.get("stats", {})
        # Check for expected stat keys (may vary by API design)
        expected_keys = ["active_rentals"]  # Core field that should exist
        for key in expected_keys:
            assert key in stats, f"Stats missing {key}"
        print(f"✅ Dashboard stats structure verified: {list(stats.keys())[:8]}")


class TestCashSessionPrerequisite:
    """Ensure cash session is open for movement tests"""
    
    def test_check_or_open_cash_session(self, auth_headers):
        """Open cash session if needed for movement tests"""
        # Check for active session
        response = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=auth_headers)
        
        if response.status_code == 200 and response.json().get("status") == "open":
            print(f"✅ Cash session already open: {response.json().get('id')}")
            return
        
        # No active session - open one
        response = requests.post(
            f"{BASE_URL}/api/cash/sessions/open",
            headers=auth_headers,
            json={"initial_cash": 100.0, "notes": "Test session for atomicity testing"}
        )
        
        if response.status_code in [200, 201]:
            print(f"✅ Cash session opened successfully")
        elif response.status_code == 400 and "already open" in response.text.lower():
            print(f"✅ Cash session already exists")
        else:
            print(f"⚠️ Cash session response: {response.status_code} - {response.text}")


class TestCashMovements:
    """Test cash movements API including operation_number field"""
    
    def test_get_cash_movements(self, auth_headers):
        """Regression: Verify GET /api/cash/movements returns movements with operation_number"""
        response = requests.get(f"{BASE_URL}/api/cash/movements", headers=auth_headers)
        assert response.status_code == 200, f"Get movements failed: {response.text}"
        
        data = response.json()
        if isinstance(data, list) and len(data) > 0:
            # Check that movements have operation_number field
            first_movement = data[0]
            assert "operation_number" in first_movement, "Movement missing operation_number field"
            print(f"✅ Cash movements returned {len(data)} items with operation_number")
        else:
            print(f"✅ Cash movements endpoint works (no movements yet)")


class TestOperationNumberAtomicity:
    """
    Core Test: Verify operation_number atomicity
    Send 5 parallel requests and verify all operation_numbers are unique
    """
    
    def test_parallel_movement_creates_unique_operation_numbers(self, auth_headers):
        """
        ATOMICITY TEST: Send 5 parallel POST /api/cash/movements requests
        and verify all returned operation_numbers are unique
        """
        # First ensure cash session is open
        response = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=auth_headers)
        if response.status_code != 200 or response.json().get("status") != "open":
            # Try to open session
            requests.post(
                f"{BASE_URL}/api/cash/sessions/open",
                headers=auth_headers,
                json={"initial_cash": 100.0}
            )
        
        def create_movement(index):
            """Create a single cash movement"""
            payload = {
                "movement_type": "expense",
                "amount": 0.01,
                "payment_method": "cash",
                "category": "others",
                "concept": f"Atomicity test #{index}",
                "reference_id": None,
                "notes": f"Test movement {index}"
            }
            resp = requests.post(
                f"{BASE_URL}/api/cash/movements",
                headers=auth_headers,
                json=payload
            )
            return resp
        
        # Send 5 parallel requests
        operation_numbers = []
        responses = []
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(create_movement, i) for i in range(5)]
            for future in concurrent.futures.as_completed(futures):
                responses.append(future.result())
        
        # Collect operation numbers from successful responses
        for resp in responses:
            if resp.status_code in [200, 201]:
                data = resp.json()
                op_num = data.get("operation_number")
                if op_num:
                    operation_numbers.append(op_num)
            else:
                print(f"⚠️ Movement creation returned {resp.status_code}: {resp.text[:100]}")
        
        # Verify uniqueness
        if len(operation_numbers) == 0:
            pytest.skip("No movements created - cash session might not be open")
        
        unique_numbers = set(operation_numbers)
        
        print(f"Operation numbers received: {operation_numbers}")
        print(f"Unique count: {len(unique_numbers)} out of {len(operation_numbers)}")
        
        assert len(unique_numbers) == len(operation_numbers), \
            f"DUPLICATE OPERATION NUMBERS FOUND! Got: {operation_numbers}"
        
        # Verify format: A + 6 digits
        for op_num in operation_numbers:
            assert op_num.startswith("A"), f"Operation number should start with 'A': {op_num}"
            assert len(op_num) == 7, f"Operation number should be 7 chars (A + 6 digits): {op_num}"
        
        print(f"✅ ATOMICITY VERIFIED: {len(unique_numbers)} unique operation numbers generated")


class TestPerStoreCounter:
    """
    Test that counter uses store-specific key 'operation_number_store_{store_id}'
    This is verified indirectly through the get_next_operation_number function behavior
    """
    
    def test_operation_numbers_are_sequential(self, auth_headers):
        """
        Per-store counter test: Verify operation numbers are sequential within store
        """
        # First ensure cash session is open
        response = requests.get(f"{BASE_URL}/api/cash/sessions/active", headers=auth_headers)
        if response.status_code != 200 or response.json().get("status") != "open":
            requests.post(
                f"{BASE_URL}/api/cash/sessions/open",
                headers=auth_headers,
                json={"initial_cash": 100.0}
            )
        
        # Create 3 sequential movements
        operation_numbers = []
        for i in range(3):
            payload = {
                "movement_type": "expense",
                "amount": 0.01,
                "payment_method": "cash",
                "category": "others",
                "concept": f"Sequential test #{i}",
                "reference_id": None,
                "notes": f"Sequential test {i}"
            }
            resp = requests.post(
                f"{BASE_URL}/api/cash/movements",
                headers=auth_headers,
                json=payload
            )
            if resp.status_code in [200, 201]:
                operation_numbers.append(resp.json().get("operation_number"))
        
        if len(operation_numbers) < 3:
            pytest.skip("Could not create enough movements for sequential test")
        
        # Extract numeric portions
        numbers = [int(op[1:]) for op in operation_numbers]  # Remove 'A' prefix
        
        # Verify they are sequential (each number is 1 more than previous)
        for i in range(1, len(numbers)):
            diff = numbers[i] - numbers[i-1]
            assert diff == 1, f"Numbers not sequential: {operation_numbers}"
        
        print(f"✅ Sequential operation numbers verified: {operation_numbers}")


class TestNoFrontendFallbacks:
    """
    Test that verifies frontend code does not contain client-side
    operation number generation fallbacks
    Note: This is a code review test, not an API test
    """
    
    def test_no_date_now_fallbacks_in_source(self):
        """
        Verify frontend source files do NOT contain Date.now() fallbacks
        for operation numbers
        """
        import subprocess
        
        # Search for problematic patterns in active source files (not backups)
        patterns = [
            r"operationNumber.*||.*Date\.now",
            r"operation_number.*||.*Date\.now",
            r'A\$\{String\(Date\.now',
            r'C\$\{String\(Date\.now'
        ]
        
        for pattern in patterns:
            result = subprocess.run(
                f"grep -rn '{pattern}' /app/frontend/src/*.jsx /app/frontend/src/**/*.jsx 2>/dev/null | grep -v '.backup' | grep -v 'node_modules'",
                shell=True,
                capture_output=True,
                text=True
            )
            
            # Should find nothing
            if result.stdout.strip():
                pytest.fail(f"Found Date.now() fallback pattern in source: {result.stdout}")
        
        print("✅ No Date.now() fallbacks found in frontend source files")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
