"""
Email Templates API Tests - SkiFlow Rental
Tests for email template CRUD endpoints (super admin only)
"""
import pytest
import requests
import os

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')

# Test credentials
SUPER_ADMIN_CREDS = {"username": "admin_master", "password": "admin123"}  # super_admin role
REGULAR_ADMIN_CREDS = {"username": "admin@test.com", "password": "admin123"}  # regular admin role

EXPECTED_TEMPLATES = ["welcome_saas", "subscription_upgraded", "invoice_paid", "payment_failed"]


class TestEmailTemplatesAPI:
    """Email template CRUD tests - requires super_admin role"""
    
    @pytest.fixture(scope="class")
    def super_admin_token(self):
        """Get super_admin auth token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json=SUPER_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip(f"Super admin login failed: {response.text}")
        data = response.json()
        assert data.get("user", {}).get("role") == "super_admin", "User is not super_admin"
        return data["access_token"]
    
    @pytest.fixture(scope="class")
    def regular_admin_token(self):
        """Get regular admin auth token"""
        response = requests.post(f"{BASE_URL}/api/auth/login", json=REGULAR_ADMIN_CREDS)
        if response.status_code != 200:
            pytest.skip(f"Regular admin login failed: {response.text}")
        data = response.json()
        assert data.get("user", {}).get("role") in ["admin", "employee"], "User should not be super_admin"
        return data["access_token"]
    
    def test_get_all_templates_as_super_admin(self, super_admin_token):
        """GET /api/admin/email-templates returns 4 templates with required fields"""
        response = requests.get(
            f"{BASE_URL}/api/admin/email-templates",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "templates" in data, "Response should have 'templates' key"
        
        templates = data["templates"]
        assert len(templates) >= 4, f"Expected at least 4 templates, got {len(templates)}"
        
        # Check all expected templates exist
        aliases = [t["alias"] for t in templates]
        for expected in EXPECTED_TEMPLATES:
            assert expected in aliases, f"Template '{expected}' not found"
        
        # Check each template has required fields
        for tpl in templates:
            assert "alias" in tpl
            assert "name" in tpl
            assert "subject" in tpl
            assert "body" in tpl
            assert "active" in tpl or tpl.get("active") is None  # active can be missing (defaults True)
            assert "variables" in tpl, "Template should have 'variables' list"
        
        print(f"✓ GET /api/admin/email-templates: Found {len(templates)} templates with all required fields")
    
    def test_get_single_template_welcome_saas(self, super_admin_token):
        """GET /api/admin/email-templates/welcome_saas returns template detail"""
        response = requests.get(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        tpl = response.json()
        assert tpl["alias"] == "welcome_saas"
        assert "subject" in tpl
        assert "body" in tpl
        assert "variables" in tpl
        
        # Check expected variables for welcome_saas
        expected_vars = ["shop_name", "plan_name", "trial_end_date", "login_url"]
        for var in expected_vars:
            assert var in tpl["variables"], f"Variable '{var}' not found in template"
        
        print(f"✓ GET /api/admin/email-templates/welcome_saas: Variables = {tpl['variables']}")
    
    def test_get_template_not_found(self, super_admin_token):
        """GET /api/admin/email-templates/nonexistent returns 404"""
        response = requests.get(
            f"{BASE_URL}/api/admin/email-templates/nonexistent_template",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 404, f"Expected 404, got {response.status_code}"
        print("✓ GET nonexistent template returns 404")
    
    def test_update_template_welcome_saas(self, super_admin_token):
        """PUT /api/admin/email-templates/welcome_saas updates subject and body"""
        # First get current template
        get_response = requests.get(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert get_response.status_code == 200
        original = get_response.json()
        
        # Update with modified subject
        test_subject = original["subject"] + " [TEST]"
        update_response = requests.put(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={
                "subject": test_subject,
                "body": original["body"],
                "active": True
            }
        )
        assert update_response.status_code == 200, f"Update failed: {update_response.text}"
        
        # Verify update
        verify_response = requests.get(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert verify_response.status_code == 200
        updated = verify_response.json()
        assert "[TEST]" in updated["subject"], "Subject not updated"
        
        # Restore original
        restore_response = requests.put(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {super_admin_token}"},
            json={
                "subject": original["subject"],
                "body": original["body"],
                "active": original.get("active", True)
            }
        )
        assert restore_response.status_code == 200
        print("✓ PUT /api/admin/email-templates/welcome_saas: Update and restore successful")
    
    def test_get_email_logs(self, super_admin_token):
        """GET /api/admin/email-logs returns logs array"""
        response = requests.get(
            f"{BASE_URL}/api/admin/email-logs",
            headers={"Authorization": f"Bearer {super_admin_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "logs" in data, "Response should have 'logs' key"
        assert isinstance(data["logs"], list), "Logs should be an array"
        print(f"✓ GET /api/admin/email-logs: Found {len(data['logs'])} log entries")
    
    def test_regular_admin_cannot_access_templates(self, regular_admin_token):
        """Regular admin (non-super_admin) should get 403 on email template endpoints"""
        endpoints = [
            ("GET", f"{BASE_URL}/api/admin/email-templates"),
            ("GET", f"{BASE_URL}/api/admin/email-templates/welcome_saas"),
            ("GET", f"{BASE_URL}/api/admin/email-logs"),
        ]
        
        for method, url in endpoints:
            if method == "GET":
                response = requests.get(url, headers={"Authorization": f"Bearer {regular_admin_token}"})
            
            assert response.status_code == 403, \
                f"{method} {url.split('/api')[-1]} should return 403 for regular admin, got {response.status_code}"
        
        print("✓ Regular admin gets 403 on all email template endpoints")
    
    def test_regular_admin_cannot_update_template(self, regular_admin_token):
        """Regular admin should get 403 when trying to update template"""
        response = requests.put(
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            headers={"Authorization": f"Bearer {regular_admin_token}"},
            json={
                "subject": "Hacked subject",
                "body": "<p>Hacked body</p>",
                "active": True
            }
        )
        assert response.status_code == 403, \
            f"PUT template should return 403 for regular admin, got {response.status_code}"
        print("✓ Regular admin gets 403 when trying to update template")
    
    def test_unauthenticated_access_denied(self):
        """Unauthenticated requests should get 401/403"""
        endpoints = [
            f"{BASE_URL}/api/admin/email-templates",
            f"{BASE_URL}/api/admin/email-templates/welcome_saas",
            f"{BASE_URL}/api/admin/email-logs",
        ]
        
        for url in endpoints:
            response = requests.get(url)
            assert response.status_code in [401, 403], \
                f"Unauthenticated request to {url} should return 401/403, got {response.status_code}"
        
        print("✓ Unauthenticated requests are denied")
    
    def test_all_four_templates_exist_with_correct_variables(self, super_admin_token):
        """Verify all 4 templates exist with their expected variables"""
        template_variables = {
            "welcome_saas": ["shop_name", "plan_name", "trial_end_date", "login_url"],
            "subscription_upgraded": ["shop_name", "old_plan_name", "plan_name", "amount_paid", "next_billing_date"],
            "invoice_paid": ["shop_name", "plan_name", "amount_paid", "next_billing_date", "invoice_url"],
            "payment_failed": ["shop_name", "plan_name", "amount_due", "retry_date", "update_payment_url"],
        }
        
        for alias, expected_vars in template_variables.items():
            response = requests.get(
                f"{BASE_URL}/api/admin/email-templates/{alias}",
                headers={"Authorization": f"Bearer {super_admin_token}"}
            )
            assert response.status_code == 200, f"Template '{alias}' not found"
            
            tpl = response.json()
            assert tpl["alias"] == alias
            for var in expected_vars:
                assert var in tpl.get("variables", []), f"Variable '{var}' missing from '{alias}'"
            
            print(f"  ✓ {alias}: {len(expected_vars)} variables OK")
        
        print("✓ All 4 templates verified with correct variables")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
