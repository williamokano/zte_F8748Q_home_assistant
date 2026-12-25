"""What the client returns and raises."""

from dataclasses import dataclass


class RouterError(Exception):
    """Something went wrong while talking to the router."""


class CannotConnect(RouterError):
    """The router can't be reached."""


class SessionLost(RouterError):
    """The router serves no pages to this session, because of another login.

    A login from the same address ends the older session. While another address is
    logged in, the router accepts the login, but only serves that other session,
    until the new one takes over. A session that was refused stays refused.
    """


class LoginRejected(RouterError):
    """The router refused the user name or password."""


class RouterLocked(RouterError):
    """The router refuses all logins for a while, after too many failed ones."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"the router refuses logins for {seconds} seconds")
        self.seconds = seconds


@dataclass(frozen=True, slots=True)
class Device:
    """The router's model and versions."""

    model: str
    hardware: str
    firmware: str

    @property
    def tested(self) -> bool:
        """Whether this client was tried on exactly this device."""
        return self in TESTED


# Only add a device after its owner tried it on the real router.
TESTED = (Device("F8748Q", "V2.0", "V2.0.10P1N6B"),)


@dataclass(frozen=True, slots=True)
class Network:
    """One of the router's WiFi slots."""

    slot: str  # AP1, AP2, ...: stays the same when the network is renamed
    ssid: str
    band: str
    enabled: bool
    hidden: bool
    security: str
    radio_on: bool  # whether the band is on: without it, the network is off too
    locked_by: str | None  # the feature that controls the network, if any

    @property
    def has_password(self) -> bool:
        """Whether joining needs a password."""
        return self.security not in ("", "None") and not self.security.startswith("OWE")


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything that one session reads."""

    device: Device
    networks: dict[str, Network]  # by slot, in the router's order
