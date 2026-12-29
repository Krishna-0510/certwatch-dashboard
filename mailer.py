"""Twice-daily expiry mail (8:15 AM and 5:00 PM IST) sent through Outlook SMTP."""
import json
import os
import smtplib
import ssl
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
SLOTS = ((8, 15), (17, 0))
LIMIT = 30  # mail when this many days or fewer are left
FOLDER = Path(__file__).parent
SENT = FOLDER / "last_sent.txt"


def load_env():
    path = FOLDER / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, found, value = line.partition("=")
            if found and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


def send(to, subject, body):
    user = os.environ["SMTP_USER"]
    mail = EmailMessage()
    mail["From"] = formataddr(("CertWatch (No Reply)", os.environ.get("MAIL_FROM") or user))
    mail["To"] = to
    mail["Subject"] = subject
    mail["Auto-Submitted"] = "auto-generated"
    mail.set_content(body)
    with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.office365.com"),
                      int(os.environ.get("SMTP_PORT", 587)), timeout=30) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(user, os.environ["SMTP_PASSWORD"])
        server.send_message(mail)


TEMPLATE = """Hello,

The SSL certificate for the website below needs renewal.

Website     : {website}
Status      : {status}
Issued by   : {issuer}
Issue date  : {issued}
Expiry date : {expires}

{action} These alerts stop automatically once the certificate is renewed.

Regards,
CertWatch

This is an automated message. Please do not reply.
"""


def compose(result):
    """Return (subject, body) for one website."""
    days = result["days_left"]
    if days <= 0:
        status, headline = "Expired", "has expired"
        action = "Please renew it immediately, as visitors may see security warnings."
    else:
        count = int(days)
        span = f"{count} day{'' if count == 1 else 's'}" if count else "less than 1 day"
        status, headline = f"Expires in {span}", f"expires in {span}"
        action = f"Please renew it before {result['expires']} to avoid security warnings."
    subject = f"Action required: SSL certificate for {result['website']} {headline}"
    return subject, TEMPLATE.format(status=status, action=action, **{
        key: result[key] for key in ("website", "issuer", "issued", "expires")})


def due_slot(now):
    """The slot to send now; allows up to 1 hour late."""
    for hour, minute in SLOTS:
        start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if start <= now < start + timedelta(hours=1):
            return start.strftime("%Y-%m-%d %H:%M")


def tick(get_sites, check, now):
    slot = due_slot(now)
    if not slot:
        return
    done = json.loads(SENT.read_text()) if SENT.exists() else {}
    for site, owner in get_sites().items():
        if not owner or done.get(site) == slot:
            continue
        try:
            result = check(site)
            if "error" in result:
                print("Check failed:", result["error"], flush=True)
                continue  # tried again in a minute
            if result["days_left"] <= LIMIT:
                send(owner, *compose(result))
                print("Alert sent:", site, "->", owner, flush=True)
            done[site] = slot
            SENT.write_text(json.dumps(done))
        except Exception as error:  # one bad address must not stop the others
            print("Mail failed for", site, error, flush=True)


def run(get_sites, check):
    while True:
        try:
            tick(get_sites, check, datetime.now(IST))
        except Exception as error:  # keep running; retried in a minute
            print("Mail failed:", error, flush=True)
        time.sleep(60)
