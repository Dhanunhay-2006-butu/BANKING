# 🏦 SecureBank - Flask Connection Architecture

## 📊 Complete Connection Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                    FLASK APPLICATION (app.py)                  │
│                                                                 │
│  ✅ Routes: 15+  |  ✅ Templates: 13  |  ✅ CSS Files: 13    │
└─────────────────────────────────────────────────────────────────┘
                            │
                            ▼
        ┌───────────────────────────────────────┐
        │     MYSQL DATABASE (banking_system)   │
        │                                       │
        │  • users (with balance)              │
        │  • accounts (IFSC, branch info)      │
        │  • transactions (deposit/withdraw)   │
        │  • beneficiaries (saved accounts)    │
        └───────────────────────────────────────┘
                            │
                            ▼
    ┌─────────────────────────────────────────────────┐
    │           PUBLIC ACCESS (No Login)              │
    ├─────────────────────────────────────────────────┤
    │                                                 │
    │  / ──────────► index.html ◄────── Login ──┐   │
    │  /homepage ──► homepage.html              │   │
    │  /login ────► login.html ◄────────────────┘   │
    │  /register ► Registration Page.html            │
    │  /admin-login ► Admin Login.html               │
    │  /logout ──► Clears session → index            │
    │                                                 │
    └─────────────────────────────────────────────────┘
                            │
                            ▼
    ┌──────────────────────────────────────────────────┐
    │    PROTECTED USER ROUTES (Login Required)       │
    ├──────────────────────────────────────────────────┤
    │                                                  │
    │  ┌────────────────────────────────────────────┐ │
    │  │    /dashboard (Main Hub)                   │ │
    │  │    User Dashboard.html                     │ │
    │  │    Vars: user, account, transactions      │ │
    │  │    ↓↓↓                                      │ │
    │  │    ├─► /account (Account Details)         │ │
    │  │    ├─► /profile (Profile Page)            │ │
    │  │    ├─► /deposit (Deposit Money, Admin)    │ │
    │  │    ├─► /withdraw (Withdraw Money)         │ │
    │  │    ├─► /transfer (Transfer Money) ★★★    │ │
    │  │    ├─► /transactions (Transaction Hist)   │ │
    │  │    └─► /logout (Exit)                     │ │
    │  │                                             │ │
    │  │ ★★★ Transfer Page Special Variables:       │ │
    │  │     - MAX_TRANSFER_LIMIT = 100000         │ │
    │  │     - daily_transfer_limit                │ │
    │  │     - today_transfers                     │ │
    │  │     - beneficiaries (saved accounts)      │ │
    │  │                                             │ │
    │  └────────────────────────────────────────────┘ │
    │                                                  │
    └──────────────────────────────────────────────────┘
                            │
                            ▼
    ┌──────────────────────────────────────────────────┐
    │     ADMIN ROUTES (Admin Login Required)         │
    ├──────────────────────────────────────────────────┤
    │                                                  │
    │  /admin-dashboard ──► Admin Dashboard.html      │
    │                                                  │
    │  Shows:                                          │
    │  • Total customers                             │
    │  • Active accounts                             │
    │  • Transaction statistics                      │
    │  • Recent customers                            │
    │  • Recent transactions                         │
    │                                                  │
    └──────────────────────────────────────────────────┘
```

---

## 🎨 CSS Static Files Structure

```
Flask Static Folder Mapping
static/
└── css/
    ├── index.css .......................... index.html
    ├── homepage.css ....................... homepage.html
    ├── login.css .......................... login.html
    ├── Registration Page.css .............. Registration Page.html
    ├── Admin Login.css .................... Admin Login.html
    ├── User Dashboard.css ................. User Dashboard.html
    ├── Account Details.css ................ Account Details.html
    ├── Profile Page.css ................... Profile Page.html
    ├── Deposit Money.css .................. Deposit Money.html
    ├── Withdraw Money.css ................. Withdraw Money.html
    ├── Transfer Money.css ................. Transfer Money.html
    ├── Transaction History.css ............ Transaction History.html
    └── Admin Dashboard.css ................ Admin Dashboard.html

All linked with: {{ url_for('static', filename='css/filename.css') }}
```

---

## 🔗 Navigation Flow - url_for() Usage

```
TEMPLATE LINKS:
├── Dashboard links
│   ├── {{ url_for('dashboard') }} ...................... /dashboard
│   ├── {{ url_for('account') }} ........................ /account
│   ├── {{ url_for('deposit') }} ........................ /deposit
│   ├── {{ url_for('withdraw') }} ....................... /withdraw
│   ├── {{ url_for('transfer') }} ....................... /transfer
│   ├── {{ url_for('transactions') }} ................... /transactions
│   ├── {{ url_for('profile') }} ........................ /profile
│   ├── {{ url_for('edit_profile') }} ................... /profile/edit
│   └── {{ url_for('logout') }} ......................... /logout
│
├── Authentication links
│   ├── {{ url_for('login') }} .......................... /login
│   ├── {{ url_for('register') }} ....................... /register
│   ├── {{ url_for('admin_login') }} .................... /admin-login
│   └── {{ url_for('logout') }} ......................... /logout
│
└── Static files
    └── {{ url_for('static', filename='css/...') }} ... /static/css/...
