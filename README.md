# CertWatch

CertWatch is a lightweight SSL/TLS certificate monitoring dashboard. It helps track website certificate expiry dates and automatically notify website owners when their certificates are approaching expiration.

## Features

- Retrieve certificate information directly from a website over TLS.
- Display the certificate issuer, issue date, expiry date, total validity period and remaining days.
- Categorize certificates as Healthy, Expiring soon or Expired.
- Add and remove monitored websites and associate them with owner email addresses.
- Bulk import websites and owner email addresses from Excel (.xlsx) files.
- Store monitored websites locally in JSON.
- Send scheduled expiry reminders and manual test emails through Outlook SMTP.

## Technology Stack

| Technology | Purpose |
| --- | --- |
| Python | Backend, certificate retrieval and email scheduling |
| HTML, CSS, JavaScript | Dashboard and frontend interactions |
| `http.server` | Lightweight HTTP server and API endpoints |
| `socket` and `ssl` | Establish TLS connections and retrieve certificates |
| `cryptography` | Parse X.509 certificate details |
| `openpyxl` | Read Excel spreadsheets |
| `smtplib` and `email` | Send email notifications using SMTP |
| JSON | Local storage for websites and notification history |

## Project Structure

```text
certwatch-excel/
├── app.py              # HTTP server, certificate checks and API endpoints
├── importer.py         # Excel import, website normalization and email validation
├── mailer.py           # SMTP email delivery and scheduled expiry alerts
├── index.html          # Dashboard UI, CSS and JavaScript
├── requirements.txt    # Python dependencies
├── .env.example        # Template for SMTP configuration
├── .gitignore          # Files excluded from Git
└── README.md           # Project documentation
```

Local files that should not be committed:

| File / directory | Purpose |
| --- | --- |
| `.env` | Private SMTP configuration and credentials |
| `sites.json` | Saved websites and their owner email addresses |
| `last_sent.txt` | Records the most recent processed notification slots |
| `.venv/` | Local Python virtual environment |
| `__pycache__/` | Generated Python cache files |

The monitoring files are created as needed during normal operation.

## Installation and Setup

### 1. Open the project directory

Clone the repository or open the existing project folder in a terminal.

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

On Linux or macOS:

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure email notifications

Copy `.env.example` to `.env` and enter your SMTP account details.

```env
SMTP_HOST=smtp.office365.com
SMTP_PORT=587
SMTP_USER=noreply@yourcompany.com
SMTP_PASSWORD=your-password
```

Use an account authorized to send mail through SMTP with STARTTLS. Email delivery depends on the mail provider and the account's SMTP authentication policy. Never commit the configured `.env` file.

### 5. Start the application

```bash
python app.py
```

Open the dashboard at:

[http://127.0.0.1:8000](http://127.0.0.1:8000)

SMTP configuration is only required for sending emails; certificate checking works without it.

## Usage

### Add a website

1. Enter a domain or HTTPS URL and the website owner's email address.
2. Click **Check certificate**.
3. View the retrieved certificate details in the dashboard.
4. Use **Remove** to stop monitoring a saved website or **Test mail** to verify email delivery.

### Import websites from Excel

Create an Excel (.xlsx) file with columns such as:

| Website | Owner Email |
| --- | --- |
| example.com | admin@example.com |
| example.org | support@example.org |
| example.net | admin@example.net, it@example.net |

Select the file using **Import from Excel** on the dashboard.

- The importer reads the first worksheet and looks for the header within the first 10 rows.
- It accepts website headers such as Website, URL, Domain or Site, along with an email column.
- Multiple email addresses in an Excel cell can be separated by commas or semicolons.
- The maximum upload size is 5 MB.
- Duplicate entries within the spreadsheet and invalid rows are reported. Re-importing a saved website with valid email addresses updates its owner information.

## Certificate Status

| Status | Remaining validity |
| --- | --- |
| Healthy | More than 30 days |
| Expiring soon | More than 0 days and up to 30 days |
| Expired | 0 days or less |

Status is based on the certificate's expiry date, not overall trustworthiness. The backend attempts TLS certificate verification first; if verification fails, it attempts to retrieve the certificate without verification for inspection and returns a warning for unexpired certificates. The current dashboard does not display that warning.

## Automated Email Notifications

The application checks monitored websites during two daily notification slots:

| Schedule | Time (IST) |
| --- | --- |
| Morning | 8:15 AM |
| Evening | 5:00 PM |

An email is sent to the assigned owner when the certificate has 30 days or less remaining or has already expired. The message includes website and renewal information. An eligible website is processed once per slot after a successful check and, where required, email delivery.

- The application and its host computer must remain running for scheduled notifications.
- A missed notification slot can be processed within one hour of its scheduled time.
- Expiry reminders stop when a renewed certificate has more than 30 days remaining.
- SMTP settings must be valid for emails to be delivered.

## How It Works

1. The dashboard sends the website address to the Python backend.
2. The backend resolves the hostname and opens a TLS connection.
3. The server's X.509 certificate is retrieved and parsed using `cryptography`.
4. The certificate expiry date is compared with the current UTC time to calculate remaining validity and determine its status.
5. The frontend displays the results and the backend saves the website and its owner for local monitoring.
6. A background thread checks expiry status during the scheduled notification windows and sends emails to the appropriate owners.

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/` | Load the dashboard |
| GET | `/sites` | Retrieve saved websites and local-mode information |
| POST | `/check` | Check a certificate and save the successful result's website and owner locally |
| POST | `/import` | Import an Excel file |
| POST | `/remove` | Remove a website from local monitoring |
| POST | `/test-mail` | Send a test notification to a saved owner |

The Excel import endpoint accepts raw file bytes as `application/octet-stream`. Other POST endpoints accept JSON.

## Local and Hosted Modes

The application runs locally on port 8000 by default. A custom port can be set through the `PORT` environment variable.

When deployed on Render with `RENDER_EXTERNAL_HOSTNAME` set, only public website certificate checks are available. Website persistence, Excel import and email notifications are disabled in this hosted mode.

## Git Repository Notes

Commit the source code, dependency list, configuration template and documentation only. Verify that `.gitignore` contains:

```gitignore
.env
.venv/
sites.json
last_sent.txt
__pycache__/
```

Keep real SMTP credentials, owner contact lists and runtime-generated files out of the repository.
