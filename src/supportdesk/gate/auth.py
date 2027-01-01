"""Sign-in for the approver (P4.7, GAP-26).

One passcode, kept only as a hash in APPROVER_PASSCODE_HASH. Sessions are random tokens, stored
hashed. Five wrong tries from one address lock that address for 15 minutes. Make a hash with
`python -m supportdesk.gate.auth`; it asks for the passcode and prints only the hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from datetime import UTC, datetime, timedelta

from supportdesk.store.db import transaction

SESSION_HOURS = 12
MAX_TRIES = 5
LOCK_SECONDS = 15 * 60
_N, _R, _P = 2**14, 8, 1


def make_hash(passcode: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(passcode.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def matches(passcode: str, stored: str) -> bool:
    try:
        kind, salt, digest = stored.split("$")
    except ValueError:
        return False
    if kind != "scrypt":
        return False
    found = hashlib.scrypt(passcode.encode(), salt=bytes.fromhex(salt), n=_N, r=_R, p=_P)
    return hmac.compare_digest(found.hex(), digest)


class Lockout:
    """Wrong tries per address, in memory. A restart clears it, which only helps the owner."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self.tries: dict[str, tuple[int, float]] = {}

    def locked(self, address: str) -> bool:
        count, until = self.tries.get(address, (0, 0.0))
        return count >= MAX_TRIES and self.clock() < until

    def failed(self, address: str) -> None:
        count, until = self.tries.get(address, (0, 0.0))
        if count >= MAX_TRIES and self.clock() >= until:
            count = 0
        count += 1
        self.tries[address] = (count, self.clock() + LOCK_SECONDS if count >= MAX_TRIES else 0.0)

    def passed(self, address: str) -> None:
        self.tries.pop(address, None)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: sqlite3.Connection) -> str:
    token = secrets.token_urlsafe(32)
    start = datetime.now(UTC)
    with transaction(db):
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (start.isoformat(),))
        db.execute(
            "INSERT INTO sessions VALUES (?, ?, ?)",
            (
                _digest(token),
                start.isoformat(),
                (start + timedelta(hours=SESSION_HOURS)).isoformat(),
            ),
        )
    return token


def valid(db: sqlite3.Connection, token: str | None) -> bool:
    if not token:
        return False
    row = db.execute(
        "SELECT expires_at FROM sessions WHERE token_hash = ?", (_digest(token),)
    ).fetchone()
    return row is not None and row["expires_at"] > datetime.now(UTC).isoformat()


def end_session(db: sqlite3.Connection, token: str | None) -> None:
    if token:
        with transaction(db):
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))


if __name__ == "__main__":
    import getpass

    first = getpass.getpass("New passcode (at least 12 characters): ")
    if len(first) < 12 or first != getpass.getpass("Again: "):
        raise SystemExit("The passcodes differ or are too short. Nothing was made.")
    print(make_hash(first))
