"""Signing of writes."""

import base64
import hashlib
import re

from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from .models import RouterError

_PUBLIC_KEY = re.compile(r"-----BEGIN PUBLIC KEY-----.+?-----END PUBLIC KEY-----", re.DOTALL)


def find_public_key(page: str) -> rsa.RSAPublicKey:
    """Return the signing key in the login page. It differs per firmware."""
    match = _PUBLIC_KEY.search(page)
    if match is None:
        raise RouterError("no signing key in the router's login page")
    # Inside the page's script, line breaks are written as \n.
    try:
        key = load_pem_public_key(match[0].replace("\\n", "\n").encode())
    except ValueError as err:
        raise RouterError("the signing key in the router's login page is not valid") from err
    if not isinstance(key, rsa.RSAPublicKey):
        raise RouterError("the router's signing key is not RSA")
    return key


def sign(key: rsa.RSAPublicKey, body: str) -> str:
    """Return the Check header for a form."""
    digest = hashlib.sha256(body.encode()).hexdigest()
    # PKCS #1 v1.5 is what the router expects.
    return base64.b64encode(key.encrypt(digest.encode(), padding.PKCS1v15())).decode()
