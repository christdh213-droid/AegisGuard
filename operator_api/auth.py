"""Human-only sessions and password verification for the local operator service."""
import hashlib
import hmac
import secrets
import time

HUMANS = {"operator_alice", "operator_bob"}


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 210000).hex()
    return f"{salt}${digest}"


def password_matches(password, stored):
    try:
        salt, _ = stored.split("$")
        return hmac.compare_digest(password_hash(password, salt), stored)
    except (ValueError, TypeError):
        return False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Sessions:
    def __init__(self, ttl=3600, clock=time.time):
        self.records = {}
        self.ttl, self.clock = ttl, clock

    def create(self, operator, display_name=None):
        self.records = {key: record for key, record in self.records.items() if record["expires_at"] > self.clock()}
        while len(self.records) >= 1024:
            self.records.pop(next(iter(self.records)))
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        record = {"operator": operator, "display_name": display_name, "csrf_digest": digest(csrf), "expires_at": self.clock() + self.ttl}
        self.records[digest(raw)] = record
        return raw, csrf, record

    def get(self, raw):
        record = self.records.get(digest(raw or ""))
        if record and record["expires_at"] > self.clock():
            return record
        self.records.pop(digest(raw or ""), None)
        return None

    def remove(self, raw):
        self.records.pop(digest(raw or ""), None)
