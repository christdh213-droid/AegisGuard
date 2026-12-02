import concurrent.futures
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from hypothesis import given, settings, strategies as st

from aegisgate.envelope import EnvelopeVerifier, sign_request


def test_valid_envelope_and_nonce_replay():
    key = Ed25519PrivateKey.generate()
    verifier = EnvelopeVerifier(key.public_key())
    headers = sign_request(key, "POST", "/test", b"{}")
    verifier.verify("POST", "/test", b"{}", headers)
    with pytest.raises(ValueError):
        verifier.verify("POST", "/test", b"{}", headers)


@pytest.mark.parametrize("method,path,body", [("GET", "/test", b"{}"), ("POST", "/other", b"{}"),
                                               ("POST", "/test?x=1", b"{}"), ("POST", "/test", b'{"a":1}')])
def test_every_signed_component_is_bound(method, path, body):
    key = Ed25519PrivateKey.generate()
    headers = sign_request(key, "POST", "/test", b"{}")
    with pytest.raises(ValueError):
        EnvelopeVerifier(key.public_key()).verify(method, path, body, headers)


@pytest.mark.parametrize("delta", [-31, 31])
def test_stale_and_future_requests_fail(delta):
    key = Ed25519PrivateKey.generate()
    now = time.time()
    headers = sign_request(key, "GET", "/test", b"", timestamp=str(int((now + delta) * 1000)))
    with pytest.raises(ValueError):
        EnvelopeVerifier(key.public_key()).verify("GET", "/test", b"", headers, now=now)


@pytest.mark.parametrize("signature", ["!", "", "AA==", "x" * 100])
def test_malformed_signature_fails(signature):
    key = Ed25519PrivateKey.generate()
    headers = sign_request(key, "GET", "/test", b"")
    headers["x-aegis-signature"] = signature
    with pytest.raises(ValueError):
        EnvelopeVerifier(key.public_key()).verify("GET", "/test", b"", headers)


def test_atomic_concurrent_nonce_and_restart(tmp_path):
    key = Ed25519PrivateKey.generate()
    database = str(tmp_path / "nonces.sqlite3")
    verifiers = [EnvelopeVerifier(key.public_key(), nonce_database=database) for _ in range(2)]
    headers = sign_request(key, "POST", "/test", b"{}")
    def attempt(index):
        try:
            verifiers[index % 2].verify("POST", "/test", b"{}", headers)
            return True
        except ValueError:
            return False
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(16))) == 1
    restarted = EnvelopeVerifier(key.public_key(), nonce_database=database)
    with pytest.raises(ValueError):
        restarted.verify("POST", "/test", b"{}", headers)


def test_future_nonce_not_pruned_before_its_window_closes():
    key = Ed25519PrivateKey.generate()
    verifier = EnvelopeVerifier(key.public_key())
    now = time.time()
    headers = sign_request(key, "GET", "/test", b"", timestamp=str(int((now + 20) * 1000)))
    verifier.verify("GET", "/test", b"", headers, now=now)
    with pytest.raises(ValueError):
        verifier.verify("GET", "/test", b"", headers, now=now + 40)


@settings(max_examples=40, deadline=None)
@given(body=st.binary(max_size=1024))
def test_signature_binds_arbitrary_exact_body_bytes(body):
    key = Ed25519PrivateKey.generate()
    headers = sign_request(key, "POST", "/test", body)
    verifier = EnvelopeVerifier(key.public_key())
    with pytest.raises(ValueError):
        verifier.verify("POST", "/test", body + b"\x00", headers)
    verifier.verify("POST", "/test", body, headers)
