"""Tests for host/bucket.py. Run on the computer with `just test-host`, never on the Presto.

The signature is checked against the worked example in Amazon's documentation, "Signature Calculations for the
Authorization Header". A real HTTP server on this computer stands in for R2, and keeps what it is sent.
"""

import hashlib
import unittest
from datetime import datetime, timezone

from bucket import Bucket, BucketError, authorization
from fake_web_server import FakeWebServer

# Amazon's own example credentials, which open nothing.
EXAMPLE_KEY_ID = "AKIAIOSFODNN7EXAMPLE"
EXAMPLE_SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"


class Authorization(unittest.TestCase):
    def test_it_signs_amazons_example_as_amazon_does(self):
        empty_hash = hashlib.sha256(b"").hexdigest()
        header = authorization(
            "GET",
            "/test.txt",
            {
                "Host": "examplebucket.s3.amazonaws.com",
                "Range": "bytes=0-9",
                "x-amz-content-sha256": empty_hash,
                "x-amz-date": "20130524T000000Z",
            },
            EXAMPLE_KEY_ID,
            EXAMPLE_SECRET,
            region="us-east-1",
        )
        self.assertEqual(
            header,
            "AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request, "
            "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, "
            "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41",
        )


class Requests(unittest.TestCase):
    def setUp(self):
        self.server = FakeWebServer()
        self.addCleanup(self.server.close)
        moment = datetime(2027, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.bucket = Bucket(self.server.url, "miasma", EXAMPLE_KEY_ID, EXAMPLE_SECRET, now=lambda: moment)

    def test_a_file_goes_up_with_its_type_and_cache_rule_and_comes_back(self):
        self.bucket.put("bench/manifest.json", b"signed", "text/plain", "no-cache")
        self.assertEqual(self.server.files["/miasma/bench/manifest.json"], b"signed")
        headers = self.server.requests[0].headers
        self.assertEqual(headers["Cache-Control"], "no-cache")
        self.assertEqual(headers["Content-Type"], "text/plain")
        self.assertEqual(headers["x-amz-date"], "20270101T120000Z")
        self.assertEqual(headers["x-amz-content-sha256"], hashlib.sha256(b"signed").hexdigest())
        self.assertIn("/20270101/auto/s3/aws4_request", headers["Authorization"])
        self.assertIn("SignedHeaders=cache-control;content-type;host;", headers["Authorization"])
        self.assertEqual(self.bucket.get("bench/manifest.json"), b"signed")

    def test_an_endpoint_that_ends_with_the_buckets_name_works_as_cloudflares_dashboard_gives_it(self):
        for ending in ("/miasma", "/miasma/", "/"):
            with self.subTest(ending):
                self.server.files.clear()
                Bucket(self.server.url + ending, "miasma", EXAMPLE_KEY_ID, EXAMPLE_SECRET).put("a", b"a", "b", "c")
                self.assertEqual(list(self.server.files), ["/miasma/a"])

    def test_an_endpoint_with_another_path_is_refused_without_repeating_it(self):
        with self.assertRaisesRegex(BucketError, "the endpoint ends with something other") as caught:
            Bucket(self.server.url + "/other", "miasma", EXAMPLE_KEY_ID, EXAMPLE_SECRET)
        self.assertNotIn(self.server.url, str(caught.exception))

    def test_a_file_that_is_not_there_is_none(self):
        self.assertIsNone(self.bucket.get("mog/manifest.json"))

    def test_a_bucket_that_is_not_there_is_no_missing_file(self):
        self.server.refuse_with = (404, b"<Code>NoSuchBucket</Code>")
        with self.assertRaisesRegex(BucketError, "NoSuchBucket"):
            self.bucket.get("mog/manifest.json")

    def test_a_refusal_raises_with_what_the_server_says_and_without_the_secret(self):
        self.server.refuse_with = (403, b"<Code>SignatureDoesNotMatch</Code>")
        with self.assertRaisesRegex(BucketError, "HTTP 403.*SignatureDoesNotMatch") as caught:
            self.bucket.put("packs/1.gz", b"pack", "application/gzip", "no-cache")
        self.assertNotIn(EXAMPLE_SECRET, str(caught.exception))
        with self.assertRaisesRegex(BucketError, "HTTP 403"):
            self.bucket.get("packs/1.gz")

    def test_a_server_that_is_not_there_raises(self):
        self.server.close()
        with self.assertRaisesRegex(BucketError, "could not reach"):
            self.bucket.get("packs/1.gz")


if __name__ == "__main__":
    unittest.main()
