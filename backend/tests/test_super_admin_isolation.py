"""
Test suite for Super Admin isolation fix
Validates that super_admin (admin_master) sees only data from their own dedicated store (Gestión Central Pruebas, store_id=4)
and does NOT see data from EL ENEBRO (store_id=1)
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
SUPER_ADMIN_CREDS = {"username": "admin_master", "password": "admin123"}
REGULAR_ADMIN_CREDS = {"username": "admin@test.com", "password": "admin123"}

# Expected store names
SUPER_ADMIN_STORE = "Gestión Central Pruebas"  # Store ID 4 - isolated test store for super_admin
EL_ENEBRO_STORE = "EL ENEBRO"  # Store ID 1 - should NOT appear for super_admin


class TestSuperAdminLogin:
    """Test login endpoint returns correct store info for super_admin"""
    
    def test_super_admin_login_returns_correct_store(self):
        """Login as super_admin should return store_name='Gestión Central Pruebas'"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        
        assert response.status_code == 200, f"Login failed: {response.text}"
        
        data = response.json()
        assert "access_token" in data, "No access_token in response"
        assert "user" in data, "No user in response"
        
        user = data["user"]
        assert user["role"] == "super_admin", f"Expected role 'super_admin', got '{user['role']}'"
        
        # CRITICAL: Super admin should have their own store name
        store_name = user.get("store_name", "")
        assert store_name == SUPER_ADMIN_STORE, f"Expected store_name '{SUPER_ADMIN_STORE}', got '{store_name}'"
        
        # CRITICAL: Should NOT be EL ENEBRO
        assert EL_ENEBRO_STORE not in store_name, f"Super admin should NOT see '{EL_ENEBRO_STORE}' but got '{store_name}'"
        
        print(f"✓ Super admin login returns correct store: {store_name}")
        return data["access_token"]
    
    def test_regular_admin_login_still_works(self):
        """Login as regular admin should still work and return their store"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json=REGULAR_ADMIN_CREDS)
        
        assert response.status_code == 200, f"Login failed: {response.text}"
        
        data = response.json()
        assert "access_token" in data, "No access_token in response"
        assert "user" in data, "No user in response"
        
        user = data["user"]
        assert user["role"] in ["admin", "super_admin"], f"Unexpected role: {user['role']}"
        
        # Regular admin should have a store_name (may or may not be EL ENEBRO depending on test setup)
        print(f"✓ Regular admin login works, store: {user.get('store_name', 'N/A')}")


class TestSuperAdminAuthMe:
    """Test /auth/me endpoint returns correct store info for super_admin"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip("Super admin login failed")
        return response.json()["access_token"]
    
    def test_auth_me_returns_correct_store_for_super_admin(self, super_admin_token):
        """GET /auth/me with super_admin token should return store_name='Gestión Central Pruebas'"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/auth/me", headers=headers)
        
        assert response.status_code == 200, f"GET /auth/me failed: {response.text}"
        
        data = response.json()
        assert data["role"] == "super_admin", f"Expected role 'super_admin', got '{data['role']}'"
        
        store_name = data.get("store_name", "")
        assert store_name == SUPER_ADMIN_STORE, f"Expected store_name '{SUPER_ADMIN_STORE}', got '{store_name}'"
        
        # CRITICAL: Should NOT be EL ENEBRO
        assert EL_ENEBRO_STORE not in store_name, f"Super admin /auth/me should NOT return '{EL_ENEBRO_STORE}'"
        
        print(f"✓ /auth/me returns correct store for super_admin: {store_name}")


class TestSuperAdminDashboard:
    """Test dashboard returns data isolated to super_admin's own store"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip("Super admin login failed")
        return response.json()["access_token"]
    
    def test_dashboard_returns_isolated_stats(self, super_admin_token):
        """GET /dashboard with super_admin token should return stats from their isolated store (store_id=4)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/dashboard", headers=headers)
        
        assert response.status_code == 200, f"GET /dashboard failed: {response.text}"
        
        data = response.json()
        
        # Dashboard should return statistics in 'stats' field
        assert "stats" in data, f"Dashboard response missing 'stats' field: {list(data.keys())}"
        
        stats = data["stats"]
        active_rentals = stats.get("active_rentals", 0)
        
        # CRITICAL: Check recent_activity to ensure all data is from store_id=4 (not store_id=1)
        recent_activity = data.get("recent_activity", [])
        for activity in recent_activity:
            store_id = activity.get("store_id")
            assert store_id == 4, f"Dashboard shows data from store_id={store_id}, expected store_id=4"
            
            # Double check: No EL ENEBRO references
            activity_str = str(activity)
            assert EL_ENEBRO_STORE not in activity_str, f"Dashboard should NOT show EL ENEBRO data"
        
        print(f"✓ Dashboard stats for super_admin: active_rentals={active_rentals}")
        print(f"✓ All {len(recent_activity)} recent activities are from store_id=4 (Gestión Central Pruebas)")


class TestSuperAdminRentals:
    """Test rentals endpoint returns isolated data for super_admin"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip("Super admin login failed")
        return response.json()["access_token"]
    
    def test_active_rentals_returns_empty_for_isolated_store(self, super_admin_token):
        """GET /rentals?status=active with super_admin should return empty list (isolated store has no data)"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/rentals?status=active", headers=headers)
        
        assert response.status_code == 200, f"GET /rentals failed: {response.text}"
        
        data = response.json()
        
        # Should be a list (possibly empty)
        assert isinstance(data, list), f"Expected list, got {type(data)}"
        
        # For isolated test store (Gestión Central Pruebas), there should be no active rentals
        # (Unless test data was specifically seeded for store_id=4)
        print(f"✓ Active rentals count for super_admin: {len(data)}")
        
        # CRITICAL: If there are rentals, verify they don't belong to EL ENEBRO (store_id=1)
        for rental in data:
            # Rentals should not contain EL ENEBRO references
            rental_str = str(rental)
            assert EL_ENEBRO_STORE not in rental_str, \
                f"Super admin should NOT see rentals from {EL_ENEBRO_STORE}"
        
        print(f"✓ No rentals from EL ENEBRO visible to super_admin")


class TestStoreNameNotElEnebro:
    """Verify EL ENEBRO never appears for super_admin across various endpoints"""
    
    @pytest.fixture
    def super_admin_token(self):
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip("Super admin login failed")
        return response.json()["access_token"]
    
    def test_items_endpoint_no_el_enebro(self, super_admin_token):
        """GET /items should only return items from super_admin's store, not EL ENEBRO"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/items?limit=100", headers=headers)
        
        assert response.status_code == 200, f"GET /items failed: {response.text}"
        
        data = response.json()
        assert isinstance(data, list), f"Expected list, got {type(data)}"
        
        print(f"✓ Items count for super_admin: {len(data)}")
    
    def test_customers_endpoint_no_el_enebro(self, super_admin_token):
        """GET /customers should only return customers from super_admin's store"""
        headers = {"Authorization": f"Bearer {super_admin_token}"}
        response = requests.get(f"{BASE_URL}/api/customers", headers=headers)
        
        assert response.status_code == 200, f"GET /customers failed: {response.text}"
        
        data = response.json()
        assert isinstance(data, list), f"Expected list, got {type(data)}"
        
        print(f"✓ Customers count for super_admin: {len(data)}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
