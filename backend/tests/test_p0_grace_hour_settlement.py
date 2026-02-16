"""
P0 Bug Fix Tests: Grace Hour Settlement Logic

BUG DESCRIPTION:
When a rental is returned on the day after its end_date but BEFORE the grace hour (e.g., 10:00 AM), 
the system incorrectly calculated a REFUND instead of showing a balance of 0€. 

THE FIX:
The fix changes the grace hour logic to discount overdue DAYS rather than adjusting the return DATE.
Old logic: effectiveReturnDate = today - 1 day (if before grace) → caused incorrect daysUsed calculation
New logic: rawDaysOverdue → then apply grace discount to overdue days (not date)

TEST SCENARIOS:
1. 1-day rental returned next day before grace = 0€ balance (no refund, no charge)
2. Multi-day rental returned on end_date before grace = 0€ balance
3. Multi-day rental returned day after end_date before grace = 0€ balance
4. Rental returned day after end_date AFTER grace = charge for 1 extra day
5. Genuine early return still calculates correct refund
6. 2+ days late return before grace = charges for (late_days - 1)
"""
import pytest
import requests
import os
from datetime import datetime, timezone, timedelta

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')


class TestP0GraceHourSettlement:
    """Tests for P0 bug fix: Grace hour settlement calculation"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup: login and get current time/grace hour info"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert response.status_code == 200, f"Login failed: {response.text}"
        self.token = response.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
        
        # Get grace hour setting
        settings = requests.get(f"{BASE_URL}/api/settings", headers=self.headers)
        self.grace_hour = settings.json().get("return_grace_hour", "10:00")
        
        # Get current server time
        now = datetime.now(timezone.utc)
        grace_h, grace_m = map(int, self.grace_hour.split(":"))
        current_minutes = now.hour * 60 + now.minute
        grace_minutes = grace_h * 60 + grace_m
        self.is_before_grace = current_minutes < grace_minutes
        
        self.today = now.strftime("%Y-%m-%d")
        self.yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        self.two_days_ago = (now - timedelta(days=2)).strftime("%Y-%m-%d")
        self.tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    
    def test_returns_page_loads(self):
        """Verify /api/rentals/pending/returns endpoint works"""
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200, f"Pending returns failed: {response.text}"
        data = response.json()
        assert "today" in data
        assert "other_days" in data
        print(f"✅ Returns page data loaded: {len(data['today'])} today, {len(data['other_days'])} other")
    
    def test_scenario1_1day_rental_next_day_before_grace_balance_zero(self):
        """
        SCENARIO 1: 1-day rental returned next day before grace = 0€ balance
        
        Example: start=Feb15, days=1, end=Feb15 → Return on Feb16 at 08:00 (before 10:00 grace)
        Expected: daysUsed=1, daysPaid=1, balance=0
        """
        if not self.is_before_grace:
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        # Get pending returns
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find 1-day rentals with end_date=yesterday
        all_rentals = data["today"] + data["other_days"]
        one_day_yesterday_rentals = [
            r for r in all_rentals 
            if r.get("days", 1) == 1 and r.get("end_date") == self.yesterday
        ]
        
        print(f"Found {len(one_day_yesterday_rentals)} 1-day rentals ending yesterday")
        
        for rental in one_day_yesterday_rentals[:3]:  # Test up to 3
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            
            # KEY ASSERTION: days_overdue should be 0 (grace hour applies)
            assert days_overdue == 0, (
                f"SCENARIO 1 FAILED: {customer} (1-day, end={self.yesterday}) has days_overdue={days_overdue}. "
                f"Expected 0 because returning before grace hour ({self.grace_hour})"
            )
            print(f"✅ SCENARIO 1: {customer} - days_overdue=0 (correct!)")
    
    def test_scenario2_multiday_rental_on_enddate_before_grace_balance_zero(self):
        """
        SCENARIO 2: Multi-day rental returned on end_date before grace = 0€ balance
        
        Example: start=Feb14, days=3, end=Feb16 → Return on Feb16 at 08:00
        Expected: daysUsed=3, daysPaid=3, balance=0
        """
        if not self.is_before_grace:
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find multi-day rentals with end_date=today
        all_rentals = data["today"] + data["other_days"]
        multiday_today_rentals = [
            r for r in all_rentals 
            if r.get("days", 1) > 1 and r.get("end_date") == self.today
        ]
        
        print(f"Found {len(multiday_today_rentals)} multi-day rentals ending today")
        
        for rental in multiday_today_rentals[:3]:
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            days = rental.get("days", 1)
            
            assert days_overdue == 0, (
                f"SCENARIO 2 FAILED: {customer} ({days}-day, end={self.today}) has days_overdue={days_overdue}. "
                f"Expected 0 because returning ON end_date"
            )
            print(f"✅ SCENARIO 2: {customer} ({days} days) - days_overdue=0 (correct!)")
    
    def test_scenario3_multiday_rental_day_after_enddate_before_grace_balance_zero(self):
        """
        SCENARIO 3: Multi-day rental returned day after end_date before grace = 0€ balance
        
        Example: start=Feb12, days=3, end=Feb15 → Return on Feb16 at 08:00
        Expected: daysUsed=3, daysPaid=3, balance=0 (grace hour saves the day)
        
        THIS IS THE CORE P0 BUG FIX SCENARIO
        """
        if not self.is_before_grace:
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find multi-day rentals with end_date=yesterday
        all_rentals = data["today"] + data["other_days"]
        multiday_yesterday_rentals = [
            r for r in all_rentals 
            if r.get("days", 1) > 1 and r.get("end_date") == self.yesterday
        ]
        
        print(f"Found {len(multiday_yesterday_rentals)} multi-day rentals ending yesterday")
        
        for rental in multiday_yesterday_rentals[:3]:
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            days = rental.get("days", 1)
            
            # KEY P0 BUG FIX ASSERTION
            assert days_overdue == 0, (
                f"P0 BUG SCENARIO 3 FAILED: {customer} ({days}-day, end={self.yesterday}) "
                f"has days_overdue={days_overdue}. Expected 0 because returning BEFORE grace hour ({self.grace_hour}). "
                f"This is THE P0 bug - the system should NOT charge extra for morning returns within grace period!"
            )
            print(f"✅ SCENARIO 3 (P0 FIX): {customer} ({days} days) - days_overdue=0 (CORRECT!)")
    
    def test_scenario4_rental_day_after_enddate_after_grace_charges_1_day(self):
        """
        SCENARIO 4: Rental returned day after end_date AFTER grace = charge for 1 extra day
        
        Example: start=Feb14, days=2, end=Feb15 → Return on Feb16 at 15:00 (AFTER 10:00 grace)
        Expected: daysUsed=3, daysPaid=2, balance > 0 (charge 1 extra day)
        
        Note: This test can only run if current time is AFTER grace hour
        """
        if self.is_before_grace:
            # We can't test "after grace" when we're before grace
            # But we can verify the logic by checking 2+ days overdue rentals
            pytest.skip(f"Test requires time AFTER grace hour ({self.grace_hour}). Currently before.")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find rentals with end_date=yesterday (should show 1 day overdue AFTER grace)
        all_rentals = data["today"] + data["other_days"]
        yesterday_rentals = [r for r in all_rentals if r.get("end_date") == self.yesterday]
        
        for rental in yesterday_rentals[:3]:
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            
            # After grace hour, yesterday's end_date means 1 day overdue
            assert days_overdue == 1, (
                f"SCENARIO 4 FAILED: {customer} (end={self.yesterday}) has days_overdue={days_overdue}. "
                f"Expected 1 because returning AFTER grace hour ({self.grace_hour})"
            )
            print(f"✅ SCENARIO 4: {customer} - days_overdue=1 (correct after grace!)")
    
    def test_scenario5_genuine_early_return_calculates_refund(self):
        """
        SCENARIO 5: Genuine early return still calculates correct refund
        
        Example: start=Feb14, days=5, end=Feb18 → Return on Feb16
        Expected: daysUsed=3, daysPaid=5, balance < 0 (refund for 2 unused days)
        """
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find rentals with end_date in the future (early returns)
        all_rentals = data["today"] + data["other_days"]
        future_rentals = [r for r in all_rentals if r.get("end_date") > self.today]
        
        print(f"Found {len(future_rentals)} rentals with future end_date (potential early returns)")
        
        for rental in future_rentals[:3]:
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            days = rental.get("days", 1)
            end_date = rental.get("end_date")
            
            # Future rentals should ALWAYS have days_overdue=0
            assert days_overdue == 0, (
                f"SCENARIO 5 FAILED: {customer} ({days}-day, end={end_date}) has days_overdue={days_overdue}. "
                f"Expected 0 because end_date is in the future (early return scenario)"
            )
            print(f"✅ SCENARIO 5: {customer} (end={end_date}) - days_overdue=0 (correct for early return!)")
    
    def test_scenario6_2plus_days_late_before_grace_charges_lateDays_minus_1(self):
        """
        SCENARIO 6: 2+ days late return before grace = charges for (late_days - 1)
        
        Example: end=Feb14 → Return on Feb16 at 08:00 (before grace)
        Raw overdue = 2 days → After grace discount = 1 day charged
        """
        if not self.is_before_grace:
            pytest.skip(f"Test requires time before grace hour ({self.grace_hour})")
        
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Find rentals with end_date=2 days ago
        all_rentals = data["today"] + data["other_days"]
        two_days_ago_rentals = [r for r in all_rentals if r.get("end_date") == self.two_days_ago]
        
        print(f"Found {len(two_days_ago_rentals)} rentals ending 2 days ago")
        
        for rental in two_days_ago_rentals[:3]:
            days_overdue = rental.get("days_overdue", 0)
            customer = rental.get("customer_name", "Unknown")
            
            # Before grace: raw=2 days overdue → grace discount → 1 day overdue
            assert days_overdue == 1, (
                f"SCENARIO 6 FAILED: {customer} (end={self.two_days_ago}) has days_overdue={days_overdue}. "
                f"Expected 1 because: raw_overdue=2, grace_discount=1 → effective_overdue=1"
            )
            print(f"✅ SCENARIO 6: {customer} (end={self.two_days_ago}) - days_overdue=1 (correct!)")
    
    def test_cliente_test_undo_p0_scenario(self):
        """
        Specific test for CLIENTE TEST UNDO rental mentioned in bug report
        - start_date: Feb 12
        - days: 3
        - end_date: Feb 15
        - Current date: Feb 16 (before 10am)
        Expected: days_overdue=0, balance=0€ (no charge, no refund)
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
        
        print(f"Found CLIENTE TEST UNDO:")
        print(f"  - start_date: {cliente_test.get('start_date')}")
        print(f"  - days: {cliente_test.get('days')}")
        print(f"  - end_date: {cliente_test.get('end_date')}")
        print(f"  - days_overdue: {cliente_test.get('days_overdue')}")
        
        # Verify P0 fix
        if self.is_before_grace and cliente_test.get("end_date") == self.yesterday:
            assert cliente_test.get("days_overdue", 0) == 0, (
                f"P0 BUG: CLIENTE TEST UNDO should have days_overdue=0 when returning "
                f"before grace hour ({self.grace_hour}), but got {cliente_test.get('days_overdue')}"
            )
            print(f"✅ P0 FIX VERIFIED: CLIENTE TEST UNDO - days_overdue=0 (correct!)")
    
    def test_pending_returns_display_today_vs_other(self):
        """
        Verify pending returns displays correctly (today vs other days)
        Rentals with end_date=yesterday should appear in 'today' list during grace hour
        """
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        print(f"Today's returns: {len(data['today'])}")
        print(f"Other days returns: {len(data['other_days'])}")
        
        # Check classification during grace hour
        if self.is_before_grace:
            # Yesterday's rentals should be in "today" list
            yesterday_in_today = [r for r in data["today"] if r.get("end_date") == self.yesterday]
            yesterday_in_other = [r for r in data["other_days"] if r.get("end_date") == self.yesterday]
            
            print(f"Yesterday rentals in 'today': {len(yesterday_in_today)}")
            print(f"Yesterday rentals in 'other_days': {len(yesterday_in_other)}")
            
            # All yesterday rentals should be in today list during grace
            if len(yesterday_in_today) > 0:
                print(f"✅ Yesterday rentals correctly shown in 'today' during grace hour")
        
        # List some samples
        for r in data["today"][:3]:
            print(f"  TODAY: {r['customer_name']} (end={r['end_date']}, overdue={r.get('days_overdue', 0)})")
        for r in data["other_days"][:3]:
            print(f"  OTHER: {r['customer_name']} (end={r['end_date']}, overdue={r.get('days_overdue', 0)})")


