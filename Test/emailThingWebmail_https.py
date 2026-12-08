"""Exercise the installed checker with real curl and an ephemeral loopback TLS server."""
import os
import ssl
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        self.send_response(200 if self.path == "/robots.txt" else self.server.api_code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


def main():
    checker = Path(__file__).resolve().parents[1] / "emailThingWebmail" / "install-host.sh"
    # WSL mirrored networking may send 127.0.0.1 through the Windows host.
    host = "127.0.0.2"
    with tempfile.TemporaryDirectory() as temp, HTTPServer((host, 0), Fixture) as server:
        key, cert = (str(Path(temp) / name) for name in ("key.pem", "cert.pem"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-subj", "/CN=localhost", "-addext", f"subjectAltName=IP:{host}",
                        "-days", "1", "-keyout", key, "-out", cert], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.requests = []
        origin = f"https://{host}:{server.server_port}"
        command = ["bash", str(checker), "--check", origin, origin]
        env = dict(os.environ, NO_PROXY=host, no_proxy=host)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            for trusted, code, expected in ((True, 200, 0), (True, 404, 1), (False, 200, 1)):
                server.api_code = code
                server.requests.clear()
                run_env = {**env, "CURL_CA_BUNDLE": cert} if trusted else env
                result = subprocess.run(command, env=run_env, timeout=45, capture_output=True)
                assert result.returncode == expected, (code, result.stdout, result.stderr)
                assert server.requests == (["/robots.txt", "/sitemap.json"] if trusted else [])
        finally:
            server.shutdown()
            worker.join()
    print("Real HTTPS checks passed: trusted success, HTTP failure and untrusted certificate.")


if __name__ == "__main__":
    main()
