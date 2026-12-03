# Application Connection Verification

The active application uses the Flask models declared in `app.py`. Database configuration is loaded from `.env` through `config.py`; no administrator or database credentials are published in this guide.

## Verify the application

1. Configure the database and secret key as described in [SETUP_GUIDE.md](./SETUP_GUIDE.md).
2. Start the app with `.\.venv\Scripts\python.exe run.py`.
3. Confirm the customer routes are reachable and the configured database is available.
4. Provision an administrator through a trusted Flask shell and sign in at `/admin-login`.
5. Confirm an ordinary customer is redirected away from `/admin-dashboard`.
6. Verify that admin state-changing forms submit a valid CSRF token and that actions appear in the admin audit log.
7. Use a test database for financial workflow validation; loan approval records a decision but does not disburse funds.

The deposit management view is read-only. Customer-facing notification delivery, transaction reversals, multi-factor authentication, and database backup scheduling are not implemented.
