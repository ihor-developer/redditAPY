import base64
import random
import string
import threading
import time
from typing import Optional

from curl_cffi.requests import Session
from curl_cffi.requests.exceptions import RequestException

from .exceptions import TokenError

_WEB_CLIENT_CREDENTIALS = "M1hmQkpXbGlIdnFBQ25YcmZJWWxMdzo="
_ANDROID_CLIENT_ID = "ohXpoqrZYub1kg"
_TOKEN_URL_WEB = "https://www.reddit.com/api/v1/access_token"
_TOKEN_URL_ANDROID = "https://www.reddit.com/auth/v2/oauth/access-token/loid"
_WEB_IMPERSONATE = "chrome124"
_ANDROID_IMPERSONATIONS = ("chrome_android", "chrome124")

_BROWSER_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 OPR/110.0.0.0",
]

_ANDROID_VERSIONS = [
    "2024.17.0", "2024.16.0", "2024.15.0", "2024.14.1", "2024.14.0",
    "2024.13.0", "2024.12.0", "2024.11.0", "2024.10.0", "2024.9.0",
    "2024.8.0", "2024.7.0", "2024.6.1", "2024.6.0", "2024.5.0",
    "2024.4.0", "2024.3.0", "2024.2.0", "2024.1.0", "2023.44.0",
    "2023.43.0", "2023.42.0", "2023.41.0", "2023.40.0", "2023.39.0",
]


class OAuthToken:
    __slots__ = ("access_token", "expires_at", "scope", "device_id", "request_headers", "impersonate")

    def __init__(
        self,
        access_token: str,
        expires_in: int,
        scope: str,
        device_id: str,
        request_headers: dict[str, str],
        impersonate: str,
    ):
        self.access_token = access_token
        self.expires_at = time.time() + expires_in
        self.scope = scope
        self.device_id = device_id
        self.request_headers = request_headers
        self.impersonate = impersonate

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.expires_at - 120


class Authenticator:
    def __init__(self, session: Session):
        self._session = session
        self._token: Optional[OAuthToken] = None
        self._lock = threading.Lock()
        self._web_device_id = self._generate_device_id()
        self._android_device_id = self._generate_device_id()
        self._use_android = True

    @staticmethod
    def _generate_device_id() -> str:
        return "".join(random.choices(string.ascii_letters + string.digits, k=20))

    def _get_web_token(self) -> OAuthToken:
        ua = random.choice(_BROWSER_USER_AGENTS)
        headers = {
            "Host": "www.reddit.com",
            "User-Agent": ua,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.5",
            "Authorization": f"Basic {_WEB_CLIENT_CREDENTIALS}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Sec-GPC": "1",
            "Connection": "keep-alive",
        }
        data = {
            "grant_type": "installed_client",
            "device_id": self._web_device_id,
        }
        try:
            resp = self._session.post(
                _TOKEN_URL_WEB,
                headers=headers,
                data=data,
                timeout=10,
                impersonate=_WEB_IMPERSONATE,
            )
        except RequestException as exc:
            raise TokenError(f"Web auth transport error: {exc}") from exc
        if resp.status_code != 200:
            raise TokenError(f"Web auth failed ({resp.status_code}): {resp.text[:300]}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise TokenError("Web auth returned invalid JSON") from exc
        if "error" in body:
            raise TokenError(f"Web auth error: {body['error']}")
        return OAuthToken(
            access_token=body["access_token"],
            expires_in=body.get("expires_in", 3600),
            scope=body.get("scope", "*"),
            device_id=self._web_device_id,
            request_headers={
                "User-Agent": ua,
                "Origin": "https://www.reddit.com",
            },
            impersonate=_WEB_IMPERSONATE,
        )

    def _get_android_token(self) -> OAuthToken:
        version = random.choice(_ANDROID_VERSIONS)
        os_version = random.randint(9, 14)
        ua = f"Reddit/{version}/Android {os_version}"

        b64_creds = base64.b64encode(f"{_ANDROID_CLIENT_ID}:".encode()).decode()

        headers = {
            "User-Agent": ua,
            "client-vendor-id": self._android_device_id,
            "X-Reddit-Device-Id": self._android_device_id,
            "x-reddit-retry": "algo=no-retries",
            "x-reddit-compression": "1",
            "x-reddit-qos": str(round(random.uniform(1.0, 100.0), 2)),
            "Content-Type": "application/json; charset=UTF-8",
            "Accept": "*/*",
            "Connection": "keep-alive",
            "Authorization": f"Basic {b64_creds}",
        }
        payload = {"scopes": ["*", "email", "pii"]}
        errors: list[str] = []
        for impersonate in _ANDROID_IMPERSONATIONS:
            try:
                resp = self._session.post(
                    _TOKEN_URL_ANDROID,
                    headers=headers,
                    json=payload,
                    timeout=10,
                    impersonate=impersonate,
                )
            except RequestException as exc:
                errors.append(f"{impersonate}: transport error: {exc}")
                continue
            if resp.status_code != 200:
                errors.append(f"{impersonate}: HTTP {resp.status_code}: {resp.text[:300]}")
                continue
            try:
                body = resp.json()
            except ValueError:
                errors.append(f"{impersonate}: invalid JSON")
                continue
            if "error" in body:
                errors.append(f"{impersonate}: auth error: {body['error']}")
                continue
            return OAuthToken(
                access_token=body["access_token"],
                expires_in=body.get("expires_in", 3600),
                scope=body.get("scope", "*"),
                device_id=self._android_device_id,
                request_headers={
                    "User-Agent": ua,
                    "client-vendor-id": self._android_device_id,
                    "X-Reddit-Device-Id": self._android_device_id,
                    "x-reddit-retry": "algo=no-retries",
                    "x-reddit-compression": "1",
                    "x-reddit-qos": str(round(random.uniform(1.0, 100.0), 2)),
                },
                impersonate=impersonate,
            )
        raise TokenError(f"Android auth failed: {'; '.join(errors)}")

    def get_token(self) -> OAuthToken:
        with self._lock:
            if self._token and not self._token.is_expired:
                return self._token
            return self._refresh_token()

    def _refresh_token(self) -> OAuthToken:
        errors: list[str] = []
        android_failed = False
        if self._use_android:
            try:
                self._token = self._get_android_token()
                return self._token
            except TokenError as exc:
                errors.append(f"android: {exc}")
                android_failed = True
        try:
            self._token = self._get_web_token()
            if android_failed:
                self._use_android = False
            return self._token
        except TokenError as exc:
            errors.append(f"web: {exc}")
            raise TokenError("; ".join(errors)) from exc

    def force_refresh(self) -> OAuthToken:
        with self._lock:
            return self._refresh_token()