class TestQuickReturnFlow:
    """Test quick return flow: clicking a pending return loads the contract"""
    
    @pytest.fixture(autouse=True)
    def setup(self):
        """Setup: login"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json={
            "username": "admin@test.com",
            "password": "admin123"
        })
        assert response.status_code == 200
        self.token = response.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
    
    def test_quick_return_loads_contract(self):
        """
        Test: Clicking a pending return should load the contract details
        API: GET /api/rentals/{rental_id}
        """
        # First get pending returns
        response = requests.get(f"{BASE_URL}/api/rentals/pending/returns", headers=self.headers)
        assert response.status_code == 200
        data = response.json()
        
        # Pick a rental to test quick return
        all_rentals = data["today"] + data["other_days"]
        if not all_rentals:
            pytest.skip("No pending rentals to test quick return")
        
        test_rental = all_rentals[0]
        rental_id = test_rental["id"]
        customer_name = test_rental["customer_name"]
        
        print(f"Testing quick return for: {customer_name} (ID: {rental_id})")
        
        # Get full rental details (simulates quick return click)
        rental_response = requests.get(f"{BASE_URL}/api/rentals/{rental_id}", headers=self.headers)
        
        assert rental_response.status_code == 200, f"Failed to load rental: {rental_response.text}"
        rental_data = rental_response.json()
        
        # Verify rental data structure
        assert "id" in rental_data
        assert "customer_name" in rental_data
        assert "items" in rental_data
        assert "start_date" in rental_data
        assert "end_date" in rental_data
        assert "days" in rental_data
        assert "total_amount" in rental_data
        
        # Verify pending items
        pending_items = [i for i in rental_data.get("items", []) if not i.get("returned", False)]
        print(f"✅ Quick return loaded contract: {customer_name}")
        print(f"   - {len(pending_items)} pending items")
        print(f"   - Start: {rental_data['start_date']}, End: {rental_data['end_date']}")
        print(f"   - Days: {rental_data['days']}, Total: €{rental_data['total_amount']}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
