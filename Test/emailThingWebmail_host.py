"""Offline contract tests. --live additionally creates a disposable lab-only mailbox."""
import json
import secrets
import stat
import subprocess
import sys
import tempfile
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PLUGIN = Path(__file__).resolve().parents[1] / "emailThingWebmail"
sys.path.insert(0, str(PLUGIN / "modules"))
import host
from stack import API_KEYS, compose_model, hosts


def offline():
    domains = ("web.cpn-test.example", "api.cpn-test.example", "mail.cpn-test.example")
    hosts(*domains)
    for bad in ["https://example.com", "-bad.example", "bad..example", "api.emailthing.app", "a;false.example", domains[1]]:
        try:
            hosts(bad, *domains[1:])
        except ValueError:
            continue
        raise AssertionError("Unsafe host accepted")
    with tempfile.TemporaryDirectory() as d:
        host.ROOT = Path(d)
        host.init(domains)
        path = host.ROOT / "config.php"
        original = path.read_bytes()
        try:
            host.init(domains)
        except ValueError:
            pass
        else:
            raise AssertionError("Replaced previous config")
        assert path.read_bytes() == original and stat.S_IMODE(path.stat().st_mode) == 0o600
        cfg = json.loads(subprocess.check_output(["php", "-r", "echo json_encode(require $argv[1]);", str(path)]))
        assert len(cfg["NEXT_PUBLIC_NOTIFICATIONS_PUBLIC_KEY"]) == 87 and len(cfg["WEB_NOTIFICATIONS_PRIVATE_KEY"]) == 43
        model = compose_model(Path(d))
        assert cfg["ENCRYPT_SECRET"] not in json.dumps(model)
        services = model["services"]
        assert not any("ports" in services[s] for s in ("db", "redis", "schema"))
        assert all(services[s]["ports"][0].startswith("127.0.0.1:") for s in ("api", "pwa"))
        assert all(services["api"]["environment"][k] is None for k in API_KEYS)
    print("Private config, key retention, hostname validation and Compose contracts passed.")


def live(cycle):
    # Refuse to create users on an operator deployment.
    config = Path("/opt/cpn-emailthing/config.php")
    web = subprocess.check_output(["php", "-r", "echo (require $argv[1])['WEB_HOST'];", str(config)]).decode()
    if web != "web.cpn-test.example":
        raise RuntimeError("Live tests are restricted to the disposable web.cpn-test.example deployment.")
    invite = Path("/opt/cpn-emailthing/invite.url")
    assert stat.S_IMODE(invite.stat().st_mode) == 0o600
    url = urlsplit(invite.read_text().strip())
    assert url.hostname == web
    account = {"username": secrets.token_hex(7), "password": secrets.token_urlsafe(27)}
    # Test the real services over their private bridge; mirrored WSL may route
    # 127.0.0.1 to Windows even when Docker has bound the correct Linux sockets.
    def request(port, method, path, payload=None, origin=web):
        role = "pwa" if port == 18320 else "api"
        address = subprocess.check_output(["docker", "inspect", "-f",
                  '{{(index .NetworkSettings.Networks "cpn-emailthing_default").IPAddress}}',
                  f"cpn-emailthing-{role}-1"]).decode().strip()
        conn = HTTPConnection(address, 3000, timeout=15)
        try:
            conn.request(method, path, json.dumps(payload) if payload else None,
                         {"Origin": "https://" + origin, "Content-Type": "application/json"})
            reply = conn.getresponse()
            return reply.status, reply.read()
        finally:
            conn.close()
    for path in ("/robots.txt", "/register", "/login"):
        assert request(18320, "GET", path)[0] == 200, path
    assert request(18321, "GET", "/sitemap.json")[0] == 200
    assert request(18321, "OPTIONS", "/api/internal/login", origin="emailthing.app")[0] == 403
    for route, data in [("register", dict(account, invite=parse_qs(url.query)["invite"][0])), ("login", account)]:
        status, body = request(18321, "POST", "/api/internal/" + route, data)
        assert status == 200, (route, status)
        result = json.loads(body)
        assert result["token"] and result["mailboxes"], route
        assert request(18320, "GET", "/mail/" + result["mailboxes"][0])[0] == 200
        if route == "register" and cycle:
            for action in ("--stop", "--deploy"):
                subprocess.run(["bash", str(PLUGIN / "install-host.sh"), action], check=True)
    print("Local PWA, API, CORS, registration and password sign-in passed.")


if __name__ == "__main__":
    offline()
    if sys.argv[1:] in (["--live"], ["--live", "--cycle"]):
        live("--cycle" in sys.argv)
