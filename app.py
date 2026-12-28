"""SSL certificate dashboard. Run: python app.py, then open http://127.0.0.1:8000"""
import ipaddress
import json
import os
import socket
import ssl
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from cryptography import x509

PORT = int(os.environ.get("PORT", 8000))
PUBLIC_HOST = os.environ.get("RENDER_EXTERNAL_HOSTNAME")  # set by Render
HOSTS = (PUBLIC_HOST,) if PUBLIC_HOST else (f"127.0.0.1:{PORT}", f"localhost:{PORT}")


class Blocked(Exception):
    pass


def resolve(host, port):
    """Return one IP for host, refusing private and internal addresses."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips = [item[4][0] for item in sorted(found, key=lambda i: i[0] != socket.AF_INET)]
    if PUBLIC_HOST and not all(ipaddress.ip_address(ip).is_global for ip in ips):
        raise Blocked
    return ips[0]


def fetch(host, port, context):
    with socket.create_connection((resolve(host, port), port), timeout=10) as sock:
        with context.wrap_socket(sock, server_hostname=host) as tls:
            return tls.getpeercert(binary_form=True)


def check(url):
    try:
        url = url.strip()
        parsed = urlparse(url if "://" in url else "https://" + url)
        host = parsed.hostname
        port = (parsed.port if parsed.scheme == "https" else None) or 443
        if not host or " " in host:
            raise ValueError
        host.encode("idna")
    except ValueError:
        return {"error": "Enter a valid website address, such as example.com."}
    trusted = True
    try:
        try:
            der = fetch(host, port, ssl.create_default_context())
        except ssl.SSLCertVerificationError:
            trusted = False
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            der = fetch(host, port, context)
        cert = x509.load_der_x509_certificate(der)
    except Blocked:
        return {"error": "Only public websites can be checked."}
    except socket.gaierror:
        return {"error": f"Could not find {host}. Check the spelling."}
    except TimeoutError:
        return {"error": f"{host} took too long to respond."}
    except (OSError, ValueError):
        return {"error": f"Could not get a certificate from {host}."}

    start, end = cert.not_valid_before_utc, cert.not_valid_after_utc
    left = (end - datetime.now(timezone.utc)).total_seconds() / 86400
    issuer = cert.issuer.get_attributes_for_oid(x509.NameOID.ORGANIZATION_NAME)
    if left <= 0:
        status = "Expired"
    elif left <= 30:
        status = "Expiring soon"
    else:
        status = "Healthy"
    return {
        "website": host if port == 443 else f"{host}:{port}",
        "status": status,
        "issuer": issuer[0].value if issuer else "Not provided",
        "issued": start.strftime("%d %b %Y"),
        "expires": end.strftime("%d %b %Y"),
        "duration": f"{round((end - start).total_seconds() / 86400)} days",
        "left": "Expired" if left <= 0 else f"{int(left)} days",
        "warning": "" if trusted or left <= 0 else f"Could not verify the certificate chain for {host}.",
    }


class Handler(BaseHTTPRequestHandler):
    def send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") not in HOSTS or self.path != "/":
            return self.send_error(404)
        self.send(Path(__file__).with_name("index.html").read_bytes(), "text/html")

    def do_POST(self):
        if (self.headers.get("Host") not in HOSTS or self.path != "/check"
                or self.headers.get("Content-Type") != "application/json"):
            return self.send_error(404)
        try:
            body = self.rfile.read(min(int(self.headers["Content-Length"]), 4096))
            url = str(json.loads(body)["url"])
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        self.send(json.dumps(check(url)).encode(), "application/json")


if __name__ == "__main__":
    address = "0.0.0.0" if PUBLIC_HOST else "127.0.0.1"
    print(f"Listening on {address}:{PORT}")
    ThreadingHTTPServer((address, PORT), Handler).serve_forever()
