"""Read websites and owner emails from an Excel (.xlsx) file."""
import io
import re
from urllib.parse import urlparse

from openpyxl import load_workbook

EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


def site_key(text):
    """'https://Example.com/page' -> 'example.com', or None if it isn't a website."""
    try:
        parsed = urlparse(text if "://" in text else "https://" + text)
        host = parsed.hostname
        port = parsed.port if parsed.scheme == "https" else None
        if not host or "." not in host or " " in host:
            return None
        host.encode("idna")
    except ValueError:
        return None
    return host if port in (None, 443) else f"{host}:{port}"


def find_columns(header):
    names = [str(cell or "").lower() for cell in header]
    site = next((i for word in ("website", "url", "domain", "site")
                 for i, name in enumerate(names) if word in name and "mail" not in name), None)
    mails = [i for i, name in enumerate(names) if "mail" in name and "backup" not in name]
    mails.sort(key=lambda i: "owner" not in names[i])
    return site, (mails[0] if mails else None)


def read_excel(data):
    """Return ({website: owner emails}, [problems]) from the first sheet."""
    rows = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True)
    for number, row in enumerate(rows, 1):
        site_col, mail_col = find_columns(row)
        if site_col is not None and mail_col is not None:
            break
        if number >= 10:
            number = None
            break
    else:
        number = None
    if number is None:
        raise ValueError("No header row found with a Website (or URL) column and an Email column.")

    sites, problems = {}, []
    for number, row in enumerate(rows, number + 1):
        def cell(col):
            return str(row[col] or "").strip() if col < len(row) else ""
        website, emails = cell(site_col), cell(mail_col)
        if not website and not emails:
            continue
        key = site_key(website)
        if not key:
            problems.append(f"Row {number}: missing or invalid website")
            continue
        if key in sites:
            problems.append(f"Row {number}: {key} is repeated, skipped")
            continue
        found = [e for e in re.split(r"[;,\s]+", emails) if e]
        if not found or not all(EMAIL.fullmatch(e) for e in found):
            problems.append(f"Row {number}: {key} has a missing or invalid owner email")
            found = []
        sites[key] = ", ".join(found)
    return sites, problems
