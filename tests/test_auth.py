import unittest

from curl_cffi.requests.exceptions import RequestException

from redditAPY.auth import Authenticator


class FakeResponse:
    def __init__(self, status_code, payload, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self):
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if "oauth/access-token/loid" in url:
            raise RequestException("android transport failed")
        return FakeResponse(200, {"access_token": "web-token", "expires_in": 3600})


class AuthenticatorTests(unittest.TestCase):
    def test_android_transport_failure_falls_back_to_web(self):
        auth = Authenticator(FakeSession())

        token = auth.get_token()

        self.assertEqual(token.access_token, "web-token")
        self.assertFalse(auth._use_android)


if __name__ == "__main__":
    unittest.main()
