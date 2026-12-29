"""SSL certificate dashboard. Run: python app.py, then open http://127.0.0.1:8000"""
import base64
import hmac
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from cryptography import x509

import importer
import mailer

PORT = int(os.environ.get("PORT", 8000))
PUBLIC_HOST = os.environ.get("RENDER_EXTERNAL_HOSTNAME")  # set by Render
HOSTS = (PUBLIC_HOST,) if PUBLIC_HOST else (f"127.0.0.1:{PORT}", f"localhost:{PORT}")


PASSWORD = os.environ.get("APP_PASSWORD", "")
FULL = not PUBLIC_HOST or bool(PASSWORD)  # all features on

SITES = Path(__file__).with_name("sites.json")
LOCK = threading.Lock()


def load_sites():
    """Return {website: owner email}."""
    data = json.loads(SITES.read_text()) if SITES.exists() else {}
    return dict.fromkeys(data, "") if isinstance(data, list) else data


def save_site(site, owner="", remove=False):
    with LOCK:
        sites = load_sites()
        if remove:
            sites.pop(site, None)
        else:
            sites[site] = owner or sites.get(site, "")
        SITES.write_text(json.dumps(sites))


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
        "days_left": left,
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

    def reply(self, data):
        self.send(json.dumps(data).encode(), "application/json")

    def authorised(self):
        if not (PUBLIC_HOST and PASSWORD):
            return True
        expected = "Basic " + base64.b64encode(f"admin:{PASSWORD}".encode()).decode()
        if hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected.encode()):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="CertWatch"')
        self.end_headers()
        return False

    def do_GET(self):
        if not self.authorised():
            return
        if self.headers.get("Host") not in HOSTS or self.path not in ("/", "/sites"):
            return self.send_error(404)
        if self.path == "/sites":  # saving and mail work only on your own computer
            if not FULL:
                return self.reply({"sites": {}, "local": False})
            return self.reply({"sites": load_sites(), "local": True})
        self.send(Path(__file__).with_name("index.html").read_bytes(), "text/html")

    def import_excel(self):
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 5_000_000:
                raise ValueError("The file is empty or larger than 5 MB.")
            sites, problems = importer.read_excel(self.rfile.read(size))
        except ValueError as error:
            return self.reply({"error": str(error)})
        except Exception:
            return self.reply({"error": "Could not read the file. Save it as .xlsx and try again."})
        for site, owner in sites.items():
            save_site(site, owner)
        self.reply({"added": len(sites), "problems": problems})

    def do_POST(self):
        if not self.authorised():
            return
        if self.path == "/import":
            # Local only. This content type cannot be sent by other websites without permission.
            if (not FULL or self.headers.get("Host") not in HOSTS
                    or self.headers.get("Content-Type") != "application/octet-stream"):
                return self.send_error(404)
            return self.import_excel()
        allowed = ("/check",) if not FULL else ("/check", "/remove", "/test-mail")
        if (self.headers.get("Host") not in HOSTS or self.path not in allowed
                or self.headers.get("Content-Type") != "application/json"):
            return self.send_error(404)
        try:
            body = self.rfile.read(min(int(self.headers["Content-Length"]), 4096))
            data = json.loads(body)
            url = str(data["url"])
            owner = str(data.get("owner", "")).strip()
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        if self.path == "/remove":
            save_site(url, remove=True)
            return self.reply({})
        if self.path == "/test-mail":
            owner = load_sites().get(url)
            result = check(url)
            if not owner or "error" in result:
                return self.reply({"error": result.get("error", "No owner email saved for this website.")})
            subject, text = mailer.compose(result)
            try:
                mailer.send(owner, "[TEST] " + subject, "This is a test mail.\n\n" + text)
            except KeyError as error:
                return self.reply({"error": f"{error.args[0]} is missing in .env"})
            except Exception as error:
                return self.reply({"error": f"Mail failed: {error}"})
            return self.reply({})
        if owner and not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", owner):
            return self.reply({"error": "Enter one valid owner email address."})
        result = check(url)
        if FULL and "error" not in result:
            save_site(result["website"], owner)
            result["owner"] = load_sites()[result["website"]]
        self.reply(result)


if __name__ == "__main__":
    if FULL:
        mailer.load_env()
        threading.Thread(target=mailer.run, args=(load_sites, check), daemon=True).start()
    address = "0.0.0.0" if PUBLIC_HOST else "127.0.0.1"
    print(f"Listening on {address}:{PORT}")
    ThreadingHTTPServer((address, PORT), Handler).serve_forever()
