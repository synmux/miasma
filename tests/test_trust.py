"""Tests for miasma.trust: the certificates that Miasma trusts for HTTPS, and the TLS contexts built from them.

The Unix port's `tls` module is the Presto's, Mbed TLS 3.6.6, so a context that builds here parses on the device too.
"""

import binascii
import hashlib

from assertions import expect_error

from miasma.trust import (
    TRUST_ANCHOR_FINGERPRINTS,
    WEB_TRUST_ANCHORS_PEM,
    built_in_tls_context,
    tls_context,
    web_tls_context,
)

BEGIN_LINE = "-----BEGIN CERTIFICATE-----"
END_LINE = "-----END CERTIFICATE-----"


def pem_blocks(pem: str) -> "list[str]":
    """The base64 body of each certificate in `pem`, in order."""
    blocks = []
    for chunk in pem.split(BEGIN_LINE)[1:]:
        body, separator, _ = chunk.partition(END_LINE)
        assert separator, "a certificate has no END line"
        blocks.append("".join(body.split()))
    return blocks


def test_every_certificate_matches_its_recorded_fingerprint_in_order():
    blocks = pem_blocks(WEB_TRUST_ANCHORS_PEM)
    assert len(blocks) == len(TRUST_ANCHOR_FINGERPRINTS), (len(blocks), len(TRUST_ANCHOR_FINGERPRINTS))
    for body, (name, expected_fingerprint) in zip(blocks, TRUST_ANCHOR_FINGERPRINTS):
        der = binascii.a2b_base64(body)
        fingerprint = binascii.hexlify(hashlib.sha256(der).digest()).decode()
        assert fingerprint == expected_fingerprint, name


def test_the_four_certificate_authorities_that_cloudflare_uses_are_all_trusted():
    names = [name for name, _ in TRUST_ANCHOR_FINGERPRINTS]
    for root_name in ("ISRG Root X1", "ISRG Root X2", "GTS Root R4", "SSL.com TLS ECC Root CA 2022"):
        assert root_name in names, root_name
    assert any(name.startswith("USERTrust") for name in names), "Sectigo issues Cloudflare's backup certificates"


def test_the_buckets_own_issuer_comes_first_to_spare_a_slow_step():
    # miasma.syn.horse serves the config file and the releases, and its certificate comes from WE6, which expires on
    # 2029-10-24. With WE6 trusted, mbedtls never checks WE6's own P-384 signature.
    assert TRUST_ANCHOR_FINGERPRINTS[0][0] == "WE6", TRUST_ANCHOR_FINGERPRINTS[0]


def test_the_root_that_the_mqtt_brokers_ca_file_is_served_under_is_trusted():
    # assets.emqx.com, which serves the CA file that the config file names, chains to DigiCert Global Root G2.
    names = [name for name, _ in TRUST_ANCHOR_FINGERPRINTS]
    assert "DigiCert Global Root G2" in names, names


def test_the_web_trust_anchors_parse_into_a_context():
    context = tls_context(WEB_TRUST_ANCHORS_PEM)
    assert context is not None


def test_both_contexts_are_built_once_and_kept():
    assert web_tls_context() is web_tls_context()
    assert built_in_tls_context() is built_in_tls_context()


def test_certificates_that_do_not_parse_raise():
    broken = BEGIN_LINE + "\nbm90IGEgY2VydGlmaWNhdGU=\n" + END_LINE + "\n"
    error = None
    try:
        tls_context(broken)
    except (OSError, ValueError) as raised:
        error = raised
    assert error is not None, "a broken certificate built a context"
    expect_error(TypeError, lambda: tls_context(None))  # pyright: ignore[reportArgumentType] - the test passes a wrong type on purpose
