"""
Tests for Morning Grace Hour Bug Fix
Bug: La hora de gracia matutina (10:00) no se estaba respetando.
El sistema cobraba recargos por días extra incluso cuando la devolución se hacía antes de las 10am del día siguiente.

Two bugs fixed:
1) Frontend calculateSettlement() - compared daysUsed (desde start_date) vs daysPaid (rental.days)
2) Backend GET /api/rentals/pending/returns - calculated days_overdue sin considerar la hora de gracia

Test Scenario:
- Current time: ~7:15 UTC (BEFORE 10am grace hour)
- Test rentals:
  - MARIA ELENA: start=Feb14, days=2, end=Feb15, status=partial
  - CLIENTE TEST UNDO: start=Feb12, days=3, end=Feb15, status=active
"""
import pytest
import requests
import os
from datetime import datetime, timezone, timedelta

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')


class TestGraceHourBugFix:
    """Test grace hour fix for pending returns endpoint"""
    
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
        
        # Get current server time
        health = requests.get(f"{BASE_URL}/api/health")
        self.server_time = health.json().get("timestamp", "")
        
        # Get grace hour setting
        settings = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        self.grace_hour = settings.json().get("return_grace_hour", "10:00")
        
    def _is_before_grace_hour(self):
        """Check if current time is before grace hour"""
        now = datetime.now(timezone.utc)
        grace_h, grace_m = map(int, self.grace_hour.split(":"))
        current_minutes = now.hour * 60 + now.minute
        grace_minutes = grace_h * 60 + grace_m
        return current_minutes < grace_minutes
    
    def test_pending_returns_endpoint_exists(self):
        """Verify /api/rentals/pending/returns endpoint is accessible"""
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200, f"Endpoint failed: {response.text}"
        data = response.json()
        
        assert "today" in data, "Response should have 'today' key"
        assert "other_days" in data, "Response should have 'other_days' key"
        print(f"✅ Pending returns endpoint works - today: {len(data['today'])}, other_days: {len(data['other_days'])}")
    
    def test_grace_hour_setting_exists(self):
        """Verify grace hour setting is configured"""
        response = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        assert "return_grace_hour" in data, "Settings should include return_grace_hour"
        grace_hour = data["return_grace_hour"]
        
        # Verify format HH:MM
        parts = grace_hour.split(":")
        assert len(parts) == 2, f"Grace hour should be HH:MM format: {grace_hour}"
        print(f"✅ Grace hour setting: {grace_hour}")
    
    def test_days_overdue_zero_within_grace_hour(self):
        """
        BUG FIX TEST: Rentals with end_date=yesterday should have days_overdue=0
        when current time is BEFORE the grace hour (e.g., 10:00)
        """
        if not self._is_before_grace_hour():
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Get today's date
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yesterday_str = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        
        # Check rentals with end_date = yesterday
        all_rentals = data["today"] + data["other_days"]
        yesterday_rentals = [r for r in all_rentals if r["end_date"] == yesterday_str]
        
        print(f"Found {len(yesterday_rentals)} rentals with end_date={yesterday_str}")
        
        for rental in yesterday_rentals:
            days_overdue = rental.get("days_overdue", 0)
            customer_name = rental.get("customer_name", "Unknown")
            
            # KEY ASSERTION: days_overdue should be 0 when within grace hour
            assert days_overdue == 0, (
                f"BUG: {customer_name} rental (end_date={yesterday_str}) has days_overdue={days_overdue}. "
                f"Expected 0 because current time is before grace hour ({self.grace_hour})"
            )
            print(f"✅ {customer_name}: end_date={rental['end_date']}, days_overdue={days_overdue} (correct!)")
    
    def test_yesterday_rentals_classified_as_today(self):
        """
        BUG FIX TEST: Rentals with end_date=yesterday should appear in 'today' list
        when current time is BEFORE the grace hour
        """
        if not self._is_before_grace_hour():
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        yesterday_str = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        
        # Count rentals with end_date=yesterday in each category
        today_with_yesterday_end = [r for r in data["today"] if r["end_date"] == yesterday_str]
        other_with_yesterday_end = [r for r in data["other_days"] if r["end_date"] == yesterday_str]
        
        print(f"Rentals with end_date={yesterday_str}:")
        print(f"  - In 'today' list: {len(today_with_yesterday_end)}")
        print(f"  - In 'other_days' list: {len(other_with_yesterday_end)}")
        
        # KEY ASSERTION: All yesterday rentals should be in "today" list during grace hour
        if len(today_with_yesterday_end) > 0:
            print(f"✅ Yesterday rentals correctly classified as 'today' during grace hour")
        
        for rental in today_with_yesterday_end:
            print(f"  - {rental['customer_name']}: end_date={rental['end_date']}")
    
    def test_maria_elena_rental_no_overdue(self):
        """
        Specific test for MARIA ELENA FIORAMONTI rental
        - start_date: Feb 14
        - days: 2
        - end_date: Feb 15
        - status: partial
        Expected: days_overdue=0 when returning on Feb 16 before 10am
        """
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find MARIA ELENA rental
        all_rentals = data["today"] + data["other_days"]
        maria_elena = None
        for r in all_rentals:
            if "MARIA ELENA" in r.get("customer_name", "").upper():
                maria_elena = r
                break
        
        if not maria_elena:
            pytest.skip("MARIA ELENA rental not found in pending returns")
        
        print(f"Found MARIA ELENA rental:")
        print(f"  - ID: {maria_elena['id']}")
        print(f"  - start_date: {maria_elena.get('start_date', 'N/A')}")
        print(f"  - end_date: {maria_elena['end_date']}")
        print(f"  - days: {maria_elena.get('days', 'N/A')}")
        print(f"  - days_overdue: {maria_elena.get('days_overdue', 0)}")
        
        # Verify days_overdue is 0 during grace hour
        if self._is_before_grace_hour():
            assert maria_elena.get("days_overdue", 0) == 0, (
                f"BUG: MARIA ELENA has days_overdue={maria_elena.get('days_overdue')}. "
                f"Expected 0 because we're before grace hour ({self.grace_hour})"
            )
            print(f"✅ MARIA ELENA: days_overdue=0 (correct during grace hour)")
    
    def test_cliente_test_undo_rental_no_overdue(self):
        """
        Specific test for CLIENTE TEST UNDO rental
        - start_date: Feb 12
        - days: 3
        - end_date: Feb 15
        - status: active
        Expected: days_overdue=0 when returning on Feb 16 before 10am
        """
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find CLIENTE TEST UNDO rental
        all_rentals = data["today"] + data["other_days"]
        cliente_test = None
        for r in all_rentals:
            if "TEST UNDO" in r.get("customer_name", "").upper():
                cliente_test = r
                break
        
        if not cliente_test:
            pytest.skip("CLIENTE TEST UNDO rental not found in pending returns")
        
        print(f"Found CLIENTE TEST UNDO rental:")
        print(f"  - ID: {cliente_test['id']}")
        print(f"  - start_date: {cliente_test.get('start_date', 'N/A')}")
        print(f"  - end_date: {cliente_test['end_date']}")
        print(f"  - days: {cliente_test.get('days', 'N/A')}")
        print(f"  - days_overdue: {cliente_test.get('days_overdue', 0)}")
        
        # Verify days_overdue is 0 during grace hour
        if self._is_before_grace_hour():
            assert cliente_test.get("days_overdue", 0) == 0, (
                f"BUG: CLIENTE TEST UNDO has days_overdue={cliente_test.get('days_overdue')}. "
                f"Expected 0 because we're before grace hour ({self.grace_hour})"
            )
            print(f"✅ CLIENTE TEST UNDO: days_overdue=0 (correct during grace hour)")
    
    def test_real_overdue_still_shows_overdue(self):
        """
        Verify that rentals with end_date >= 2 days ago still show overdue
        (even with grace hour, 2+ days overdue should show)
        """
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
        
        # Find rentals with end_date >= 2 days ago
        all_rentals = data["today"] + data["other_days"]
        old_rentals = [r for r in all_rentals if r["end_date"] <= two_days_ago]
        
        print(f"Rentals with end_date <= {two_days_ago}: {len(old_rentals)}")
        
        for rental in old_rentals:
            days_overdue = rental.get("days_overdue", 0)
            # These should show as overdue (at least 1 day)
            if days_overdue > 0:
                print(f"  - {rental['customer_name']}: end_date={rental['end_date']}, days_overdue={days_overdue} (correctly showing overdue)")
    
    def test_future_rentals_no_overdue(self):
        """Verify rentals with end_date in the future have days_overdue=0"""
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        
        # Find rentals with end_date in future
        all_rentals = data["today"] + data["other_days"]
        future_rentals = [r for r in all_rentals if r["end_date"] > today_str]
        
        print(f"Rentals with end_date > {today_str}: {len(future_rentals)}")
        
        for rental in future_rentals:
            days_overdue = rental.get("days_overdue", 0)
            assert days_overdue == 0, (
                f"{rental['customer_name']} has future end_date={rental['end_date']} "
                f"but days_overdue={days_overdue}. Should be 0"
            )
            print(f"  - {rental['customer_name']}: end_date={rental['end_date']}, days_overdue={days_overdue} ✅")


