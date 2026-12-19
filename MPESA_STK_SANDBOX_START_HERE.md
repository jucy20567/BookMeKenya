# Book Me Kenya v1.4 — M-Pesa STK Push SANDBOX test lab

**This version is for developers and is strictly sandbox-only.** It retains the full v1.3.1 marketplace. Only administrators can send sandbox STK tests. It does not accept real payments, create payment obligations for customers, or mark bookings as paid.

## 1. Preserve your existing app and data

1. Stop your old Flask process (Ctrl+C).
2. Back up your old project folder, including `bookme_platform.db` and `.bookme_secret`.
3. Extract this ZIP into a separate folder. Don't run the new app against an old, simultaneously running server or database.
4. Double-click `MIGRATE_FROM_PREVIOUS_WINDOWS.bat` **in the NEW folder** and paste the path to the OLD **extracted v1.3.1 project folder**, not its ZIP file.
5. Confirm `bookme_platform.db` now exists in the new folder. The app adds only a new `sandbox_stk_tests` table when it starts.
6. Double-click `SETUP_AND_START_WINDOWS.bat` at least once to create `.venv` and install the Python packages, then stop the server using Ctrl+C.

## 2. Get your sandbox settings

You already verified your Consumer Key and Secret with OAuth. For STK Push you ALSO need:

- **Sandbox STK Passkey**, obtained from Safaricom's Daraja sandbox test credentials or relevant documentation. It is different from the Consumer Secret.
- **Sandbox shortcode**, typically `174379` in published sandbox examples; use the one Safaricom provides in your setup.
- **A public HTTPS callback URL** pointing to your app. `http://127.0.0.1:5000` is only accessible on your own laptop and will not receive Safaricom's callback.

You can get a temporary public HTTPS URL from a trusted tunneling service (for example **ngrok**). Install and configure it separately from its official site, then run `ngrok http 5000` in a SECOND terminal while the app runs locally. The tunnel URL changes on some plans; update it every time. **Never run this with real customer data on a public tunnel.** A tunnel exposing your local app is not a production deployment.

If you don't yet have an HTTPS URL, skip STK attempts for now. The app, bookings, admin panel, and previous OAuth test will still work normally.

## 3. Start the actual sandbox test mode

1. With a public HTTPS tunnel prepared, **stop** the ordinary local Flask server (otherwise port 5000 is busy).
2. Double-click `RUN_STK_SANDBOX_WINDOWS.bat` in the new project folder. It asks for the sandbox Consumer Key, Consumer Secret and STK Passkey privately, plus the sandbox shortcode and **base** tunnel URL (e.g. `https://my-test.ngrok-free.app`). **Do NOT include `/hooks/...` when entering the base URL.**
3. It generates a random secret callback path and starts the app. Your credentials remain in this terminal session's environment; they are not saved to a file.
4. Open `http://127.0.0.1:5000`, sign into your existing admin account, and click **M-Pesa Test** in the top bar (or open `/admin/stk-sandbox`).
5. Enter the sandbox test phone number Safaricom instructs you to use (many examples use `254708374149`). Click **Send SANDBOX STK request**. This sends a KSh 1 **SANDBOX** request only, not a real payment.
6. If the response is accepted, it means only that Safaricom accepted a test request. Later click **Query sandbox result** to request the reported status. Callback reports also appear. **Neither one changes a booking or settles money.**

### Important notes

- Sandbox behavior varies; sandbox requests may succeed without a real handset prompt. Do not expect a prompt on your personal SIM or enter your genuine M-Pesa PIN when testing.
- Don't post your Consumer Key, Secret, Passkey, full callback URL, or bearer token publicly or in screenshots.
- If the server/tunnel stops before the callback arrives, its result may never be received. The query button is available as a secondary diagnostic check.
- If you see `Setup incomplete` at `/admin/stk-sandbox`, follow the message; don't guess at the passkey or callback address.
- Tests are throttled: maximum one initiation per 60 seconds per admin, one status query per 25 seconds.
- The callback endpoint is protected by a long random URL token, **but Daraja STK callbacks are not cryptographically signed**. Callback content is saved only as an **unverified sandbox report**. This is NOT sufficient for financial settlement in a real-money app.
- The payment model is not yet decided (deposits held by Book Me Kenya vs paid directly to professionals). Do not build a live marketplace wallet before resolving this, compliance, refunds, disputes, and reconciliation.
- All M-Pesa calls are hard-coded to `https://sandbox.safaricom.co.ke`; production calls are deliberately unavailable in this version.

## 4. Verify the upgrade

Run `RUN_TESTS_WINDOWS.bat`. The previous Flask tests still run against a temporary test database, and the new STK helper tests use mocks and never contact Safaricom. After the tests, sign into the dashboard, confirm previous listings and bookings are present, and visit `/admin/stk-sandbox`.

## 5. What remains before public launch

Before accepting customers or money, implement independent verified payment reconciliation, payment ledger, idempotent order tracking, refunds, receipts, customer support, fraud controls, legal/compliance review, hosted HTTPS with persistent backups, and a privacy process. A sandbox test result is not evidence of a production payment.

Resources: https://developer.safaricom.co.ke/ and the Daraja M-Pesa Express API documentation.
