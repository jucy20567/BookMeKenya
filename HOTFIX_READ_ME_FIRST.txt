BOOK ME KENYA v1.3.1 — CSRF SECURITY HOTFIX

This fixes the test failure shown in RUN_TESTS_WINDOWS.bat:
  test_public_page_and_security_basics
  AssertionError: 200 != 400

Cause: A form POST without a token was compared with an empty session token.
Fix: Require both a supplied token and an existing session token before comparing.

FASTEST UPDATE — KEEP YOUR EXISTING v1.3 DATABASE
1. Stop the running Flask app (Ctrl+C in its terminal).
2. BACK UP your current BookMeKenya_v1_3... folder, especially
   bookme_platform.db and .bookme_secret if present.
3. From this hotfix package, copy app.py into your EXISTING running v1.3
   project folder, replacing ONLY the previous app.py.
4. Optional: copy tests/test_app.py into your EXISTING tests folder to
   add extra regression checks (the original failure is already covered).
5. Restart with SETUP_AND_START_WINDOWS.bat, then run RUN_TESTS_WINDOWS.bat.

Do not replace or delete bookme_platform.db. This fix does NOT require
migration, a new admin account, or deleting your old files.

You can also download just the corrected app.py instead of the full ZIP.

EXPECTED: Ran 5 tests ... OK (assuming no unrelated local issues).
Do not use this local prototype for real customer data or payments yet.
