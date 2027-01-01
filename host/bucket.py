"""Put files in the Cloudflare R2 bucket that holds the releases, and read them back. Runs on the computer, under
CPython, never on the Presto.

R2 speaks Amazon's S3 protocol, and a token that is limited to one bucket works through nothing else. Each request
carries a signature, AWS Signature Version 4, which a few lines of `hmac` make:
https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-header-based-auth.html
R2's region is always "auto": https://developers.cloudflare.com/r2/api/s3/api/
"""

import hashlib
import hmac
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

REGION = "auto"
SERVICE = "s3"
TIMEOUT_SECONDS = 60
# Cloudflare answers 403 to a client that calls itself Python's urllib, as urllib does unless it is told otherwise.
USER_AGENT = "Miasma-release"


class BucketError(Exception):
    """A request that the bucket refused or never got. The message never holds the credentials."""


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


def authorization(
    method: str, path: str, headers: "Mapping[str, str]", key_id: str, secret: str, region: str = REGION
) -> str:
    """Return the Authorization header for a request without a query string. It signs every header in `headers`, which
    must hold Host, x-amz-date and x-amz-content-sha256."""
    lowered = {name.lower(): value.strip() for name, value in headers.items()}
    names = sorted(lowered)
    signed_names = ";".join(names)
    moment = lowered["x-amz-date"]
    canonical_request = "\n".join(
        [
            method,
            path,
            "",
            *(f"{name}:{lowered[name]}" for name in names),
            "",
            signed_names,
            lowered["x-amz-content-sha256"],
        ]
    )
    scope = f"{moment[:8]}/{region}/{SERVICE}/aws4_request"
    text_to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", moment, scope, hashlib.sha256(canonical_request.encode()).hexdigest()]
    )
    key = f"AWS4{secret}".encode()
    for part in (moment[:8], region, SERVICE, "aws4_request"):
        key = _hmac(key, part)
    signature = _hmac(key, text_to_sign).hex()
    return f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={signed_names}, Signature={signature}"


class Bucket:
    """One bucket at `endpoint`, https://<account>.r2.cloudflarestorage.com. The address that Cloudflare's dashboard shows
    for a bucket ends with the bucket's name, and that works too."""

    def __init__(
        self,
        endpoint: str,
        name: str,
        key_id: str,
        secret: str,
        now: "Callable[[], datetime]" = lambda: datetime.now(timezone.utc),
    ):
        self._endpoint = endpoint.rstrip("/").removesuffix(f"/{name}")
        if urlsplit(self._endpoint).path:
            # The address holds the account's ID, so the message leaves it out.
            raise BucketError("the endpoint ends with something other than the bucket's name")
        self._name = name
        self._key_id = key_id
        self._secret = secret
        self._now = now

    def get(self, key: str) -> "bytes | None":
        """Return the file `key`, or None if the bucket has none."""
        return self._request("GET", key, b"", {})

    def put(self, key: str, content: bytes, content_type: str, cache_control: str) -> None:
        """Put `content` in the bucket as `key`, in place of any file already there."""
        self._request("PUT", key, content, {"Content-Type": content_type, "Cache-Control": cache_control})

    def _request(self, method: str, key: str, content: bytes, headers: "dict[str, str]") -> "bytes | None":
        path = quote(f"/{self._name}/{key}")
        headers = {
            **headers,
            "Host": urlsplit(self._endpoint).netloc,
            "x-amz-content-sha256": hashlib.sha256(content).hexdigest(),
            "x-amz-date": self._now().strftime("%Y%m%dT%H%M%SZ"),
        }
        headers["Authorization"] = authorization(method, path, headers, self._key_id, self._secret)
        headers["User-Agent"] = USER_AGENT
        request = urllib.request.Request(
            self._endpoint + path, data=content if method == "PUT" else None, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            with error:
                detail = error.read(500).decode(errors="replace")
            # A bucket that does not exist is a 404 too, and must not pass for one that holds no release yet.
            if method == "GET" and error.code == 404 and "<Code>NoSuchKey</Code>" in detail:
                return None
            raise BucketError(f"{method} {key}: HTTP {error.code}: {detail}") from None
        except OSError as error:
            raise BucketError(f"{method} {key}: could not reach the bucket: {error}") from None
