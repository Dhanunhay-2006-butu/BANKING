# SecureBank Setup

## Requirements

- Python 3.10 or later
- MySQL, unless `DATABASE_URL` points to another SQLAlchemy-supported database
- Packages in `requirements.txt`

## Configuration

Create a local `.env` file in the project root. Do not commit it:

```dotenv
SECRET_KEY=<long-random-value>
DEBUG=False
DB_HOST=localhost
DB_PORT=3306
DB_USER=<database-user>
DB_PASSWORD=<database-password>
DB_NAME=banking_system
```

Alternatively, set `DATABASE_URL` to override the individual `DB_*` settings. Keep `DEBUG=False` outside local development. A production deployment must set its own `SECRET_KEY`; the development fallback must not be used in production.

## Install and run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

The application initializes tables when `run.py` starts. The admin audit log and notification archive use new tables created by SQLAlchemy; no existing tables are altered.

## Provision the first administrator

Admin accounts are not created from a public default password. Create or promote an administrator through a trusted, authenticated deployment shell:

```powershell
.\.venv\Scripts\python.exe -m flask --app app shell
```

In the Flask shell, create a dedicated account and set a unique password securely:

```python
from getpass import getpass
from app import db, User

admin = User(
    username="bank-admin",
    email="admin@example.invalid",
    full_name="Bank Administrator",
    phone="",
    account_number="ADMIN-ACCOUNT-001",
    balance=0,
    is_active=True,
    is_admin=True,
)
admin.set_password(getpass("Administrator password: "))
db.session.add(admin)
db.session.commit()
```

Use a unique email, username, and account number appropriate for the database. Do not expose administrator provisioning through a customer-facing route. Subsequent administrator access is managed at `/admin-login`.

## Admin panel capabilities and boundaries

- `/admin-dashboard`, `/admin-customers`, `/admin-accounts`, `/admin-transactions`, `/admin-deposits`, `/admin-withdrawals`, `/admin-transfers`, `/admin-loans`, `/admin-reports`, `/admin-notifications`, and `/admin-settings` require an active administrator account.
- Customer, account, transaction, and deposit tables are backed by the current application database; list pages support server-side filtering and pagination where available.
- Deposits are a read-only view of existing deposit transactions. This panel does not approve or create deposits.
- Loan approval or rejection records a reason and administrator audit entry. Approval does not transfer funds or change a balance.
- Completed transactions are read-only. There is no reversal workflow in the current application.
- Notifications created in the panel are saved to the administrator inbox only. Customer-facing notification delivery is not integrated.
- Administrator profile and password changes are available in settings. Two-factor authentication, role management, configurable banking preferences, backup scheduling, and session history are not implemented.

## Validation

Use the project virtual environment and a test database when exercising administrator workflows. The admin POST forms require CSRF tokens; browser clients should submit the token included in the rendered form.
