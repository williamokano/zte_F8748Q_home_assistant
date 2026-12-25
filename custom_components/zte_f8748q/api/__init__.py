"""Client for the web interface of the ZTE F8748Q router.

It must not import Home Assistant, so that it can become a package of its own.
"""

from .client import Client
from .models import (
    CannotConnect,
    Device,
    LoginRejected,
    Network,
    RouterError,
    RouterLocked,
    SessionLost,
    Snapshot,
)

__all__ = [
    "CannotConnect",
    "Client",
    "Device",
    "LoginRejected",
    "Network",
    "RouterError",
    "RouterLocked",
    "SessionLost",
    "Snapshot",
]
