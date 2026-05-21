import unittest

from calendar_sync.oauth import OAuthProvider, pkce_challenge
from calendar_sync.providers.google import google_time


class OAuthTests(unittest.TestCase):
    def test_pkce_challenge_matches_rfc_example(self):
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        self.assertEqual(pkce_challenge(verifier), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")

    def test_google_authorization_url_contains_offline_access_params(self):
        provider = OAuthProvider(
            name="google",
            client_id="client",
            client_secret="secret",
            auth_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            redirect_uri="http://127.0.0.1:8000/auth/google/callback",
            scopes="scope-a scope-b",
        )
        url = provider.authorization_url("state", "verifier")
        self.assertIn("access_type=offline", url)
        self.assertIn("prompt=consent", url)
        self.assertIn("response_type=code", url)

    def test_google_time_adds_utc_timezone_for_naive_datetime(self):
        self.assertEqual(
            google_time("2026-05-22T13:00:00"),
            {"dateTime": "2026-05-22T13:00:00", "timeZone": "UTC"},
        )
        self.assertEqual(
            google_time("2026-05-22T13:00:00+05:00"),
            {"dateTime": "2026-05-22T13:00:00+05:00"},
        )


if __name__ == "__main__":
    unittest.main()
