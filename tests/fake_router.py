"""A simulated F8748Q. It only repeats what was seen on a real one.

Ported from internal/fakerouter of williamokano/zte_F8748Q_cli. Passing tests
don't prove that a real router agrees.
"""

import base64
import hashlib
from html import escape
from urllib.parse import parse_qs, parse_qsl

from aiohttp import web
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

USERNAME = "admin"
PASSWORD = "secret"
TOKEN = "FakeTokenForTestsOnly123"
CHALLENGE = "81726354"
OTHER_SESSION = "0123456789abcdef" * 4


def _ap(n: int, radio: str, ssid: str, enable: str, security: str) -> dict[str, str]:
    return {
        "_InstID": f"DEV.WIFI.AP{n}",
        "WLANViewName": f"DEV.WIFI.{radio}",
        "ESSID": ssid,
        "Enable": enable,
        "WebSecType": security,
        "ESSIDHideEnable": "0",
    }


class FakeRouter:
    """Mimics the router, including its cookie and signature checks."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.aps = [
            _ap(1, "RD1", "Home", "1", "WPA2_PSK_AES"),
            _ap(3, "RD1", "Guest & co", "0", "WPA2_PSK_AES"),
            _ap(5, "RD2", "Home", "1", "WPA2_PSK_AES"),
            _ap(6, "RD2", "Cafe", "0", "None"),
        ]
        self.radios = [
            {"_InstID": "DEV.WIFI.RD1", "Band": "2.4GHz", "RadioStatus": "1"},
            {"_InstID": "DEV.WIFI.RD2", "Band": "5GHz", "RadioStatus": "0"},
        ]
        self.firmware = "V2.0.10P1N6B"
        self.password = PASSWORD
        self.band_steering = True
        self.mlo_ssid = ""
        self.locked = 0
        self.ignore_writes = False
        self.fail_reads_after_write = False
        self.in_use = False  # by another device: login works, but pages are refused
        self.refuse_takeover = False
        self.takeovers = 0
        self.down = False
        self.lose_session_at: list[int] = []  # numbers of page requests at which another login happens
        self.pages = 0
        self.logged_in = False
        self.logins = 0  # attempts
        self.writes: list[dict[str, str]] = []
        self.problems: list[str] = []  # checked after every test
        self.host = ""

    def ap(self, slot: str) -> dict[str, str]:
        return next(ap for ap in self.aps if ap["_InstID"] == f"DEV.WIFI.{slot}")

    async def handle(self, request: web.Request) -> web.Response:
        kind, tag = request.query.get("_type"), request.query.get("_tag")
        body = await request.text()
        form = {k: v[0] for k, v in parse_qs(body, keep_blank_values=True).items()}
        post = request.method == "POST"
        if self.down:
            return web.Response(status=500)
        if kind is None:
            pem = self.key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            text = pem.decode().strip().replace("\n", "\\n")
            page = f'<script>var pubKey = "{text}";</script>'
            if self.logged_in and self.in_use:
                page += (
                    f'<input type="radio" id="radio1" name="preempt_sessid" value={OTHER_SESSION} checked/>'
                )
            response = web.Response(text=page)
            response.set_cookie("SID", "fake")
            return response
        if request.cookies.get("SID") != "fake":
            self.problems.append("no cookie")
        if tag == "login_entry" and not post:
            return web.json_response({"lockingTime": self.locked, "loginErrMsg": "", "sess_token": "pre"})
        if tag == "login_token":
            return web.Response(text=f"<ajax_response_xml_root>{CHALLENGE}</ajax_response_xml_root>")
        if tag == "login_entry":
            self.logins += 1
            want = hashlib.sha256((self.password + CHALLENGE).encode()).hexdigest()
            if (form["Username"], form["Password"], form["_sessionTOKEN"]) != (USERNAME, want, "pre"):
                return web.json_response({"loginErrMsg": "wrong password"})
            if self.logged_in:
                self.problems.append("two sessions at once")
            self.logged_in = True
            return web.json_response({"login_need_refresh": True})
        if tag == "login_preempt":
            if form != {"preempt_sessid": OTHER_SESSION, "action": "preempt"} or not self.in_use:
                self.problems.append(f"bad takeover {body}")
            self.takeovers += 1
            self.in_use = self.refuse_takeover
            return web.json_response({"login_need_refresh": not self.refuse_takeover})
        if tag == "logout_entry":
            self.logged_in = False
            return web.Response()
        if kind == "menuView":
            self.pages += 1
            if self.pages in self.lose_session_at:
                self.logged_in = False
        if not self.logged_in or (self.in_use and kind == "menuView"):
            return web.Response(text="<html><title>404 Not Found</title><br></html>")
        if kind == "menuView":
            token = "".join(f"\\x{b:02x}" for b in TOKEN.encode())
            return web.Response(text=f'_sessionTmpToken = "{token}";')
        if post:
            return self._write(request, tag, body, form)
        return self._read(tag)

    def _write(self, request: web.Request, tag: str | None, body: str, form: dict[str, str]) -> web.Response:
        check = self.key.decrypt(base64.b64decode(request.headers["Check"]), padding.PKCS1v15()).decode()
        if check != hashlib.sha256(body.encode()).hexdigest():
            self.problems.append("bad signature")
        if [k for k, _ in parse_qsl(body)] != ["IF_ACTION", "Enable", "_InstID", "_sessionTOKEN"]:
            self.problems.append(f"unexpected fields in {body}")
        if (
            tag != "wlan_wlansssidconf_lua.lua"
            or form["IF_ACTION"] != "Apply"
            or form["_sessionTOKEN"] != TOKEN
        ):
            self.problems.append(f"bad write to {tag}: {body}")
        self.writes.append(form)
        if not self.ignore_writes:
            self.ap(form["_InstID"].removeprefix("DEV.WIFI."))["Enable"] = form["Enable"]
        return self._reply({})

    def _read(self, tag: str | None) -> web.Response:
        if self.writes and self.fail_reads_after_write:
            return web.Response(status=500)
        match tag:
            case "wlan_wlansssidconf_lua.lua":
                return self._reply(
                    {
                        "OBJ_WLANAP_ID": self.aps,
                        "OBJ_MAP_MASTER_ID": [
                            {"_InstID": "IGD", "EnBandSteer": str(int(self.band_steering))}
                        ],
                        "OBJ_WLANMLO_ID": [
                            {
                                "_InstID": "IGD",
                                "MloEnable": str(int(bool(self.mlo_ssid))),
                                "MLOSSID": self.mlo_ssid,
                            }
                        ],
                    }
                )
            case "wlan_wlanbasicadconf_lua.lua":
                return self._reply({"OBJ_WLANSETTING_ID": self.radios})
            case "devmgr_statusmgr_lua.lua":
                info = {
                    "_InstID": "IGD",
                    "ModelName": "F8748Q",
                    "HardwareVer": "V2.0",
                    "SoftwareVer": self.firmware,
                }
                return self._reply({"OBJ_DEVINFO_ID": [info]})
        self.problems.append(f"unexpected read of {tag}")
        return web.Response(status=404)

    def _reply(self, objects: dict[str, list[dict[str, str]]]) -> web.Response:
        parts = ["<r><IF_ERRORPARAM>SUCC</IF_ERRORPARAM><IF_ERRORSTR>SUCC</IF_ERRORSTR>"]
        for name, instances in objects.items():
            parts.append(f"<{name}>")
            for fields in instances:
                values = "".join(
                    f"<ParaName>{k}</ParaName><ParaValue>{escape(v)}</ParaValue>" for k, v in fields.items()
                )
                parts.append(f"<Instance>{values}</Instance>")
            parts.append(f"</{name}>")
        return web.Response(text="".join(parts) + "</r>")
