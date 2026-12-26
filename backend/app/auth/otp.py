"""One-time codes: generation and hashing. Storage lives with each flow (sign-up uses
public.signup_verifications; company logins get their own table in step 5).

Codes are 6 digits, so they're guessable by brute force unless attempts are limited.
Callers must enforce: expiry, single use, max attempts per code, and send rate limits.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from app.core.config import get_settings

CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS_PER_CODE = 5
MAX_CODES_PER_EMAIL_PER_HOUR = 5
MAX_CODES_PER_IP_PER_HOUR = 20


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(purpose: str, email: str, code: str) -> str:
    """HMAC with the server secret, bound to purpose and email, so a leaked table can't be
    reversed with a 1,000,000-entry lookup table and a code can't be reused elsewhere."""
    message = f"{purpose}:{email.lower()}:{code}".encode()
    return hmac.new(get_settings().secret_key.encode(), message, hashlib.sha256).hexdigest()


def code_matches(purpose: str, email: str, code: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_code(purpose, email, code), stored_hash)