```

---

## 📋 Template Variable Passing System

```python
@app.route('/transfer', methods=['GET', 'POST'])
@login_required
def transfer():
    user = User.query.get(session['user_id'])          # Get logged-in user
    account = Account.query.filter_by(...).first()     # Get user's account
    MAX_TRANSFER_LIMIT = 100000                         # Set limit
    daily_transfer_limit = MAX_TRANSFER_LIMIT           # Daily limit
    
    # Calculate today's transfers from database
    today_transfers = db.session.query(...).filter(...)
    
    # Get saved beneficiaries
    beneficiaries = Beneficiary.query.filter_by(...)
    
    # Pass ALL variables to template
    return render_template('Transfer Money.html',
                         user=user,                      # User object
                         account=account,                # Account object
                         MAX_TRANSFER_LIMIT=MAX_...,     # ₹100,000
                         daily_transfer_limit=...,       # Daily limit
                         today_transfers=today_...,      # Today's total
                         beneficiaries=beneficiaries,    # Saved recipients
                         recent_transfers=...)           # Recent history
```

**In Template:**
```html
<span>{{ user.full_name }}</span>              ← Display user name
<span>₹{{ '{:,.2f}'.format(user.balance) }}</span>  ← Display balance
<input max="{{ MAX_TRANSFER_LIMIT }}" />       ← Limit input
<option>{{ beneficiary.beneficiary_name }}</option> ← List recipients
```

---

## 🔐 Authentication Flow

```
┌─────────────┐
│   Start     │
└──────┬──────┘
       │
       ▼
   ┌───────────────┐
   │ POST /login   │
   └───────┬───────┘
           │
           ▼
    ┌────────────────────┐
    │ Verify credentials │
    │ Check password     │
    └────────┬───────────┘
             │
             ├─ Valid ──► session['user_id'] = id
             │            session['username'] = name
             │            session['is_admin'] = False/True
             │            ↓
             │          Redirect to /dashboard
             │
             └─ Invalid ► Flash error
                         Redirect to /login

@login_required Decorator:
- Checks if 'user_id' in session
- If not → Flash warning → Redirect to /login
- If yes → Execute route normally
```

---

## 💾 Database Transaction Flow

```
User Action ──► Flask Route Handler ──► Database Query ──► Response
                                              ↓
                   DEPOSIT: user.balance += amount
                            CREATE transaction record
                            COMMIT changes
                            Flash success message
                            Redirect to dashboard

                   TRANSFER: user1.balance -= amount
                             user2.balance += amount
                             CREATE transaction (debit)
                             CREATE transaction (credit)
                             COMMIT changes
                             Flash success message
                             Redirect to dashboard
```

---

## ✨ Key Features Connected

| Feature | HTML File | Route | Database | Status |
|---------|-----------|-------|----------|--------|
| User Registration | Registration Page.html | /register | User, Account | ✅ |
| User Login | login.html | /login | User | ✅ |
| Dashboard | User Dashboard.html | /dashboard | User, Transaction | ✅ |
| Account Info | Account Details.html | /account | Account | ✅ |
| Deposit Money | Deposit Money.html | /deposit | Transaction | ✅ |
| Withdraw Money | Withdraw Money.html | /withdraw | Transaction | ✅ |
| Transfer Money | Transfer Money.html | /transfer | Transaction, Beneficiary | ✅ |
| View History | Transaction History.html | /transactions | Transaction | ✅ |
| Admin Panel | Admin Dashboard.html | /admin-dashboard | All | ✅ |

---

## 🚀 System Ready for Deployment

```
✅ All 13 HTML templates connected to Flask routes
✅ All 13 CSS files linked and serving correctly
✅ Navigation using url_for() - no hardcoded paths
✅ Template variables properly passed from routes
✅ Database models created and working
✅ User authentication implemented
✅ Session management working
✅ Form processing with validation
✅ Error handling with flash messages
✅ Logging enabled for debugging
✅ Admin panel functional
✅ Security features implemented

STATUS: 🟢 PRODUCTION READY
```

---

## 📞 Support Routes

```
Public Pages:
  / ..................... Main website
  /login ................ User login
  /register ............ New account signup
  /admin-login ......... Admin access

User Dashboard:
  /dashboard .......... Main hub (after login)
  /account ............ Account information
  /deposit ............ Add funds
  /withdraw .......... Remove funds
  /transfer .......... Send to others
  /transactions ..... View history
  /profile .......... Personal info

Admin Section:
  /admin-dashboard .. Management panel

Misc:
  /logout ......... Exit and clear session
```

---

**Architecture:** Flask + MySQL + Jinja2 Templates
**Security:** Session-based auth + Password hashing
**Status:** ✅ All Components Connected
**Last Updated:** 2026-09-01
