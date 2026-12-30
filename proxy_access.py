"""Explicit, opt-in HTTPS reverse proxy policy. No forwarded client IP trust."""
import hmac
import ipaddress
import re
from dataclasses import dataclass, field

LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::([0-9]{1,5}))?\Z")
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
TOKEN = re.compile(r"[0-9a-f]{64}\Z")
PRIVATE_NETS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
CALLBACK = "/oauth/google/callback"


def valid_https_origin(origin):
    if not isinstance(origin, str) or not origin.startswith("https://"):
        return False
    host = origin[8:]
    parts = host.split(".")
    return (len(host) <= 253 and len(parts) >= 2 and all(LABEL.fullmatch(p) for p in parts)
            and any(c.isalpha() for c in parts[-1]) and host != "localhost")


def local_origin(host):
    if not isinstance(host, str):
        return None
    m = LOCAL_HOST.fullmatch(host)
    if not m or (m.group(1) and not 1 <= int(m.group(1)) <= 65535):
        return None
    return "http://" + host


def valid_redirect(redirect, env):
    if not isinstance(redirect, str) or not redirect.endswith(CALLBACK):
        return False
    origin = redirect[:-len(CALLBACK)]
    if origin.startswith("http://") and ":" in origin[7:] and local_origin(origin[7:]) == origin:
        return True
    configured = env.get("OPERIS_HTTPS_ORIGIN", "")
    return valid_https_origin(configured) and origin == configured


@dataclass(frozen=True)
class ProxyAccess:
    origin: str = ""
    peer: str = ""
    token: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, env):
        origin = env.get("OPERIS_HTTPS_ORIGIN", "")
        peer = env.get("OPERIS_PROXY_IP", "")
        token = env.get("OPERIS_PROXY_TOKEN", "")
        if not any((origin, peer, token)):
            return cls()
        try:
            address = ipaddress.IPv4Address(peer)
        except (ValueError, TypeError):
            raise ValueError("Adresse du proxy invalide.") from None
        if not (valid_https_origin(origin) and any(address in n for n in PRIVATE_NETS)
                and isinstance(token, str) and TOKEN.fullmatch(token)):
            raise ValueError("Configuration HTTPS du proxy invalide ou incomplète.")
        return cls(origin, str(address), token)

    def request_origin(self, headers, peer):
        hosts = headers.get_all("Host", [])
        if len(hosts) != 1:
            return None
        host = hosts[0]
        local = local_origin(host)
        tokens = headers.get_all("X-Operis-Proxy-Token", [])
        schemes = headers.get_all("X-Forwarded-Proto", [])
        # A plain SSH tunnel is still supported. Never downgrade a proxy-marked request.
        if local and not tokens and not schemes:
            return local
        valid = (self.origin and host == self.origin[8:] and peer == self.peer
                 and schemes == ["https"] and len(tokens) == 1
                 and isinstance(tokens[0], str) and TOKEN.fullmatch(tokens[0])
                 and hmac.compare_digest(tokens[0], self.token))
        return self.origin if valid else None
