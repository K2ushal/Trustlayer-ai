import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass

from trustlayer.store import ROLES

DEMO_TOKENS = {
    "analyst": "demo-analyst-local",
    "reviewer": "demo-reviewer-local",
    "admin": "demo-admin-local",
}


@dataclass(frozen=True)
class Identity:
    name: str
    role: str


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def configured_identities(demo):
    if demo:
        return {digest(token): Identity(role, role) for role, token in DEMO_TOKENS.items()}
    configured = json.loads(os.getenv("TRUSTLAYER_IDENTITIES") or "{}")
    identities = {}
    names = set()
    for fingerprint, entry in configured.items():
        identity = Identity(**entry)
        if (not re.fullmatch(r"[a-f0-9]{64}", fingerprint) or identity.role not in ROLES or
                not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", identity.name) or identity.name in names):
            raise ValueError("Invalid credential fingerprint, identity, or role.")
        identities[fingerprint] = identity
        names.add(identity.name)
    return identities


def authenticate(identities, token):
    if not token or len(token) > 512:
        return None
    fingerprint = digest(token)
    return next((identity for key, identity in identities.items()
                 if hmac.compare_digest(key, fingerprint)), None)