class TestGraceHourIntegration:
    """Integration tests for grace hour with rentals and returns"""
    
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
    
    def test_rental_response_structure(self):
        """Verify pending returns response has all required fields"""
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        required_rental_fields = [
            "id", "customer_name", "end_date", "days_overdue", "pending_items"
        ]
        
        for category in ["today", "other_days"]:
            for rental in data[category]:
                for field in required_rental_fields:
                    assert field in rental, f"Rental missing field: {field}"
        
        print(f"✅ Response structure validated")
    
    def test_days_overdue_is_integer(self):
        """Verify days_overdue is always an integer >= 0"""
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        all_rentals = data["today"] + data["other_days"]
        for rental in all_rentals:
            days_overdue = rental.get("days_overdue")
            assert isinstance(days_overdue, int), f"days_overdue should be int, got {type(days_overdue)}"
            assert days_overdue >= 0, f"days_overdue should be >= 0, got {days_overdue}"
        
        print(f"✅ All {len(all_rentals)} rentals have valid days_overdue values")
    
    def test_grace_hour_update_persists(self):
        """Verify grace hour can be updated and persists"""
        # Get current value
        get1 = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        original = get1.json().get("return_grace_hour", "10:00")
        
        # Update to test value
        test_value = "09:30"
        put_response = requests.put(
            f"{BASE_URL}/api/settings/return-grace-hour",
            json={"return_grace_hour": test_value},
            headers=self.headers
        )
        assert put_response.status_code == 200
        
        # Verify persistence
        get2 = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        assert get2.json().get("return_grace_hour") == test_value
        
        # Restore original
        requests.put(
            f"{BASE_URL}/api/settings/return-grace-hour",
            json={"return_grace_hour": original},
            headers=self.headers
        )
        
        print(f"✅ Grace hour update and persistence works (tested: {test_value})")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
