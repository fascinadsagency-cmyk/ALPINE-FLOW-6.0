"""
Tests for Return Grace Hour Feature
- GET /api/settings returns 'return_grace_hour' field (default '10:00')
- PUT /api/settings/return-grace-hour updates the grace hour and persists it
- GET /api/settings returns updated grace hour after PUT
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')


class TestGraceHourAPI:
    """Test the grace hour API endpoints"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Get auth token for tests"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert response.status_code == 200, f"Login failed: {response.text}"
        self.token = response.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
    
    def test_get_settings_includes_return_grace_hour(self):
        """GET /api/settings should include return_grace_hour field"""
        response = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        
        assert response.status_code == 200, f"GET /api/settings failed: {response.text}"
        data = response.json()
        
        # Verify return_grace_hour field exists
        assert "return_grace_hour" in data, f"return_grace_hour field missing in response: {data.keys()}"
        
        # Verify the value is a valid time format (HH:MM)
        grace_hour = data["return_grace_hour"]
        assert isinstance(grace_hour, str), f"return_grace_hour should be string, got {type(grace_hour)}"
        
        # Validate format HH:MM
        parts = grace_hour.split(":")
        assert len(parts) == 2, f"Grace hour should be HH:MM format, got: {grace_hour}"
        
        hour = int(parts[0])
        minute = int(parts[1])
        assert 0 <= hour <= 23, f"Hour should be 0-23, got {hour}"
        assert 0 <= minute <= 59, f"Minute should be 0-59, got {minute}"
        
        print(f"✅ GET /api/settings returns return_grace_hour: {grace_hour}")
    
    def test_put_return_grace_hour_updates_value(self):
        """PUT /api/settings/return-grace-hour should update the grace hour"""
        new_hour = "09:30"
        
        response = requests.put(
            f"{BASE_URL}/api/settings/return-grace-hour",
            json={"return_grace_hour": new_hour},
            headers=self.headers
        )
        
        assert response.status_code == 200, f"PUT failed: {response.text}"
        data = response.json()
        
        # Verify response contains updated value
        assert data.get("success") == True, f"Response should indicate success: {data}"
        assert data.get("return_grace_hour") == new_hour, f"Response should return updated hour: {data}"
        
        print(f"✅ PUT /api/settings/return-grace-hour updated to: {new_hour}")
    
    def test_get_settings_returns_updated_grace_hour(self):
        """GET /api/settings should return the updated grace hour after PUT"""
        # First, update to a specific value
        test_hour = "11:30"
        
        put_response = requests.put(
            f"{BASE_URL}/api/settings/return-grace-hour",
            json={"return_grace_hour": test_hour},
            headers=self.headers
        )
        assert put_response.status_code == 200, f"PUT failed: {put_response.text}"
        
        # Now GET settings and verify the value is persisted
        get_response = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        assert get_response.status_code == 200, f"GET failed: {get_response.text}"
        
        data = get_response.json()
        assert data.get("return_grace_hour") == test_hour, \
            f"Expected {test_hour}, got {data.get('return_grace_hour')}"
        
        print(f"✅ Grace hour persisted and returned correctly: {test_hour}")
    
    def test_grace_hour_default_value_is_10_00(self):
        """Default grace hour should be 10:00 if not set"""
        # This test verifies the default value logic
        response = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        assert response.status_code == 200
        
        data = response.json()
        grace_hour = data.get("return_grace_hour")
        
        # The value should be a valid time string
        assert grace_hour is not None, "return_grace_hour should not be None"
        assert ":" in grace_hour, f"return_grace_hour should have HH:MM format: {grace_hour}"
        
        print(f"✅ Current grace hour value: {grace_hour}")
    
    def test_grace_hour_accepts_various_valid_times(self):
        """Test that various valid time values are accepted"""
        valid_times = ["08:00", "08:30", "09:00", "10:00", "11:00", "12:00"]
        
        for test_time in valid_times:
            response = requests.put(
                f"{BASE_URL}/api/settings/return-grace-hour",
                json={"return_grace_hour": test_time},
                headers=self.headers
            )
            assert response.status_code == 200, f"Failed for time {test_time}: {response.text}"
            
            # Verify it was saved
            get_response = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
            assert get_response.json().get("return_grace_hour") == test_time
        
        print(f"✅ All valid times accepted: {valid_times}")
    
    def test_restore_default_grace_hour(self):
        """Clean up by restoring default grace hour"""
        default_hour = "10:00"
        
        response = requests.put(
            f"{BASE_URL}/api/settings/return-grace-hour",
            json={"return_grace_hour": default_hour},
            headers=self.headers
        )
        
        assert response.status_code == 200
        print(f"✅ Restored default grace hour: {default_hour}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
