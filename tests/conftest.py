"""Fixtures. Tests can only connect to this computer, so never to a real router."""

import datetime
import ssl
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zte_f8748q.api import Client
from custom_components.zte_f8748q.const import DOMAIN

from .fake_router import PASSWORD, USERNAME, FakeRouter


@pytest.fixture(autouse=True)
def _integration(enable_custom_integrations: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Client, "confirm_interval", 0)
    monkeypatch.setattr(Client, "session_interval", 0)


@pytest.fixture(scope="session")
def tls(tmp_path_factory: pytest.TempPathFactory) -> ssl.SSLContext:
    """A self-signed certificate, like the router's."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "fake router")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    path: Path = tmp_path_factory.mktemp("tls") / "router.pem"
    path.write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) + cert.public_bytes(Encoding.PEM)
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(path)
    return context


@pytest.fixture
async def router(socket_enabled: None, tls: ssl.SSLContext) -> AsyncIterator[FakeRouter]:
    fake = FakeRouter()
    app = web.Application()
    app.router.add_route("*", "/", fake.handle)
    server = TestServer(app, host="127.0.0.1", scheme="https")
    await server.start_server(ssl=tls)
    fake.host = f"127.0.0.1:{server.port}"
    yield fake
    await server.close()
    assert fake.problems == []
    assert not fake.logged_in, "a session was left open"


@pytest.fixture
def entry(router: FakeRouter) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={"host": router.host, "username": USERNAME, "password": PASSWORD},
        options={"networks": ["AP3"]},
    )
