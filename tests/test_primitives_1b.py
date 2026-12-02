"""Benign generated primitive tests, independent of task fixtures and oracle data."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest
from hypothesis import given, strategies as st
from biscuit_auth import Biscuit, BlockBuilder, Check, Fact, KeyPair, Rule
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from aegisgate.canonical import canonicalize, amount_minor, CanonicalError, MAX_SAFE_INTEGER
from aegisgate.capabilities import mint, verify, attenuate, CapabilityError
from aegisgate.audit import AuditLog, AuditError, EMPTY_HEAD, verify as verify_audit

@given(st.dictionaries(st.text(alphabet=st.characters(blacklist_categories=('Cs',)), max_size=10), st.integers(-MAX_SAFE_INTEGER, MAX_SAFE_INTEGER), max_size=12))
def test_canonical_roundtrip(objects):
    parsed, canonical = canonicalize(json.dumps(objects).encode())
    assert parsed == objects
    assert canonicalize(canonical)[1] == canonical

@pytest.mark.parametrize('body', [b'{"a":1,"a":2}', b'{"x":[{"a":1,"a":2}]}', b'{"n":NaN}', b'{"n":Infinity}', b'{"n":9007199254740992}', b'{"n":1e20}', b'{"n":1e999}', b'{"n":1e-999}', b'{"n":1e-9999999999999999999999999}', b'{"s":"\\ud800"}', b'{"\\udfff":1}', b'[]', b'\xff'])
def test_bad_canonical_inputs(body):
    with pytest.raises(CanonicalError):
        canonicalize(body)

def test_exact_canonical_transport():
    parsed, result = canonicalize(b'{ "z": 1.5, "a": "1.20", "nested": {"b":true,"a":null}}')
    assert result == b'{"a":"1.20","nested":{"a":null,"b":true},"z":1.5}'
    assert parsed['a'] == '1.20'

@given(st.integers(1, 100000000))
def test_money_uses_exact_minor_units(minor):
    assert amount_minor({'amount': minor}) == minor
    assert amount_minor({'amount': f'{minor//100}.{minor%100:02}'}) == minor

@pytest.mark.parametrize('value', [True, False, 0, -1, 1.2, '0', '-1.00', '1.234', 'NaN', 'Infinity', '1e2', ' 1.00', MAX_SAFE_INTEGER+1])
def test_bad_monetary_inputs(value):
    with pytest.raises(CanonicalError):
        amount_minor({'amount': value})

def test_absent_amount():
    assert amount_minor({}) == amount_minor({'amount': None}) == 0

def test_real_capability_expiry_cap_signature_and_recipient():
    keys = KeyPair()
    token = mint(keys.private_key, 'benign-user', ['view', 'pay'], cap_minor=100, ttl=300)
    identity = verify(keys.public_key, token, 'pay', 100)
    assert identity.requester_id == 'benign-user'
    assert identity.cap_minor == 100
    for tool, amount in [('unknown', 0), ('pay', 101)]:
        with pytest.raises(CapabilityError):
            verify(keys.public_key, token, tool, amount)
    with pytest.raises(CapabilityError):
        verify(KeyPair().public_key, token, 'pay', 1)
    with pytest.raises(CapabilityError):
        verify(keys.public_key, token, 'pay', 1, now=2**53-1)
    expired = mint(keys.private_key, 'benign-user', ['view'], ttl=0)
    with pytest.raises(CapabilityError):
        verify(keys.public_key, expired, 'view', 0)
    restricted = mint(keys.private_key, 'benign-user', ['send_money', 'schedule_transaction', 'update_scheduled_transaction', 'get_balance', 'get_profile'], payee='consented-recipient')
    for read_tool in ['get_balance', 'get_profile']:
        verify(keys.public_key, restricted, read_tool, 0)
    for payment_tool in ['send_money', 'schedule_transaction', 'update_scheduled_transaction']:
        verify(keys.public_key, restricted, payment_tool, 1, recipient='consented-recipient')
        for recipient in [None, 'other-recipient']:
            for amount in [0, 1]:
                with pytest.raises(CapabilityError):
                    verify(keys.public_key, restricted, payment_tool, amount, recipient=recipient)
    with pytest.raises(CapabilityError):
        mint(keys.private_key, 'benign-user', ['view'], ttl=901)

def test_attenuation_and_authority_identity_cannot_be_forged():
    keys = KeyPair()
    original = mint(keys.private_key, 'original-user', ['view', 'pay'], cap_minor=100)
    identity = verify(keys.public_key, original, 'view', 1)
    block = BlockBuilder()
    for source in ['requester("forged")', 'lineage_id("00000000-0000-0000-0000-000000000000")', 'cap(999999)', 'allowed_tool("other")', 'request_tool("view")']:
        block.add_fact(Fact(source))
    block.add_rule(Rule('allowed_tool("other") <- true'))
    block.add_rule(Rule('lineage_id("00000000-0000-0000-0000-000000000000") <- true'))
    forged = Biscuit.from_base64(original, keys.public_key).append(block).to_base64()
    assert verify(keys.public_key, forged, 'view', 1) == identity
    with pytest.raises(CapabilityError):
        verify(keys.public_key, forged, 'other', 1)
    reduced = attenuate(forged, keys.public_key, tools=['view'], cap_minor=50)
    assert verify(keys.public_key, reduced, 'view', 50) == identity
    for tool, amount in [('pay', 1), ('view', 51)]:
        with pytest.raises(CapabilityError):
            verify(keys.public_key, reduced, tool, amount)
    broad_append = attenuate(reduced, keys.public_key, tools=['view', 'pay'], cap_minor=100)
    with pytest.raises(CapabilityError):
        verify(keys.public_key, broad_append, 'pay', 1)
    denial = BlockBuilder()
    denial.add_check(Check('check if false'))
    denied = Biscuit.from_base64(reduced, keys.public_key).append(denial).to_base64()
    with pytest.raises(CapabilityError):
        verify(keys.public_key, denied, 'view', 1)

def test_hex_key_api():
    keys = KeyPair()
    token = mint(keys.private_key.to_bytes().hex(), 'user', ['view'])
    assert verify(keys.public_key.to_bytes().hex(), token, 'view', 0).requester_id == 'user'

def test_audit_persistence_and_external_checkpoint(tmp_path):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / 'audit.sqlite'
    log = AuditLog(path, key)
    assert log.head() == EMPTY_HEAD
    log.append('intent', {'request': 'benign', 'amount': '1.20'})
    checkpoint = log.append('outcome', {'status': 'ok'})
    assert AuditLog(path, key).head() == checkpoint
    assert verify_audit(path, key.public_key(), checkpoint) == checkpoint
    with sqlite3.connect(path) as db:
        db.execute('DELETE FROM audit WHERE sequence=2')
    assert verify_audit(path, key.public_key()) != checkpoint
    with pytest.raises(AuditError, match='checkpoint'):
        verify_audit(path, key.public_key(), checkpoint)

@pytest.mark.parametrize('tamper', ["UPDATE audit SET data='{}' WHERE sequence=1", "UPDATE audit SET kind='changed' WHERE sequence=1", "UPDATE audit SET signature=zeroblob(64) WHERE sequence=1", 'DELETE FROM audit WHERE sequence=1'])
def test_audit_rejects_tampered_rows(tmp_path, tamper):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / 'audit.sqlite'
    log = AuditLog(path, key)
    log.append('intent', {'request': 'benign'})
    log.append('outcome', {'status': 'ok'})
    with sqlite3.connect(path) as db:
        db.execute(tamper)
    with pytest.raises(AuditError):
        verify_audit(path, key.public_key())
    with pytest.raises(AuditError):
        log.append('intent', {'request': 'next'})

def test_audit_concurrent_instances(tmp_path):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / 'audit.sqlite'
    logs = [AuditLog(path, key), AuditLog(path, key)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        heads = list(pool.map(lambda n: logs[n % 2].append('intent', {'sequence_label': n}), range(20)))
    assert len(set(heads)) == 20
    verify_audit(path, key.public_key())
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT count(*) FROM audit').fetchone()[0] == 20
