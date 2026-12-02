"""Optional client-side encryption of bundles using age (https://age-encryption.org).

Bundles are encrypted locally before they reach boto3 and decrypted after they
are downloaded, so the storage provider never sees the plaintext or any key.

Configuration (environment variables):

``GIT_REMOTE_S3_AGE_RECIPIENTS``
    Enables encryption on push. Either a path to a file with one recipient per
    line (``age1...`` or ``ssh-ed25519 ...``/``ssh-rsa ...``; ``#`` comments
    allowed), or the recipients themselves separated by commas.
``GIT_REMOTE_S3_AGE_IDENTITY``
    Path to a file holding the private identities (``AGE-SECRET-KEY-...`` lines
    or an unencrypted OpenSSH private key) used to decrypt on fetch.

Fetch auto-detects age-encrypted bundles, so unencrypted remotes keep working.
Requires the optional ``pyrage`` dependency: ``pip install git-remote-s3[encryption]``.
"""

import os
from typing import Any, Optional

AGE_MAGIC = b"age-encryption.org/v1"
RECIPIENTS_ENV = "GIT_REMOTE_S3_AGE_RECIPIENTS"
IDENTITY_ENV = "GIT_REMOTE_S3_AGE_IDENTITY"


class EncryptionError(Exception):
    pass


def _pyrage() -> Any:
    try:
        import pyrage
        import pyrage.ssh
        import pyrage.x25519
    except ImportError as e:  # pragma: no cover
        raise EncryptionError(
            "client-side encryption needs pyrage: pip install 'git-remote-s3[encryption]'"
        ) from e
    return pyrage


def is_age_encrypted(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(AGE_MAGIC)) == AGE_MAGIC
    except FileNotFoundError:
        return False


def _parse_recipients(spec: str) -> list:
    pyrage = _pyrage()
    if os.path.isfile(spec):
        with open(spec) as f:
            lines = f.read().splitlines()
    else:
        lines = spec.split(",")
    recipients = []
    for line in (ln.strip() for ln in lines):
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("age1"):
                recipients.append(pyrage.x25519.Recipient.from_str(line))
            else:
                recipients.append(pyrage.ssh.Recipient.from_str(line))
        except pyrage.RecipientError as e:
            raise EncryptionError(f"invalid age recipient {line[:24]!r}: {e}") from e
    if not recipients:
        raise EncryptionError(f"{RECIPIENTS_ENV} contains no recipients")
    return recipients


def _load_identities(path: str) -> list:
    pyrage = _pyrage()
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise EncryptionError(f"cannot read {IDENTITY_ENV} {path}: {e}") from e
    identities = []
    if b"AGE-SECRET-KEY-" in data:
        for line in data.decode().splitlines():
            line = line.strip()
            if line.startswith("AGE-SECRET-KEY-"):
                identities.append(pyrage.x25519.Identity.from_str(line))
    else:
        try:
            identities.append(pyrage.ssh.Identity.from_buffer(data))
        except pyrage.IdentityError as e:
            raise EncryptionError(f"unusable identity in {path}: {e}") from e
    if not identities:
        raise EncryptionError(f"no identities found in {path}")
    return identities


def encryption_enabled() -> bool:
    return bool(os.environ.get(RECIPIENTS_ENV))


def encrypt_file(src: str, dst: str) -> None:
    """Encrypt ``src`` to ``dst`` for the configured recipients."""
    spec = os.environ.get(RECIPIENTS_ENV, "")
    recipients = _parse_recipients(spec)
    _pyrage().encrypt_file(src, dst, recipients)


def decrypt_file(src: str, dst: str) -> None:
    """Decrypt ``src`` to ``dst`` with the configured identity."""
    path: Optional[str] = os.environ.get(IDENTITY_ENV)
    if not path:
        raise EncryptionError(
            f"bundle is encrypted but {IDENTITY_ENV} is not set"
        )
    pyrage = _pyrage()
    try:
        pyrage.decrypt_file(src, dst, _load_identities(path))
    except pyrage.DecryptError as e:
        raise EncryptionError(f"cannot decrypt bundle with {path}: {e}") from e
