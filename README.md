# Book Me Kenya v1.4 — M-Pesa sandbox-only STK test lab

**New setup guide: [MPESA_STK_SANDBOX_START_HERE.md](MPESA_STK_SANDBOX_START_HERE.md).** Existing marketplace features are preserved. The admin test page does NOT take real payments or mark bookings as paid.

---

# 🇰🇪 Book Me Kenya — complete local marketplace MVP

**Book anybody, for any profession.** This app is not limited to salons or photography: performers, DJs, musicians, street vendors, cleaners, teachers, technicians, artists, and any other legitimate profession can register a custom career and create bookable offerings.

## Quick setup (Windows + VS Code)

1. Extract this ZIP into its **own new folder**, for example `Desktop\BookMeKenya_Complete`. Keep your original `BookMeKenya` folder as a backup.
2. For the easiest Windows launch, **double-click `SETUP_AND_START_WINDOWS.bat`** inside the extracted folder. It creates the Python environment, installs dependencies and starts the app. Or use the VS Code method below.
3. Open the **extracted** folder in VS Code using **File > Open Folder**.
4. Open **Terminal > New Terminal** in VS Code.
5. Run these PowerShell commands, **one at a time**:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe app.py
   ```

6. Visit <http://127.0.0.1:5000> (type it directly into the address bar, without any asterisks).
7. Select **List your talent** and create an account. Describe your career with your own words and create one or more services.
8. Use a separate account (a different email) to test the customer booking flow.
9. For professional requests, visit **Dashboard**, then **Confirm** or **Decline** the booking.

You can stop the server with **Ctrl+C**. Restart it with `.\.venv\Scripts\python.exe app.py`.

**Note about existing data:** This version uses **`bookme_platform.db`**, a fresh database, so your previous `bookings.db` and your original dashboard password remain untouched inside the *old folder*. Previous demonstration appointments are **not imported** because they were booked against broad service categories, not individual professionals. New accounts and passwords are created with this version.

## Features built

- Account creation, sign-in and password hashing.
- Anyone who signs in can **become a professional**, type a custom career / profession, and choose a city and working hours.
- Multiple offerings per professional (with details, KSh price and 30–720-minute duration, and where the service happens); edit, hide and show listings.
- Search the marketplace by **any profession, performer, service name or city**.
- Each professional gets a public profile page and a booking link for each offering.
- Customers book 30-minute-increment start times up to 90 days ahead, using **East Africa Time**.
- Avoids overlapping bookings across **all services belonging to the same professional**, even when multiple users submit concurrently (SQLite write transaction).
- Bookings begin **Pending** and can be confirmed, declined or cancelled from the relevant dashboard. Pending/confirmed requests reserve time slots. Declined/cancelled requests release slots.
- Forms use CSRF tokens, access controls and server-side validation.
- Optional public WhatsApp link, shown **only if the professional opts in**.
- Mobile-friendly responsive site.
- Administrator overview at `/admin` (access granted locally, not from unverified email addresses).

## Grant administrator access (optional)

1. First create your own account using the website.
2. Stop the app in the terminal with **Ctrl+C**.
3. Run the following, substituting **the email you registered**:

   ```powershell
   .\.venv\Scripts\python.exe app.py grant-admin YOUR_EMAIL@example.com
   .\.venv\Scripts\python.exe app.py
   ```

4. Sign in and open <http://127.0.0.1:5000/admin>.

## Testing

Run the included tests from the project folder:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## BEFORE publishing or accepting real bookings

This is a **functional local MVP, not a fully hardened or deployed commercial platform**. The following work remains for public launch:

- Add verified email/phone ownership, account recovery, abuse/rate-limit defenses, moderation and reporting to limit fraudulent profiles.
- Add a proper privacy notice, terms and Kenyan data-protection compliance review, plus data retention/deletion workflows, secure backups, and incident response.
- Deploy behind HTTPS with a trusted domain, persistent database, proper server monitoring, secret management and production web server. SQLite may need to be migrated to PostgreSQL as traffic grows.
- Add verified messaging notifications (currently bookings appear in dashboards, not via SMS/WhatsApp/email) and a business dispute/refund workflow where needed.
- Payment collection is **not integrated**. Displayed KSh prices are quotes; customers are not charged. Integrating M-Pesa requires approved Safaricom API credentials and careful transaction reconciliation.
- Working days and hours currently apply per professional; there is not yet an exceptions/holidays calendar, provider identity verification or marketplace commission system.

**For local use, the server runs on `127.0.0.1:5000`.** Do not expose the development server to the public internet. Do not collect real customer data while testing the app on your laptop.

### Optional hosting command after the launch checklist is completed

On a server with the environment variables from `.env.example` set and the project installed:

```powershell
.\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:8080 app:app
```

Waitress is a WSGI server, **not** an HTTPS reverse proxy. Configure TLS, host headers, privacy controls and persistent storage before public exposure.

---

## Upgrade: Launch Preparation Edition (v1.1)

This ZIP contains the **entire app** again (not just patches). Copying all these files into the older complete-MVP folder will preserve its `bookme_platform.db` and existing accounts; the database schema updates automatically when the app starts. **Back up the database first.** The original tutorial `bookings.db` belongs to a different prototype and is not imported here.

New tools:

- **Block individual days off** in your professional dashboard. A date cannot be blocked while it still has pending/confirmed requests; cancel or resolve those first.
- **Export your received bookings as CSV**, available from your dashboard; keep exports private because they include customer names and emails.
- **Report suspicious professional listings** (signed-in customers), with an admin review list.
- **Suspend and restore professional listings** in the admin overview. Suspended listings cannot receive new bookings; existing bookings still require manual handling.
- Security response headers and a **persistent storage requirement** when running with `BOOKME_PRODUCTION=1`.
- A `Dockerfile` for hosting and an optional `RUN_TESTS_WINDOWS.bat` script.

### Local upgrade procedure on Windows

1. **Stop** the running server with **Ctrl+C**.
2. Keep a copy of your old `BookMeKenya_Complete` folder as a backup, including the `.db` file and hidden `.bookme_secret` file.
3. Extract this ZIP to a **new folder**. To preserve accounts and bookings, copy **both** `bookme_platform.db` **and** `.bookme_secret` from your earlier complete-MVP folder to the new folder. `.bookme_secret` is hidden, so enable *View > Show > Hidden items* in File Explorer. Do not post it or share it.
4. In the new folder, run `SETUP_AND_START_WINDOWS.bat`. The app will create or update its tables. The first run might require internet access to install Python packages.
5. Test booking a service, blocking a different date, using the CSV export and filing a report with a second test account. Use fake customer information for testing.
6. To run the automated tests, double-click `RUN_TESTS_WINDOWS.bat` or run `python -m unittest discover -s tests -v` from the active environment.

### OPTIONAL: Stage the website on Railway (not yet an open public launch)

Railway supports Flask/Docker web services with **persistent volumes**. Hosting may incur charges. See [Railway documentation](https://docs.railway.com/volumes) for current limits and prices. Do not follow these steps with real personal information before the security checklist below is addressed.

1. Create a **private GitHub repository**, upload the application code from this ZIP **without** `.env`, `.bookme_secret`, any `.db` files, or `.venv`. This ZIP's `.gitignore` and `.dockerignore` help prevent accidental exposure, but inspect uploaded files yourself.
2. In Railway, create a service from this GitHub repository. It should recognize the included `Dockerfile`.
3. Attach a **persistent volume mounted at `/data`** to the service **before first start**. Railway only mounts the volume at runtime, so keep database creation in application startup.
4. Set Railway **service variables**:
   - `BOOKME_PRODUCTION=1`
   - `BOOKME_DB=/data/bookme_platform.db`
   - `BOOKME_SECRET_KEY=` a long random secret generated securely (at least 32 random bytes). **Never commit this secret.** Keep it stable across deployments so existing sessions do not break.
5. Railway sets a `PORT` variable and gives a public HTTPS domain if you enable Networking. The `Dockerfile` starts Waitress bound to the assigned port. Configure domain routing and monitor the health endpoint `/healthz`.
6. **Restrict access to your staging testers**—a public URL should not mean publicly advertising the platform. Test multiple signups, persistence after a redeploy, conflicts, admin moderation and cancellations.
7. Set up Railway volume backups, app monitoring and an incident process. The database file is not an alternative to backups. Never run multiple replicas against the same SQLite file.

**Be aware:** The program uses SQLite and the minimal Flask app with Waitress. It is appropriate for local trials/small staging, not automatically for high-volume public use. Consider moving to a managed database like PostgreSQL and implementing an appropriate migration as usage grows.

### Before inviting real customers or taking money

This software **does not yet** provide email/phone ownership verification, email delivery, recovery links, login abuse protection, identity verification for vendors, a user-data deletion flow, consent/retention controls, a published privacy notice, data protection legal review, professional vetting, dispute support, fraud controls, or integrated M-Pesa payment confirmation. Do these before public launch; do not claim those controls exist. For Kenya, review the Data Protection Act requirements with qualified legal advice for your specific model and data collection.

Listed prices are quotes only: **no payments are processed**. If you later add M-Pesa, integrate official Safaricom Daraja credentials and use server-side callbacks and transaction reconciliation before confirming payment. Never trust a browser's "paid" message as evidence of payment.

### Troubleshooting

- `ModuleNotFoundError: flask`: run `SETUP_AND_START_WINDOWS.bat` or install `requirements.txt` using the folder's `.venv` Python.
- Wrong records / empty dashboard: you probably opened a different folder or forgot to copy both `bookme_platform.db` and `.bookme_secret` into the new folder.
- `Production requires BOOKME_DB`: set `BOOKME_DB` to a writable **persistent** directory before starting in production.
- Date appears unavailable: check your workdays, working hours, blocking rules, and any pending/confirmed appointments.
- Server won't start: stop the previous instance with **Ctrl+C**, then retry. Only one service should use the same port.


## Upgrade: Account Security & Notifications (v1.2)

This ZIP is a **complete replacement** for v1.1. Back up and copy your existing `bookme_platform.db` and `.bookme_secret` into this new folder *before* running it to keep your accounts and bookings. **Do not overwrite the old database with an empty one.** The database migration preserves records and adds new tables/columns. Keep `.bookme_secret` private.

What's new:
- Email verification with expiring one-time links (24 hours) and optional real SMTP delivery. **Existing accounts also need to verify**; they can use the Account page to request their link. Until verified, users may sign in and see dashboards but cannot list services or book.
- Password recovery with expiring, single-use reset links (30 minutes).
- Basic login and verification/reset throttling, and an option to suspend non-admin accounts. Basic limits are **not a full bot-protection solution**.
- In-app notifications for booking requests, confirmations, declines and cancellations. These are NOT SMS or WhatsApp and do not guarantee real-time delivery.
- Admin booking overview, account suspension and profile review label (reviewed is not identity verified).
- Fixes overlap checking across different services offered by the same professional.

**Local email links:** Without SMTP, links are printed to the **VS Code terminal running the Flask server**, not sent to real email addresses. This is for local testing ONLY. On signup or Account security → Resend, copy the complete link from the terminal into your browser. Do not share these links.

**Real emails:** Set `BOOKME_SMTP_HOST`, `BOOKME_SMTP_PORT`, `BOOKME_SMTP_MODE` (`starttls` or `ssl`), `BOOKME_SMTP_USER`, `BOOKME_SMTP_PASSWORD`, `BOOKME_FROM_EMAIL`, and `BOOKME_BASE_URL` on your trusted hosting platform. In production, HTTPS base URL and configured SMTP host and From address are required. Test delivery, bounce handling, abuse prevention and deliverability before inviting users. Never add SMTP credentials to code or public GitHub.

**Payments:** There is **NO M-Pesa integration** in this ZIP. All amounts are quotes only and no card/mobile-money data is collected. Obtain official Daraja credentials and build/test server-side callback verification before taking any deposits.

**Launch:** Still needs a Kenyan privacy/terms review, data subject rights/deletion, verified payment workflow, identity checks for higher-risk services, anti-spam protections, managed backups, operational monitoring, abuse support and realistic end-to-end testing. Do not treat this as production-ready.

**Security note:** If you change your `BOOKME_SECRET_KEY` or lose `.bookme_secret`, existing sessions will stop working. Keep secrets safe and back up data before upgrading. The local Flask server is not suitable for public exposure.
