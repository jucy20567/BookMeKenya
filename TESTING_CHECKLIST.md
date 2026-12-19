# Book Me Kenya 1.2 — Test checklist (local only)

Use fake customer information. **Do not expose the Flask development server to the public internet.**

1. Stop the previous app. Back up the old folder and `bookme_platform.db` plus `.bookme_secret`. Extract this ZIP to a different folder. If you need existing data, run `MIGRATE_FROM_PREVIOUS_WINDOWS.bat` before starting the new app.
2. Run `SETUP_AND_START_WINDOWS.bat` (install Python and pip dependencies first if needed).
3. Sign in with your existing account. Open **Account**. It should indicate that email verification is needed, even for pre-existing accounts.
4. Click **Send another verification link**. Look in the **same terminal window** that runs Flask for the local-development email link. Copy the URL into Chrome, confirm verification, then return to the dashboard.
5. Register another **test** account. Verify it using a different link. Click **List your talent**, type your own career (e.g., `DJ / Dancer / Street Vendor`), and publish two offerings.
6. From the first account, book one offering. Check that the second offering of the **same professional** cannot be booked for an overlapping time.
7. Confirm or decline a booking using the professional account. Check the **Notifications** section on both dashboards. Mark notifications as read.
8. Use **Forgot password?** from the sign-in screen. A one-use reset link should appear in the Flask terminal, change the password and log out all existing sessions.
9. Sign into your administrator account and open `/admin`. Check booking overview, user suspension, profile review labels and reports. Do not suspend real users just to test.
10. Double-click `RUN_TESTS_WINDOWS.bat`. If tests fail, copy the first error shown in the terminal.

## What isn't included yet

- Real M-Pesa payments or payment reconciliation.
- SMS and WhatsApp delivery. Notifications are in-app only.
- Automatic identity/background verification of professionals. “Profile reviewed” means an administrator manually reviewed a listing; it **does not verify identity**.
- Email delivery without separately configured SMTP credentials. With no SMTP, links are shown in local server terminal only.
- A legal/privacy compliance review, data deletion request workflow, production-grade rate limiting or independent penetration test.

**Do not publish as a commercial service or invite real customers until these are addressed.**

## Added v1.3 smoke tests

- [ ] Confirm your existing account, admin privilege, provider profile and bookings survived the migration.
- [ ] Open Account security and turn **off** booking emails. Verify in-app notifications continue to show.
- [ ] Download your data export JSON and inspect that it contains no password hash or unrelated user contacts.
- [ ] Submit a deletion review request using a **test** account. Verify the admin sees it and that the account still exists.
- [ ] Confirm a test appointment scheduled within 24 hours, run `SEND_BOOKING_NOTIFICATIONS_WINDOWS.bat`, and check notifications in both users' dashboards. Running again should not duplicate reminders.
- [ ] With SMTP set up, run the worker and check email delivery on **test** mailboxes. Without SMTP, queue remains unsent.
- [ ] Without Daraja credentials, the sandbox check explains how to configure them; it must never charge or mark a booking paid.
- [ ] Run `RUN_TESTS_WINDOWS.bat` and check its summary for failures.
