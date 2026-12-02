from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

PASSWORD = "a-Strong-pass-123"


class SignupTests(TestCase):
    url = reverse("signup")

    def signup(self, username="ana", email="ana@example.com"):
        return self.client.post(self.url, {
            "username": username, "email": email,
            "password1": PASSWORD, "password2": PASSWORD,
        })

    def test_signup_creates_user_and_logs_in(self):
        response = self.signup()
        self.assertRedirects(response, reverse("alerts:list"))
        user = User.objects.get(username="ana")
        self.assertEqual(user.email, "ana@example.com")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_email_is_required(self):
        self.signup(email="")
        self.assertFalse(User.objects.exists())

    def test_email_must_be_unique_ignoring_case(self):
        self.signup()
        self.client.logout()  # signup logs in, and logged-in users are redirected away
        response = self.signup(username="other", email="ANA@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_logged_in_user_is_sent_to_alerts(self):
        User.objects.create_user("ana", "ana@example.com", PASSWORD)
        self.client.login(username="ana", password=PASSWORD)
        self.assertRedirects(self.client.get(self.url), reverse("alerts:list"))


class LoginLogoutTests(TestCase):
    def setUp(self):
        User.objects.create_user("ana", "ana@example.com", PASSWORD)

    def test_login_and_logout(self):
        response = self.client.post(reverse("login"), {"username": "ana", "password": PASSWORD})
        self.assertRedirects(response, reverse("alerts:list"))
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("index"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_nav_shows_user_when_logged_in(self):
        self.client.login(username="ana", password=PASSWORD)
        self.assertContains(self.client.get(reverse("index")), "Log out (ana)")
