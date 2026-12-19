# Book Me Kenya v1.3 — developer upgrade

**This is the full v1.2 marketplace plus v1.3 changes.** It continues to accept arbitrary legitimate careers and gig listings, public marketplace search, booking requests, multi-offering calendar conflict checks, provider dashboard, email verification, password reset, and platform administrator moderation.

## Recommended update (preserves existing accounts and admin privileges)

1. Stop the running old v1.2 app with Ctrl+C.
2. Back up your old folder, especially `bookme_platform.db` and hidden `.bookme_secret`.
3. Extract this ZIP into a **new** folder. Don't overwrite the old one.
4. Run `MIGRATE_FROM_PREVIOUS_WINDOWS.bat` from the new folder and paste the **old extracted folder** path, not the `.zip` filename.
5. Verify the new folder contains `bookme_platform.db` before starting. The migration script will copy the existing database and secret, leaving the original unchanged.
6. Run `SETUP_AND_START_WINDOWS.bat`. Sign in using your existing account. The schema migration automatically adds new tables and a user preference without deleting old records.
7. Visit `http://127.0.0.1:5000/account/security` to manage email preference, export account data, or request deletion review.
8. Visit `http://127.0.0.1:5000/admin` with your existing admin account to view deletion requests.

**Note:** In the previous *single-file* prototype, the database was called `bookings.db`; that old format is not automatically imported into the complete marketplace. These instructions apply to **v1.2**, which uses `bookme_platform.db`.

## Changes in v1.3

- **Queued booking emails:** In-app notifications remain the primary channel; if your SMTP is configured, booking-request and status-change notices are added to the email queue. The worker dispatches them. Email never sends directly inside a booking request.
- **Reminders:** Confirmed bookings starting within the next 24 hours receive one notification per side, even when a professional lists several different services. Reminder command is idempotent for each booking. Run manually or schedule an appropriate worker yourself. It does not run continuously by default.
- **User preferences:** Users can opt out of routine booking emails. Opting out discards unsent queued messages. Account verification and password reset mail remain necessary account-security messages.
- **Personal data export:** Download your account, public profile, offerings, bookings, and dashboard notifications as JSON. This deliberately excludes another customer's contact information.
- **Deletion requests:** Users can request administrator review. Admins see requests and may acknowledge them. **No data is automatically deleted**. An operational deletion/anonymization and retention policy must be developed before launch.
- **Draft privacy and terms pages:** These intentionally identify themselves as drafts; they are **not legal approval** or a compliance certificate.
- **Official Daraja OAuth sandbox checker:** Validates developer credentials against Safaricom's sandbox OAuth endpoint without an STK prompt, payment, callback or booking status change.

## Optional email delivery

Booking notifications appear in the dashboard with no email setup. For SMTP email, configure these environment variables **on the server**, never in the Python source or public git:

```
BOOKME_BASE_URL=https://your-trusted-domain.example
BOOKME_SMTP_HOST=your-smtp-provider-host
BOOKME_SMTP_PORT=587
BOOKME_SMTP_MODE=starttls
BOOKME_SMTP_USER=your-smtp-username
BOOKME_SMTP_PASSWORD=your-smtp-password
BOOKME_FROM_EMAIL=verified-sender@your-domain.example
```

Use the mail provider's verified sender address. Start with a test account and check delivery. **Do not paste SMTP secrets into ChatGPT**. Email queue messages are retained in SQLite, so back up and protect the database. Unsent email retries at most three times; failures need operator review. If the worker is interrupted after an email is delivered but before marking it sent, an email might be sent twice.

Run the worker once with:

```powershell
.\.venv\Scripts\python.exe app.py run-notifications
```

Or double-click `SEND_BOOKING_NOTIFICATIONS_WINDOWS.bat`. This **does not** create a recurring task; for reminders to be automatic, a trusted scheduler or hosted worker must run it regularly, with monitoring. The existing local web server is not intended for public exposure.

## Optional M-Pesa SANDBOX API connection test

Read the [official Safaricom developer portal](https://developer.safaricom.co.ke/) and create a Daraja **sandbox app**. Then set only *sandbox* credentials in your local Windows PowerShell session:

```powershell
$env:BOOKME_MPESA_MODE = "sandbox"
$env:BOOKME_MPESA_CONSUMER_KEY = "YOUR_SANDBOX_KEY"
$env:BOOKME_MPESA_CONSUMER_SECRET = "YOUR_SANDBOX_SECRET"
.\.venv\Scripts\python.exe tools\check_mpesa_sandbox.py
```

Alternatively use `CHECK_MPESA_SANDBOX_WINDOWS.bat` in an environment where the keys are already configured. The script displays only success/failure and never prints your credentials or bearer token.

**It sends a Safaricom sandbox OAuth request only. No checkout button, PIN prompt, STK push, money collection, payment status updates, or merchant settlement is implemented.** Real payment integration requires Safaricom approved live credentials, HTTPS callback endpoints, authentication-independent reconciliation, idempotency, refunds and disputes, and legal/financial review. Do not rely solely on unauthenticated callback content as proof of payment.

## Launch precautions

- Use **test accounts and fictitious information** for local testing. Do not collect real customer personal information until security and operations are complete.
- Production needs HTTPS, persistent database and backups, user support, spam/fraud prevention, profile verification for higher risk sectors, and an effective privacy rights workflow. SQLite with a single deployment is okay for small local demonstrations, but evaluate managed PostgreSQL for scaled hosting.
- Assess your data controller/processor obligations under Kenya's data protection rules, including whether registration with the Office of the Data Protection Commissioner is needed. Official starting point: [ODPC FAQ](https://odpc.go.ke/faqs/). Do not treat the template pages as a legal assessment.
- Avoid publishing `.env`, `.bookme_secret`, `bookme_platform.db`, SMTP credentials, or Daraja keys on GitHub. The included `.gitignore` and `.dockerignore` are safeguards, not substitutes for checking the repository.

## Tests and support

Double-click `RUN_TESTS_WINDOWS.bat`. It executes the included Flask unit tests using an isolated temporary database and fake test accounts. In the build environment, the Python code was compiled, all Jinja templates parsed, and a simulated v1.2-to-v1.3 SQLite migration passed. **The full Flask HTTP test suite must still be run on a computer with Flask installed.** Live email and Safaricom calls were not tested because external credentials are not supplied.
