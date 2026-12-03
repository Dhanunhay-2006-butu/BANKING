import os
import math
import re
import csv
import io
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from flask_wtf.csrf import generate_csrf, validate_csrf
from wtforms import ValidationError
from datetime import datetime, timedelta
from functools import wraps
from types import SimpleNamespace
import random
import string
import logging
import time
from config import Config

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config.from_object(Config)
if not app.config.get('SECRET_KEY'):
    raise RuntimeError('Set SECRET_KEY in the environment before running outside development mode.')
app.config['PERMANENT_SESSION_LIFETIME'] = 3600
THEME_COOKIE_NAME = 'securebank_theme'
THEME_COOKIE_MAX_AGE = 60 * 60 * 24 * 365

# ==========================================
# DATABASE CONFIGURATION
# ==========================================

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ==========================================
# MODELS
# ==========================================

class User(db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    account_number = db.Column(db.String(20), unique=True, nullable=False)
    balance = db.Column(db.Float, default=0.0)
    is_active = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    address = db.Column(db.Text, nullable=True)
    city = db.Column(db.String(100), nullable=True)
    state = db.Column(db.String(100), nullable=True)
    pin_code = db.Column(db.String(20), nullable=True)
    country = db.Column(db.String(100), default='India')
    password_changed_at = db.Column(db.DateTime, nullable=True)
    customer_id = db.Column(db.String(50), unique=True, nullable=True)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def generate_customer_id(self):
        prefix = 'CUST'
        year = datetime.now().year
        random_num = ''.join(random.choices(string.digits, k=6))
        self.customer_id = f"{prefix}{year}{random_num}"
    
    def generate_account_number(self):
        prefix = 'SB'
        year = datetime.now().year
        random_num = ''.join(random.choices(string.digits, k=10))
        self.account_number = f"{prefix}{year}{random_num}"
        return self.account_number


class UserSettings(db.Model):
    __tablename__ = 'user_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    email_notifications = db.Column(db.Boolean, nullable=False, default=True)
    transaction_notifications = db.Column(db.Boolean, nullable=False, default=True)
    security_alerts = db.Column(db.Boolean, nullable=False, default=True)
    theme = db.Column(db.String(10), nullable=False, default='light')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


def _load_user_theme(user_id):
    try:
        preferences = UserSettings.query.filter_by(user_id=user_id).first()
        if preferences and preferences.theme in {'light', 'dark'}:
            return preferences.theme
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to load theme preference for user id %s', user_id)
    return 'light'


class Account(db.Model):
    __tablename__ = 'accounts'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    account_number = db.Column(db.String(20), unique=True, nullable=False)
    account_type = db.Column(db.String(50), default='Savings')
    ifsc_code = db.Column(db.String(20), default='SBIN0001234')
    branch_name = db.Column(db.String(100), default='SecureBank Main Branch')
    branch_code = db.Column(db.String(20), default='SB001')
    currency = db.Column(db.String(50), default='Indian Rupee (₹)')
    status = db.Column(db.String(20), default='Active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='account_details')
    
    def generate_account_number(self):
        prefix = 'SB'
        year = datetime.now().year
        random_num = ''.join(random.choices(string.digits, k=10))
        self.account_number = f"{prefix}{year}{random_num}"
        return self.account_number
    
    def generate_ifsc(self):
        self.ifsc_code = f"SBIN{''.join(random.choices(string.digits + string.ascii_uppercase, k=6))}"


def resolve_recipient_by_account_number(account_number):
    """Resolve a recipient by either the user account number or the account record number."""
    if not account_number:
        return None

    recipient_user = User.query.filter_by(account_number=account_number).first()
    if recipient_user:
        return recipient_user

    account = Account.query.filter_by(account_number=account_number).first()
    if account and account.user:
        return account.user

    return None


class Transaction(db.Model):
    __tablename__ = 'transactions'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    transaction_reference = db.Column(db.String(50), unique=True, nullable=False)
    transaction_type = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200))
    recipient_account = db.Column(db.String(20))
    recipient_name = db.Column(db.String(100))
    balance_after = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), default='completed')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='transactions')
    
    def generate_reference(self):
        prefix = 'TXN'
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        random_num = ''.join(random.choices(string.digits, k=6))
        self.transaction_reference = f"{prefix}{timestamp}{random_num}"


class Beneficiary(db.Model):
    __tablename__ = 'beneficiaries'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    beneficiary_name = db.Column(db.String(100), nullable=False)
    account_number = db.Column(db.String(20), nullable=False)
    bank_name = db.Column(db.String(100), nullable=False)
    ifsc_code = db.Column(db.String(20), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='beneficiaries')


class AdminNotification(db.Model):
    __tablename__ = 'admin_notifications'

    notification_id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, nullable=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(50), default='System', nullable=False)
    priority = db.Column(db.String(20), default='Normal', nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class AdminAuditLog(db.Model):
    __tablename__ = 'admin_audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    target_type = db.Column(db.String(50), nullable=False)
    target_id = db.Column(db.String(80), nullable=True)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class ArchivedAdminNotification(db.Model):
    __tablename__ = 'archived_admin_notifications'

    notification_id = db.Column(
        db.Integer,
        db.ForeignKey('admin_notifications.notification_id'),
        primary_key=True
    )
    archived_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    archived_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)



class Loan(db.Model):
    __tablename__ = 'loans'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    loan_reference = db.Column(db.String(50), unique=True, nullable=False)
    loan_type = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    interest_rate = db.Column(db.Float, nullable=False, default=10.5)
    tenure_months = db.Column(db.Integer, nullable=False)
    monthly_installment = db.Column(db.Float, nullable=False)
    purpose = db.Column(db.String(255), nullable=True)
    annual_income = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(30), default='Pending') # Pending, Approved, Rejected, Active, Closed
    admin_remarks = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    approved_at = db.Column(db.DateTime, nullable=True)
    
    user = db.relationship('User', backref='loans')
    
    @staticmethod
    def generate_reference():
        prefix = 'LN'
        timestamp = datetime.now().strftime('%Y%m%d%H%M')
        random_num = ''.join(random.choices(string.digits, k=4))
        return f"{prefix}{timestamp}{random_num}"


class Card(db.Model):
    __tablename__ = 'cards'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True)
    card_number = db.Column(db.String(25), unique=True, nullable=False)
    card_holder_name = db.Column(db.String(100), nullable=False)
    card_type = db.Column(db.String(30), default='Debit') # Debit, Credit
    card_network = db.Column(db.String(30), default='Visa') # Visa, Mastercard, RuPay
    expiry_month = db.Column(db.Integer, nullable=False)
    expiry_year = db.Column(db.Integer, nullable=False)
    cvv = db.Column(db.String(4), nullable=False)
    pin = db.Column(db.String(10), default='1234')
    daily_limit = db.Column(db.Float, default=50000.0)
    status = db.Column(db.String(20), default='Active') # Active, Blocked, Inactive
    is_international = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='cards')
    account = db.relationship('Account', backref='cards')
    
    @staticmethod
    def generate_card_number():
        prefix = random.choice(['4532', '5241', '6011', '6521'])
        p2 = ''.join(random.choices(string.digits, k=4))
        p3 = ''.join(random.choices(string.digits, k=4))
        p4 = ''.join(random.choices(string.digits, k=4))
        return f"{prefix} {p2} {p3} {p4}"
    
    @staticmethod
    def generate_cvv():
        return ''.join(random.choices(string.digits, k=3))


class SupportTicket(db.Model):
    __tablename__ = 'support_tickets'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    ticket_reference = db.Column(db.String(50), unique=True, nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(50), default='General') # Account, Transaction, Cards, Loan, Security, General
    priority = db.Column(db.String(20), default='Medium') # Low, Medium, High, Urgent
    status = db.Column(db.String(30), default='Open') # Open, In Progress, Resolved, Closed
    message = db.Column(db.Text, nullable=False)
    admin_reply = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    user = db.relationship('User', backref='support_tickets')
    
    @staticmethod
    def generate_reference():
        prefix = 'TCK'
        timestamp = datetime.now().strftime('%Y%m%d%H%M')
        random_num = ''.join(random.choices(string.digits, k=4))
        return f"{prefix}{timestamp}{random_num}"


# ==========================================
# DECORATORS
# ==========================================

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first to access this page.', 'warning')
            return redirect(url_for('login'))
        
        user = User.query.get(session['user_id'])
        if not user or not user.is_active:
            session.clear()
            flash('Your account is no longer active. Please login again.', 'warning')
            return redirect(url_for('login'))
        
        return f(*args, **kwargs)
    return decorated_function


def _has_recent_password_confirmation():
    verified_at = session.get('password_verified_at')
    if isinstance(verified_at, (int, float)):
        verification_age = time.time() - verified_at
        if 0 <= verification_age < 300:
            return True

    session.pop('password_verified_at', None)
    return False


def password_confirmation_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('is_admin'):
            return f(*args, **kwargs)

        if _has_recent_password_confirmation():
            return f(*args, **kwargs)

        flash('Please confirm your password to view account information.', 'info')
        return redirect(url_for('confirm_password', next=request.endpoint))

    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first.', 'warning')
            return redirect(url_for('admin_login'))
        
        user = User.query.get(session['user_id'])
        if not user or not user.is_active:
            session.clear()
            flash('Your account is no longer active. Please login again.', 'warning')
            return redirect(url_for('admin_login'))
        if not user.is_admin:
            flash('Admin access required.', 'danger')
            return redirect(url_for('dashboard'))
        
        return f(*args, **kwargs)
    return decorated_function


def _record_admin_action(action, target_type, target_id=None, details=None):
    audit_entry = AdminAuditLog(
        admin_id=session['user_id'],
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=details,
        ip_address=request.remote_addr
    )
    db.session.add(audit_entry)


@app.before_request
def protect_admin_forms():
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    if not (request.path.startswith('/admin') or request.path == '/admin-login'):
        return None
    token = request.form.get('csrf_token') or request.headers.get('X-CSRFToken')
    try:
        validate_csrf(token)
    except ValidationError:
        return 'The form has expired or is invalid. Refresh the page and try again.', 400
    return None


# ==========================================
# CONTEXT PROCESSOR
# ==========================================

@app.context_processor
def utility_processor():
    def format_currency(amount):
        return f"₹{amount:,.2f}"

    theme = 'light'
    user_id = session.get('user_id')
    if user_id:
        theme = _load_user_theme(user_id)
        session['theme'] = theme
    else:
        cookie_theme = request.cookies.get(THEME_COOKIE_NAME)
        if cookie_theme in {'light', 'dark'}:
            theme = cookie_theme
    
    return dict(
        format_currency=format_currency,
        now=datetime.now(),
        current_theme=theme,
        csrf_token=generate_csrf()
    )


@app.after_request
def persist_theme_cookie(response):
    theme = session.get('theme')
    if theme in {'light', 'dark'}:
        response.set_cookie(
            THEME_COOKIE_NAME,
            theme,
            max_age=THEME_COOKIE_MAX_AGE,
            httponly=True,
            secure=app.config.get('SESSION_COOKIE_SECURE', False),
            samesite='Lax'
        )
    return response


# ==========================================
# PUBLIC ROUTES
# ==========================================

@app.route('/')
def index():
    """Home page"""
    total_customers = User.query.filter_by(is_admin=False).count()
    total_transactions = Transaction.query.count()
    return render_template('index.html', 
                         total_customers=total_customers,
                         total_transactions=total_transactions)


@app.route('/homepage')
def homepage():
    """Alternative home page"""
    total_customers = User.query.filter_by(is_admin=False).count()
    total_transactions = Transaction.query.count()
    return render_template('homepage.html',
                         total_customers=total_customers,
                         total_transactions=total_transactions)


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page"""
    if 'user_id' in session:
        user = User.query.get(session['user_id'])
        if user and user.is_admin:
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username_or_email = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''

        if not username_or_email or not password:
            flash('Please enter both username/email and password.', 'danger')
            return render_template('login.html')

        user = User.query.filter(
            (User.username == username_or_email) | (User.email == username_or_email)
        ).first()

        if user and user.check_password(password):
            if not user.is_active:
                flash('Your account is inactive. Please contact support.', 'danger')
                return render_template('login.html')
            
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            session.clear()
            session['user_id'] = user.id
            session['username'] = user.username
            session['full_name'] = user.full_name
            session['account_number'] = user.account_number
            session['is_admin'] = user.is_admin
            session['theme'] = _load_user_theme(user.id)
            
            flash(f'Welcome back, {user.full_name}!', 'success')
            
            if user.is_admin:
                return redirect(url_for('admin_dashboard'))
            else:
                return redirect(url_for('dashboard'))
        else:
            flash('Invalid username/email or password.', 'danger')

    return render_template('login.html')


@app.route('/confirm-password', methods=['GET', 'POST'])
@login_required
def confirm_password():
    """Re-authenticate before displaying sensitive account information."""
    allowed_destinations = {
        'dashboard',
        'account',
        'deposit',
        'withdraw',
        'transfer',
        'transfer_confirmation',
        'transactions',
        'statements',
    }
    next_endpoint = request.values.get('next', 'dashboard')
    if next_endpoint not in allowed_destinations:
        next_endpoint = 'dashboard'

    if request.method == 'POST':
        try:
            validate_csrf(request.form.get('csrf_token'))
        except ValidationError:
            return 'The form has expired or is invalid. Refresh the page and try again.', 400

        user = User.query.get(session['user_id'])
        if not user or not user.check_password(request.form.get('password') or ''):
            flash('Incorrect password. Please try again.', 'danger')
            return render_template('Password Confirmation.html', next_endpoint=next_endpoint)

        session['password_verified_at'] = time.time()
        return redirect(url_for(next_endpoint))

    return render_template('Password Confirmation.html', next_endpoint=next_endpoint)


@app.route('/register', methods=['GET', 'POST'])
def register():
    """Registration page"""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        confirm_password = request.form.get('confirm_password') or ''
        full_name = (request.form.get('full_name') or '').strip()
        phone = (request.form.get('phone') or '').strip()

        if not all([username, email, password, confirm_password, full_name]):
            flash('Please fill in all required fields.', 'danger')
            return render_template('Registration Page.html')
        
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('Registration Page.html')
        
        if len(password) < 8:
            flash('Password must be at least 8 characters long.', 'danger')
            return render_template('Registration Page.html')
        
        if not any(char.isdigit() for char in password):
            flash('Password must contain at least one number.', 'danger')
            return render_template('Registration Page.html')
        
        if not any(char.isupper() for char in password):
            flash('Password must contain at least one uppercase letter.', 'danger')
            return render_template('Registration Page.html')
        
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('Username already exists.', 'danger')
            return render_template('Registration Page.html')
        
        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            flash('Email already registered.', 'danger')
            return render_template('Registration Page.html')
        
        new_user = User(
            username=username,
            email=email,
            full_name=full_name,
            phone=phone,
            balance=0.0,
            is_active=True,
            is_admin=False,
            created_at=datetime.utcnow()
        )
        new_user.set_password(password)
        new_user.generate_customer_id()
        account_number = new_user.generate_account_number()
        
        try:
            db.session.add(new_user)
            db.session.flush()
            
            account = Account(
                user_id=new_user.id,
                account_number=account_number,
                account_type='Savings',
                status='Active',
                created_at=datetime.utcnow()
            )
            account.generate_ifsc()
            
            db.session.add(account)
            db.session.commit()
            
            logger.info(f"✅ User registered: {username}")
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
            
        except IntegrityError as e:
            db.session.rollback()
            logger.error(f"❌ Database IntegrityError: {str(e)}")
            flash('Registration failed. Please try again.', 'danger')
            return render_template('Registration Page.html')
        except OperationalError as e:
            db.session.rollback()
            logger.error(f"❌ Database Connection Error: {str(e)}")
            flash('Database connection error. Check if MySQL is running.', 'danger')
            return render_template('Registration Page.html')
        except Exception as e:
            db.session.rollback()
            logger.error(f"❌ Unexpected error: {str(e)}")
            flash(f'An error occurred: {str(e)}', 'danger')
            return render_template('Registration Page.html')
    
    return render_template('Registration Page.html')


@app.route('/admin-login', methods=['GET', 'POST'])
def admin_login():
    """Admin login page"""
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))
    
    if request.method == 'POST':
        email = (request.form.get('admin-email') or '').strip()
        password = request.form.get('admin-password') or ''

        admin_user = User.query.filter_by(email=email, is_admin=True, is_active=True).first()
        if admin_user and admin_user.check_password(password):
            session.clear()
            session['user_id'] = admin_user.id
            session['is_admin'] = True
            session['admin_name'] = admin_user.full_name
            session['theme'] = _load_user_theme(admin_user.id)
            session.permanent = True
            admin_user.last_login = datetime.utcnow()
            db.session.commit()
            flash('Admin login successful!', 'success')
            return redirect(url_for('admin_dashboard'))
        flash('Invalid admin credentials.', 'danger')
    
    return render_template('Admin Login.html')


@app.route('/logout')
def logout():
    """Logout"""
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('index'))


@app.route('/admin-logout', methods=['GET', 'POST'])
@admin_required
def admin_logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('admin_login'))


# ==========================================
# USER PROTECTED ROUTES
# ==========================================

@app.route('/dashboard')
@login_required
def dashboard():
    """User Dashboard"""
    user = User.query.get(session['user_id'])
    if not user:
        session.clear()
        flash('Your session is invalid. Please login again.', 'warning')
        return redirect(url_for('login'))

    if user.is_admin:
        return redirect(url_for('admin_dashboard'))

    account = Account.query.filter_by(user_id=user.id).first()
    
    transactions = Transaction.query.filter_by(user_id=user.id).order_by(
        Transaction.created_at.desc()
    ).limit(5).all()
    
    total_deposits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'deposit',
        Transaction.status == 'completed'
    ).scalar() or 0
    
    total_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'withdraw',
        Transaction.status == 'completed'
    ).scalar() or 0
    
    total_transfers = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'transfer',
        Transaction.status == 'completed'
    ).scalar() or 0
    
    MAX_TRANSFER_LIMIT = 100000

    return render_template(
        'User Dashboard.html',
        user=user,
        account=account,
        transactions=transactions,
        total_deposits=total_deposits,
        total_withdrawals=total_withdrawals,
        total_transfers=total_transfers,
        MAX_TRANSFER_LIMIT=MAX_TRANSFER_LIMIT,
        balance_unlocked=user.is_admin or _has_recent_password_confirmation()
    )


@app.route('/account')
@login_required
@password_confirmation_required
def account():
    """Account details page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    
    total_deposits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'deposit'
    ).scalar() or 0
    
    total_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'withdraw'
    ).scalar() or 0
    
    return render_template('Account Details.html',
                         user=user,
                         account=account,
                         total_deposits=total_deposits,
                         total_withdrawals=total_withdrawals)


@app.route('/profile')
@login_required
def profile():
    """Profile page - Shows user profile information"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    
    if not account:
        # Create account if missing (for safety)
        account = Account(
            user_id=user.id,
            account_number=user.account_number,
            account_type='Savings',
            status='Active',
            created_at=datetime.utcnow()
        )
        account.generate_ifsc()
        db.session.add(account)
        db.session.commit()
    
    return render_template('Profile Page.html', user=user, account=account)


@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    """Edit profile page"""
    user = User.query.get(session['user_id'])

    if request.method == 'POST':
        full_name = (request.form.get('full_name') or '').strip()
        email = (request.form.get('email') or '').strip().lower()
        phone = (request.form.get('phone') or '').strip()

        if not full_name or not email or not phone:
            flash('Full name, email, and phone number are required.', 'danger')
            return render_template('Profile Edit.html', user=user)

        existing_user = User.query.filter(
            User.email == email,
            User.id != user.id
        ).first()
        if existing_user:
            flash('That email address is already registered.', 'danger')
            return render_template('Profile Edit.html', user=user)

        user.full_name = full_name
        user.email = email
        user.phone = phone
        
        if request.form.get('date_of_birth'):
            try:
                user.date_of_birth = datetime.strptime(request.form['date_of_birth'], '%Y-%m-%d').date()
            except ValueError:
                pass
        
        user.gender = (request.form.get('gender') or '').strip() or None
        user.address = (request.form.get('address') or '').strip() or None
        user.city = (request.form.get('city') or '').strip() or None
        user.state = (request.form.get('state') or '').strip() or None
        user.pin_code = (request.form.get('pin_code') or '').strip() or None
        user.country = (request.form.get('country') or '').strip() or 'India'

        try:
            db.session.commit()
            session['full_name'] = user.full_name
            flash('Profile updated successfully.', 'success')
            return redirect(url_for('profile'))
        except IntegrityError:
            db.session.rollback()
            flash('Unable to update your profile. Please check your details.', 'danger')

    return render_template('Profile Edit.html', user=user)


@app.route('/deposit', methods=['GET', 'POST'])
@login_required
@password_confirmation_required
def deposit():
    """Deposit money page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    MAX_TRANSFER_LIMIT = 100000
    target_user = user
    target_account = account

    if user.is_admin:
        return redirect(url_for('admin_deposits'))
    if not account or account.status != 'Active':
        flash('An active account is required to make a deposit.', 'warning')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        try:
            amount = float(request.form.get('deposit-amount') or 0)
            if amount <= 0:
                flash('Please enter a valid amount.', 'danger')
                return render_template('Deposit Money.html', user=user, account=target_account)

            target_account_number = (request.form.get('target-account') or '').strip()
            if target_account_number:
                target_user = resolve_recipient_by_account_number(target_account_number)
                if not target_user:
                    flash('Customer account not found.', 'danger')
                    return render_template('Deposit Money.html', user=user, account=target_account)
                target_account = Account.query.filter_by(user_id=target_user.id).first()
                if not target_account or target_account.status != 'Active' or not target_user.is_active:
                    flash('This customer does not have an active account.', 'danger')
                    return render_template('Deposit Money.html', user=user, account=target_account)

            description = (request.form.get('deposit-desc') or 'Deposit').strip()
            method = request.form.get('method', 'bank')

            target_user.balance += amount

            transaction = Transaction(
                user_id=target_user.id,
                transaction_type='deposit',
                amount=amount,
                description=f"{description} - {method}",
                balance_after=target_user.balance,
                status='completed'
            )
            transaction.generate_reference()

            db.session.add(transaction)
            db.session.commit()

            logger.info(f"✅ Deposit successful for user {target_user.id}: ₹{amount}")
            flash(f'Deposited ₹{amount:,.2f} successfully to {target_user.full_name}.', 'success')
            return redirect(url_for('admin_dashboard'))

        except ValueError:
            flash('Please enter a valid amount.', 'danger')
        except Exception as e:
            db.session.rollback()
            logger.error(f"❌ Error during deposit: {str(e)}")
            flash(f'Error: {str(e)}', 'danger')

    recent_deposits = Transaction.query.filter_by(
        user_id=user.id,
        transaction_type='deposit'
    ).order_by(Transaction.created_at.desc()).limit(5).all()

    return render_template('Deposit Money.html',
                         user=user,
                         account=target_account,
                         recent_deposits=recent_deposits,
                         MAX_TRANSFER_LIMIT=MAX_TRANSFER_LIMIT)


@app.route('/withdraw', methods=['GET', 'POST'])
@login_required
@password_confirmation_required
def withdraw():
    """Withdraw money page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    MAX_TRANSFER_LIMIT = 100000

    if user.is_admin:
        return redirect(url_for('admin_dashboard'))
    if not account or account.status != 'Active':
        flash('An active account is required to make a withdrawal.', 'warning')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        try:
            amount = float(request.form.get('withdraw-amount') or 0)
            if amount <= 0:
                flash('Please enter a valid amount.', 'danger')
                return render_template('Withdraw Money.html', user=user, account=account)
            
            if user.balance < amount:
                flash('Insufficient balance.', 'danger')
                return render_template('Withdraw Money.html', user=user, account=account)
            
            description = (request.form.get('withdraw-desc') or 'Withdrawal').strip()
            method = request.form.get('method', 'bank')
            destination = request.form.get('dest-account') or ''
            
            user.balance -= amount
            
            transaction = Transaction(
                user_id=user.id,
                transaction_type='withdraw',
                amount=amount,
                description=f"{description} - {method}",
                recipient_account=destination,
                balance_after=user.balance,
                status='completed'
            )
            transaction.generate_reference()
            
            db.session.add(transaction)
            db.session.commit()
            
            flash(f'Withdrawn ₹{amount:,.2f} successfully!', 'success')
            return redirect(url_for('dashboard'))
            
        except ValueError:
            flash('Please enter a valid amount.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    recent_withdrawals = Transaction.query.filter_by(
        user_id=user.id,
        transaction_type='withdraw'
    ).order_by(Transaction.created_at.desc()).limit(5).all()
    
    daily_limit = 50000.0
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'withdraw',
        Transaction.created_at >= today_start
    ).scalar() or 0.0
    return render_template('Withdraw Money.html',
                         user=user,
                         account=account,
                         recent_withdrawals=recent_withdrawals,
                         MAX_TRANSFER_LIMIT=MAX_TRANSFER_LIMIT,
                         daily_limit=daily_limit,
                         today_withdrawals=today_withdrawals)


@app.route('/transfer', methods=['GET', 'POST'])
@login_required
@password_confirmation_required
def transfer():
    """Transfer money page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    MAX_TRANSFER_LIMIT = 100000

    if user.is_admin:
        return redirect(url_for('admin_dashboard'))
    if not account or account.status != 'Active':
        flash('An active account is required to make a transfer.', 'warning')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        try:
            validate_csrf(request.form.get('csrf_token'))
        except ValidationError:
            return 'The form has expired or is invalid. Refresh the page and try again.', 400

        if not user.check_password(request.form.get('password') or ''):
            flash('Incorrect password. The transfer was not made.', 'danger')
            return redirect(url_for('transfer'))

        try:
            recipient_account = (request.form.get('recipient-account') or '').strip()
            entered_recipient_name = (request.form.get('recipient-name') or '').strip()
            amount = float(request.form.get('transfer-amount') or 0)
            description = (request.form.get('transfer-desc') or 'Money Transfer').strip()
            
            if amount <= 0:
                flash('Please enter a valid amount.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)
            
            if user.balance < amount:
                flash('Insufficient balance.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)
            
            recipient = resolve_recipient_by_account_number(recipient_account)
            
            if not recipient:
                flash('Recipient account not found in this bank.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)

            recipient_account_record = Account.query.filter_by(
                user_id=recipient.id,
                account_number=recipient_account
            ).first()
            if not recipient_account_record:
                recipient_account_record = Account.query.filter_by(user_id=recipient.id).first()
            if (
                not recipient.is_active
                or not recipient_account_record
                or recipient_account_record.status != 'Active'
            ):
                flash('The recipient account is not active for transfers.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)
            
            if entered_recipient_name and recipient.full_name.lower() != entered_recipient_name.lower():
                flash('Recipient name does not match this bank account.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)
            
            if recipient.id == user.id:
                flash('Cannot transfer to your own account.', 'danger')
                return render_template('Transfer Money.html', user=user, account=account)
            
            user.balance -= amount
            recipient.balance += amount
            
            debit_trans = Transaction(
                user_id=user.id,
                transaction_type='transfer',
                amount=amount,
                description=f"Transfer to {recipient.account_number} - {description}",
                recipient_account=recipient.account_number,
                recipient_name=recipient.full_name,
                balance_after=user.balance,
                status='completed'
            )
            debit_trans.generate_reference()

            credit_trans = Transaction(
                user_id=recipient.id,
                transaction_type='transfer',
                amount=amount,
                description=f"Transfer from {user.account_number} - {description}",
                recipient_account=user.account_number,
                recipient_name=user.full_name,
                balance_after=recipient.balance,
                status='completed'
            )
            credit_trans.generate_reference()
            
            db.session.add(debit_trans)
            db.session.add(credit_trans)
            db.session.commit()
            
            flash(f'Transferred ₹{amount:,.2f} to {recipient.full_name} successfully!', 'success')
            return redirect(url_for('transfer_confirmation', transaction_reference=debit_trans.transaction_reference))
            
        except ValueError:
            flash('Please enter a valid amount.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    recent_transfers = Transaction.query.filter_by(
        user_id=user.id,
        transaction_type='transfer'
    ).order_by(Transaction.created_at.desc()).limit(5).all()
    
    return render_template('Transfer Money.html',
                         user=user,
                         account=account,
                         recent_transfers=recent_transfers,
                         MAX_TRANSFER_LIMIT=MAX_TRANSFER_LIMIT)


@app.route('/transfer-confirmation')
@app.route('/transfer-confirmation/<transaction_reference>')
@login_required
@password_confirmation_required
def transfer_confirmation(transaction_reference=None):
    """Transfer confirmation page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()

    if transaction_reference:
        transaction = Transaction.query.filter_by(
            user_id=user.id,
            transaction_reference=transaction_reference,
            transaction_type='transfer'
        ).order_by(Transaction.created_at.desc()).first()
    else:
        transaction = Transaction.query.filter_by(
            user_id=user.id,
            transaction_type='transfer'
        ).order_by(Transaction.created_at.desc()).first()

    if not transaction:
        flash('No transfer transaction found.', 'warning')
        return redirect(url_for('transactions'))

    confirmation = SimpleNamespace(
        transaction_reference=transaction.transaction_reference,
        amount=transaction.amount,
        sender_name=user.full_name,
        recipient_name=transaction.recipient_name or 'Recipient',
        recipient_account=transaction.recipient_account or 'N/A',
        transfer_type='Money Transfer',
        description=transaction.description or 'Transfer',
        timestamp=transaction.created_at.strftime('%d %b %Y, %I:%M %p') if transaction.created_at else '',
        sender_balance=user.balance,
    )

    return render_template('Transfer Confirmation Page.html',
                         user=user,
                         account=account,
                         transaction=confirmation)


@app.route('/transactions')
@login_required
@password_confirmation_required
def transactions():
    """Transaction history page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()
    
    all_transactions = Transaction.query.filter_by(user_id=user.id).order_by(
        Transaction.created_at.desc()
    ).all()
    
    total_deposits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'deposit'
    ).scalar() or 0
    
    total_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'withdraw'
    ).scalar() or 0
    
    total_transfers = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.transaction_type == 'transfer'
    ).scalar() or 0
    
    return render_template('Transaction History.html',
                         user=user,
                         account=account,
                         transactions=all_transactions,
                         total_deposits=total_deposits,
                         total_withdrawals=total_withdrawals,
                         total_transfers=total_transfers)


# ==========================================
# ADMIN ROUTES
# ==========================================

@app.route('/admin-dashboard')
@admin_required
def admin_dashboard():
    """Admin dashboard page"""
    admin_user = User.query.get(session['user_id'])
    
    customers_query = User.query.filter_by(is_admin=False)
    total_customers = customers_query.count()
    active_customers = customers_query.filter_by(is_active=True).count()
    total_accounts = Account.query.join(User).filter(User.is_admin.is_(False)).count()
    active_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Active'
    ).count()
    pending_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Pending'
    ).count()
    suspended_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Inactive'
    ).count()
    blocked_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Blocked'
    ).count()
    closed_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Closed'
    ).count()
    pending_loan_applications = Loan.query.filter_by(status='Pending').count()
    customer_ids = db.session.query(User.id).filter(User.is_admin.is_(False))
    
    total_deposits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'deposit',
        db.func.lower(Transaction.status) == 'completed'
    ).scalar() or 0
    
    total_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'withdraw',
        db.func.lower(Transaction.status) == 'completed'
    ).scalar() or 0
    
    total_transfers = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'transfer',
        db.func.lower(Transaction.status) == 'completed'
    ).scalar() or 0
    
    today_transactions = Transaction.query.filter(
        Transaction.user_id.in_(customer_ids),
        db.func.date(Transaction.created_at) == datetime.utcnow().date()
    ).count()
    
    today = datetime.utcnow()
    first_day_of_month = datetime(today.year, today.month, 1, 0, 0, 0)
    new_customers_this_month = User.query.filter(
        User.created_at >= first_day_of_month,
        User.is_admin.is_(False)
    ).count()
    total_transactions = Transaction.query.filter(
        Transaction.user_id.in_(customer_ids)
    ).count()
    month_deposits = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'deposit',
        db.func.lower(Transaction.status) == 'completed',
        Transaction.created_at >= first_day_of_month
    ).scalar() or 0
    month_withdrawals = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'withdraw',
        db.func.lower(Transaction.status) == 'completed',
        Transaction.created_at >= first_day_of_month
    ).scalar() or 0
    month_transfers = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id.in_(customer_ids),
        Transaction.transaction_type == 'transfer',
        db.func.lower(Transaction.status) == 'completed',
        Transaction.created_at >= first_day_of_month
    ).scalar() or 0
    
    recent_transactions = Transaction.query.join(User).filter(
        User.is_admin.is_(False)
    ).order_by(Transaction.created_at.desc()).limit(5).all()

    recent_admin_transactions = []
    for txn in recent_transactions:
        user = User.query.get(txn.user_id)
        if not user or user.is_admin:
            continue
        txn.customer_name = user.full_name if user else 'Unknown'
        recent_admin_transactions.append(txn)

    recent_admin_customers = User.query.filter_by(is_admin=False).order_by(
        User.created_at.desc()
    ).limit(5).all()
    
    for customer in recent_admin_customers:
        account = Account.query.filter_by(user_id=customer.id).first()
        if account:
            customer.customer_id = customer.customer_id or 'N/A'
            customer.account_type = account.account_type
            customer.status = account.status
        else:
            customer.customer_id = customer.customer_id or 'N/A'
            customer.account_type = 'N/A'
            customer.status = 'Inactive'
    
    return render_template('Admin Dashboard.html',
                         admin_user=admin_user,
                         total_customers=total_customers,
                         active_customers=active_customers,
                         total_accounts=total_accounts,
                         active_accounts=active_accounts,
                         pending_loan_applications=pending_loan_applications,
                         pending_accounts=pending_accounts,
                         suspended_accounts=suspended_accounts,
                         blocked_accounts=blocked_accounts,
                         closed_accounts=closed_accounts,
                         total_transactions=total_transactions,
                         month_deposits=month_deposits,
                         month_withdrawals=month_withdrawals,
                         month_transfers=month_transfers,
                         total_deposits=total_deposits,
                         total_withdrawals=total_withdrawals,
                         total_transfers=total_transfers,
                         today_transactions=today_transactions,
                         new_customers_this_month=new_customers_this_month,
                         customer_trend=12,
                         account_trend=8,
                         deposit_trend=15,
                         withdrawal_trend=10,
                         transfer_trend=18,
                         transaction_trend=22,
                         recent_admin_transactions=recent_admin_transactions,
                         recent_admin_customers=recent_admin_customers,
                         now=datetime.now())


@app.route('/admin-accounts')
@admin_required
def admin_accounts():
    """Admin account management page"""
    search = (request.args.get('q') or '').strip()
    account_type_filter = (request.args.get('account_type') or '').strip()
    status_filter = (request.args.get('status') or '').strip()
    from_date = request.args.get('from_date')
    to_date = request.args.get('to_date')
    accounts_query = Account.query.join(User).filter(User.is_admin.is_(False))
    if search:
        pattern = f'%{search}%'
        accounts_query = accounts_query.filter(db.or_(
            Account.account_number.ilike(pattern),
            User.full_name.ilike(pattern),
            User.customer_id.ilike(pattern),
            User.email.ilike(pattern)
        ))
    if account_type_filter in {'Savings', 'Current'}:
        accounts_query = accounts_query.filter(Account.account_type == account_type_filter)
    if status_filter:
        accounts_query = accounts_query.filter(Account.status.ilike(status_filter))
    try:
        if from_date:
            accounts_query = accounts_query.filter(
                Account.created_at >= datetime.strptime(from_date, '%Y-%m-%d')
            )
        if to_date:
            accounts_query = accounts_query.filter(
                Account.created_at < datetime.strptime(to_date, '%Y-%m-%d') + timedelta(days=1)
            )
    except ValueError:
        flash('Enter valid account date filters.', 'danger')
        return redirect(url_for('admin_accounts'))

    total_filtered = accounts_query.count()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 25
    page_count = max(1, math.ceil(total_filtered / per_page))
    page = min(page, page_count)
    all_accounts = accounts_query.order_by(Account.created_at.desc()).offset(
        (page - 1) * per_page
    ).limit(per_page).all()

    transaction_totals = {}
    aggregate_rows = db.session.query(
        Transaction.user_id,
        Transaction.transaction_type,
        db.func.sum(Transaction.amount)
    ).group_by(Transaction.user_id, Transaction.transaction_type).all()
    for user_id, transaction_type, amount in aggregate_rows:
        transaction_totals.setdefault(user_id, {})[transaction_type] = amount or 0

    accounts_data = []
    for acc in all_accounts:
        user = acc.user
        user_totals = transaction_totals.get(acc.user_id, {})
        accounts_data.append(SimpleNamespace(
            account_id=acc.id,
            account_number=f"****{acc.account_number[-4:]}",
            masked_account_number=f"****{acc.account_number[-4:]}",
            customer_name=user.full_name if user else 'Unknown',
            account_type=acc.account_type,
            balance=user.balance if user else 0,
            ifsc_code=acc.ifsc_code,
            branch_name=acc.branch_name,
            branch_code=acc.branch_code,
            created_at=acc.created_at.strftime('%d %b %Y') if acc.created_at else 'N/A',
            status=acc.status,
            customer_id=user.customer_id if user else 'N/A',
            email=user.email if user else 'N/A',
            phone=user.phone if user else 'N/A',
            total_deposits=user_totals.get('deposit', 0),
            total_withdrawals=user_totals.get('withdraw', 0),
            total_transfers=user_totals.get('transfer', 0)
        ))

    total_accounts = Account.query.join(User).filter(User.is_admin.is_(False)).count()
    active_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Active'
    ).count()
    inactive_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Inactive'
    ).count()
    pending_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.status == 'Pending'
    ).count()
    savings_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.account_type == 'Savings'
    ).count()
    current_accounts = Account.query.join(User).filter(
        User.is_admin.is_(False), Account.account_type == 'Current'
    ).count()
    other_accounts = total_accounts - savings_accounts - current_accounts
    
    selected_id = request.args.get('selected', type=int)
    selected_account = next(
        (account for account in accounts_data if account.account_id == selected_id),
        accounts_data[0] if accounts_data else None
    )
    selected_record = Account.query.get(selected_account.account_id) if selected_account else None
    account_activities = []
    account_transactions = []
    if selected_record:
        recent = Transaction.query.filter_by(user_id=selected_record.user_id).order_by(
            Transaction.created_at.desc()
        ).limit(5).all()
        account_activities = [
            SimpleNamespace(
                title=txn.transaction_type.title(),
                description=txn.description or txn.transaction_reference,
                created_at=txn.created_at.strftime('%d %b %Y') if txn.created_at else 'N/A'
            )
            for txn in recent
        ]
        account_transactions = [
            SimpleNamespace(
                transaction_reference=txn.transaction_reference,
                transaction_type=txn.transaction_type.title(),
                amount=txn.amount,
                transaction_date=txn.created_at.strftime('%d %b %Y') if txn.created_at else 'N/A',
                status=(txn.status or 'Pending').title()
            )
            for txn in recent
        ]
    selected_account_details = selected_account or SimpleNamespace(
        account_id='N/A',
        account_number='N/A',
        customer_name='N/A',
        account_type='N/A',
        balance='N/A',
        ifsc_code='N/A',
        branch_name='N/A',
        branch_code='N/A',
        created_at='N/A',
        status='N/A',
        customer_id='N/A',
        email='N/A',
        phone='N/A',
        total_deposits=0,
        total_withdrawals=0,
        total_transfers=0
    )

    return render_template('Account Management.html',
                         accounts=accounts_data,
                         total_accounts=total_accounts,
                         active_accounts=active_accounts,
                         inactive_accounts=inactive_accounts,
                         pending_accounts=pending_accounts,
                         savings_accounts=savings_accounts,
                         current_accounts=current_accounts,
                         other_accounts=other_accounts,
                         selected_account=selected_account_details,
                         has_selected_account=selected_account is not None,
                         account_activities=account_activities,
                         account_transactions=account_transactions,
                         customers=User.query.filter_by(is_admin=False).order_by(User.full_name).all(),
                         search=search,
                         account_type_filter=account_type_filter,
                         status_filter=status_filter,
                         from_date=from_date or '',
                         to_date=to_date or '',
                         page=page,
                         page_count=page_count,
                         total_filtered=total_filtered)


@app.route('/admin-customers')
@admin_required
def admin_customers():
    """Admin customer management page"""
    base_query = User.query.filter_by(is_admin=False)
    search = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or '').strip()
    account_type_filter = (request.args.get('account_type') or '').strip()
    start_date = request.args.get('from_date')
    end_date = request.args.get('to_date')
    if search:
        pattern = f'%{search}%'
        base_query = base_query.filter(db.or_(
            User.full_name.ilike(pattern),
            User.email.ilike(pattern),
            User.phone.ilike(pattern),
            User.customer_id.ilike(pattern)
        ))
    if status_filter == 'Active':
        base_query = base_query.filter(User.is_active.is_(True))
    elif status_filter == 'Inactive':
        base_query = base_query.filter(User.is_active.is_(False))
    if account_type_filter in {'Savings', 'Current'}:
        base_query = base_query.join(Account).filter(Account.account_type == account_type_filter)
    try:
        if start_date:
            base_query = base_query.filter(
                User.created_at >= datetime.strptime(start_date, '%Y-%m-%d')
            )
        if end_date:
            end_of_day = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
            base_query = base_query.filter(User.created_at < end_of_day)
    except ValueError:
        flash('Enter valid registration date filters.', 'danger')
        return redirect(url_for('admin_customers'))

    total_filtered = base_query.count()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 25
    page_count = max(1, math.ceil(total_filtered / per_page))
    page = min(page, page_count)
    all_users = base_query.order_by(User.created_at.desc()).offset(
        (page - 1) * per_page
    ).limit(per_page).all()

    customers_data = []
    for user in all_users:
        account = Account.query.filter_by(user_id=user.id).first()
        customers_data.append(SimpleNamespace(
            user_id=user.id,
            customer_id=user.customer_id or f"CUST{user.id:06d}",
            full_name=user.full_name,
            email=user.email,
            phone=user.phone or 'N/A',
            account_type=account.account_type if account else 'N/A',
            created_at=user.created_at.strftime('%d %b %Y') if user.created_at else 'N/A',
            status='Active' if user.is_active else 'Inactive',
            account_number=account.account_number if account else 'N/A',
            balance=f"₹{user.balance:,.2f}" if account else 'N/A',
            ifsc_code=account.ifsc_code if account else 'N/A',
            branch_name=account.branch_name if account else 'N/A',
            account_status=account.status if account else 'N/A',
            date_of_birth=user.date_of_birth.strftime('%d %b %Y') if user.date_of_birth else 'N/A',
            gender=user.gender or 'N/A',
            address=user.address or 'N/A',
            city=user.city or 'N/A',
            state=user.state or 'N/A',
            pin_code=user.pin_code or 'N/A'
        ))
    
    total_customers = User.query.filter_by(is_admin=False).count()
    active_customers = User.query.filter_by(is_admin=False, is_active=True).count()
    inactive_customers = total_customers - active_customers
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    new_customers = User.query.filter(
        User.is_admin.is_(False),
        User.created_at >= month_start
    ).count()

    selected_id = request.args.get('selected', type=int)
    selected_customer = next(
        (customer for customer in customers_data if customer.user_id == selected_id),
        customers_data[0] if customers_data else None
    )

    return render_template('Customer Management Prompt.html',
                         customers=customers_data,
                         total_customers=total_customers,
                         active_customers=active_customers,
                         inactive_customers=inactive_customers,
                         new_customers=new_customers,
                         selected_customer=selected_customer,
                         search=search,
                         status_filter=status_filter,
                         account_type_filter=account_type_filter,
                         from_date=start_date or '',
                         to_date=end_date or '',
                         page=page,
                         page_count=page_count,
                         total_filtered=total_filtered)


@app.route('/admin-transactions')
@admin_required
def admin_transactions():
    """Admin transaction management page"""
    search = (request.args.get('q') or '').strip()
    account_filter = (request.args.get('account') or '').strip()
    type_filter = (request.args.get('type') or '').strip().lower()
    status_filter = (request.args.get('status') or '').strip().lower()
    from_date = request.args.get('from_date')
    to_date = request.args.get('to_date')
    min_amount_value = (request.args.get('min_amount') or '').strip()
    max_amount_value = (request.args.get('max_amount') or '').strip()
    try:
        min_amount = float(min_amount_value) if min_amount_value else None
        max_amount = float(max_amount_value) if max_amount_value else None
        if (min_amount is not None and min_amount < 0) or (max_amount is not None and max_amount < 0):
            raise ValueError
    except ValueError:
        flash('Transaction amounts must be valid non-negative numbers.', 'danger')
        return redirect(url_for('admin_transactions'))
    transactions_query = Transaction.query.join(User).filter(User.is_admin.is_(False))
    if search:
        pattern = f'%{search}%'
        transactions_query = transactions_query.outerjoin(Account, Account.user_id == User.id).filter(
            db.or_(
                Transaction.transaction_reference.ilike(pattern),
                Transaction.description.ilike(pattern),
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                Account.account_number.ilike(pattern)
            )
        ).distinct()
    elif account_filter:
        transactions_query = transactions_query.outerjoin(Account, Account.user_id == User.id)
    if account_filter:
        transactions_query = transactions_query.filter(Account.account_number.ilike(f'%{account_filter}%'))
    if type_filter in {'deposit', 'withdraw', 'transfer'}:
        transactions_query = transactions_query.filter(Transaction.transaction_type == type_filter)
    if status_filter in {'completed', 'pending', 'failed', 'cancelled', 'reversed'}:
        transactions_query = transactions_query.filter(db.func.lower(Transaction.status) == status_filter)
    if min_amount is not None and min_amount >= 0:
        transactions_query = transactions_query.filter(Transaction.amount >= min_amount)
    if max_amount is not None and max_amount >= 0:
        transactions_query = transactions_query.filter(Transaction.amount <= max_amount)
    try:
        if from_date:
            transactions_query = transactions_query.filter(
                Transaction.created_at >= datetime.strptime(from_date, '%Y-%m-%d')
            )
        if to_date:
            transactions_query = transactions_query.filter(
                Transaction.created_at < datetime.strptime(to_date, '%Y-%m-%d') + timedelta(days=1)
            )
    except ValueError:
        flash('Enter valid transaction date filters.', 'danger')
        return redirect(url_for('admin_transactions'))

    total_filtered = transactions_query.count()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 25
    page_count = max(1, math.ceil(total_filtered / per_page))
    page = min(page, page_count)
    all_transactions = transactions_query.order_by(
        Transaction.created_at.desc()
    ).offset((page - 1) * per_page).limit(per_page).all()

    transaction_rows = []
    for transaction in all_transactions:
        customer = transaction.user
        account = Account.query.filter_by(user_id=transaction.user_id).first()
        transaction_rows.append(SimpleNamespace(
            transaction_reference=transaction.transaction_reference,
            customer_name=customer.full_name if customer else 'Unknown',
            customer_id=customer.customer_id if customer else 'N/A',
            email=customer.email if customer else 'N/A',
            phone=customer.phone if customer else 'N/A',
            account_number=account.account_number if account else 'N/A',
            account_type=account.account_type if account else 'N/A',
            account_status=account.status if account else 'N/A',
            ifsc_code=account.ifsc_code if account else 'N/A',
            branch_name=account.branch_name if account else 'N/A',
            transaction_type='Withdrawal' if transaction.transaction_type == 'withdraw' else transaction.transaction_type.title(),
            amount=transaction.amount,
            balance_after=transaction.balance_after,
            transaction_date=transaction.created_at,
            status=transaction.status.title() if transaction.status else 'Pending',
            description=transaction.description or 'N/A'
        ))

    successful_transactions = transactions_query.filter(
        db.func.lower(Transaction.status) == 'completed'
    ).count()
    pending_transactions = transactions_query.filter(
        db.func.lower(Transaction.status) == 'pending'
    ).count()
    failed_transactions = transactions_query.filter(
        db.func.lower(Transaction.status).in_(['failed', 'cancelled'])
    ).count()
    completed_transactions = transactions_query.filter(
        db.func.lower(Transaction.status) == 'completed'
    )
    total_deposits = completed_transactions.filter(
        Transaction.transaction_type == 'deposit'
    ).with_entities(db.func.sum(Transaction.amount)).scalar() or 0
    total_withdrawals = completed_transactions.filter(
        Transaction.transaction_type == 'withdraw'
    ).with_entities(db.func.sum(Transaction.amount)).scalar() or 0
    total_transfers = completed_transactions.filter(
        Transaction.transaction_type == 'transfer'
    ).with_entities(db.func.sum(Transaction.amount)).scalar() or 0
    
    today = datetime.utcnow().date()
    today_transaction_value = transactions_query.filter(
        db.func.date(Transaction.created_at) == today
    ).with_entities(db.func.sum(Transaction.amount)).scalar() or 0
    
    transaction_chart = {
        'deposits': transactions_query.filter(Transaction.transaction_type == 'deposit').count(),
        'withdrawals': transactions_query.filter(Transaction.transaction_type == 'withdraw').count(),
        'transfers': transactions_query.filter(Transaction.transaction_type == 'transfer').count()
    }
    chart_max = max(1, max(transaction_chart.values(), default=0))
    transaction_chart = {key: round(value / chart_max * 100) for key, value in transaction_chart.items()}
    
    selected_ref = request.args.get('selected')
    selected_transaction = next(
        (row for row in transaction_rows if row.transaction_reference == selected_ref),
        transaction_rows[0] if transaction_rows else None
    )
    
    return render_template(
        'Transaction Management.html',
        transactions=transaction_rows,
        selected_transaction=selected_transaction,
        total_transactions=total_filtered,
        successful_transactions=successful_transactions,
        pending_transactions=pending_transactions,
        failed_transactions=failed_transactions,
        total_deposits=total_deposits,
        total_withdrawals=total_withdrawals,
        total_transfers=total_transfers,
        today_transaction_value=today_transaction_value,
        transaction_chart=transaction_chart,
        search=search,
        account_filter=account_filter,
        type_filter=type_filter,
        status_filter=status_filter,
        from_date=from_date or '',
        to_date=to_date or '',
        min_amount=min_amount if min_amount is not None else '',
        max_amount=max_amount if max_amount is not None else '',
        page=page,
        page_count=page_count,
        total_filtered=total_filtered
    )


@app.route('/admin-transfers')
@admin_required
def admin_transfers():
    """Admin transfer management page"""
    transfer_transactions = Transaction.query.filter_by(
        transaction_type='transfer'
    ).order_by(Transaction.created_at.desc()).all()
    
    transfer_rows = []
    for transaction in transfer_transactions:
        sender = User.query.get(transaction.user_id)
        sender_account = Account.query.filter_by(user_id=transaction.user_id).first()
        
        transfer_rows.append(SimpleNamespace(
            transaction_reference=transaction.transaction_reference,
            sender_name=sender.full_name if sender else 'Unknown',
            sender_account=sender_account.account_number if sender_account else 'N/A',
            recipient_name=transaction.recipient_name or 'N/A',
            recipient_account=transaction.recipient_account or 'N/A',
            transfer_type='Money Transfer',
            amount=transaction.amount or 0,
            transaction_date=transaction.created_at,
            status=transaction.status.title() if transaction.status else 'Pending',
            description=transaction.description or 'N/A'
        ))

    today = datetime.utcnow().date()
    today_rows = [row for row in transfer_rows if row.transaction_date and row.transaction_date.date() == today]
    
    return render_template(
        'admin-transfers.html',
        transfers=transfer_rows,
        selected_transfer=transfer_rows[0] if transfer_rows else None,
        total_transfers=len(transfer_rows),
        today_transfers=len(today_rows),
        recent_transfers=transfer_rows[:5]
    )


@app.route('/admin-withdrawals')
@admin_required
def admin_withdrawals():
    """Admin withdrawal management page"""
    all_withdrawals = Transaction.query.filter_by(transaction_type='withdraw').order_by(
        Transaction.created_at.desc()
    ).all()

    withdrawal_rows = []
    for txn in all_withdrawals:
        user = User.query.get(txn.user_id)
        account = Account.query.filter_by(user_id=txn.user_id).first()
        description = txn.description or 'Withdrawal'
        
        method = 'ATM' if 'atm' in description.lower() else 'Bank Transfer' if 'transfer' in description.lower() else 'Cash Withdrawal' if 'cash' in description.lower() else 'Other'

        withdrawal_rows.append(SimpleNamespace(
            transaction_reference=txn.transaction_reference,
            customer_name=user.full_name if user else 'Unknown',
            customer_id=user.customer_id if user else 'N/A',
            account_number=account.account_number if account else 'N/A',
            account_type=account.account_type if account else 'N/A',
            withdrawal_method=method,
            amount=txn.amount,
            balance_after=txn.balance_after,
            transaction_date=txn.created_at,
            status=txn.status.title() if txn.status else 'Pending',
            description=description
        ))

    selected_withdrawal = withdrawal_rows[0] if withdrawal_rows else None
    
    return render_template(
        'admin-withdrawals.html',
        withdrawals=withdrawal_rows,
        selected_withdrawal=selected_withdrawal,
        recent_withdrawals=withdrawal_rows[:5]
    )


@app.route('/admin-deposits')
@admin_required
def admin_deposits():
    deposits_query = Transaction.query.filter(
        Transaction.transaction_type == 'deposit'
    ).order_by(Transaction.created_at.desc())

    search = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or '').strip()
    if search:
        pattern = f'%{search}%'
        deposits_query = deposits_query.join(User).filter(
            db.or_(
                Transaction.transaction_reference.ilike(pattern),
                User.full_name.ilike(pattern),
                User.email.ilike(pattern),
                User.account_number.ilike(pattern)
            )
        )
    if status_filter:
        deposits_query = deposits_query.filter(Transaction.status.ilike(status_filter))

    deposits = deposits_query.limit(200).all()
    deposit_rows = []
    for txn in deposits:
        customer = User.query.get(txn.user_id)
        account = Account.query.filter_by(user_id=txn.user_id).first()
        deposit_rows.append(SimpleNamespace(
            transaction_reference=txn.transaction_reference,
            customer_name=customer.full_name if customer else 'Unknown',
            customer_email=customer.email if customer else 'N/A',
            account_number=f'****{account.account_number[-4:]}' if account else 'N/A',
            amount=txn.amount,
            transaction_date=txn.created_at,
            status=(txn.status or 'Pending').title(),
            description=txn.description or 'Deposit'
        ))

    return render_template(
        'admin-deposits.html',
        deposits=deposit_rows,
        search=search,
        status_filter=status_filter,
        total_deposits=len(deposit_rows),
        completed_deposits=sum(row.status == 'Completed' for row in deposit_rows),
        total_deposit_value=sum(row.amount for row in deposit_rows if row.status == 'Completed')
    )


@app.route('/admin-reports')
@admin_required
def admin_reports():
    """Admin reports page"""
    total_customers = User.query.filter_by(is_admin=False).count()
    active_customers = User.query.filter_by(is_admin=False, is_active=True).count()
    inactive_customers = total_customers - active_customers
    customer_growth = 0

    all_accounts = Account.query.all()
    total_accounts = len(all_accounts)
    active_accounts = sum(1 for a in all_accounts if a.status == 'Active')
    inactive_accounts = total_accounts - active_accounts
    savings_accounts = sum(1 for a in all_accounts if a.account_type == 'Savings')
    current_accounts = sum(1 for a in all_accounts if a.account_type == 'Current')
    account_growth = 0

    start_date = None
    end_date = None
    report_period = request.args.get('period', 'month')
    now = datetime.utcnow()
    if report_period not in {'today', 'week', 'month', 'quarter', 'year', 'custom'}:
        report_period = 'month'
    try:
        if request.args.get('from_date'):
            start_date = datetime.strptime(request.args['from_date'], '%Y-%m-%d')
        if request.args.get('to_date'):
            end_date = datetime.strptime(request.args['to_date'], '%Y-%m-%d')
            end_date = end_date.replace(hour=23, minute=59, second=59, microsecond=999999)
        if not request.args.get('from_date') and not request.args.get('to_date'):
            if report_period == 'today':
                start_date = datetime(now.year, now.month, now.day)
            elif report_period == 'week':
                start_date = datetime(now.year, now.month, now.day) - timedelta(days=now.weekday())
            elif report_period == 'month':
                start_date = datetime(now.year, now.month, 1)
            elif report_period == 'quarter':
                start_date = datetime(now.year, ((now.month - 1) // 3) * 3 + 1, 1)
            elif report_period == 'year':
                start_date = datetime(now.year, 1, 1)
            if report_period != 'custom':
                end_date = now
        if start_date and end_date and start_date > end_date:
            flash('The report start date must be before the end date.', 'danger')
            start_date = end_date = None
            report_period = 'custom'
    except ValueError:
        flash('Enter valid report dates.', 'danger')
        start_date = end_date = None

    new_customers_query = User.query.filter(User.is_admin.is_(False))
    if start_date:
        new_customers_query = new_customers_query.filter(User.created_at >= start_date)
    if end_date:
        new_customers_query = new_customers_query.filter(User.created_at <= end_date)
    new_customers = new_customers_query.count()

    transactions_query = Transaction.query
    if start_date:
        transactions_query = transactions_query.filter(Transaction.created_at >= start_date)
    if end_date:
        transactions_query = transactions_query.filter(Transaction.created_at <= end_date)
    all_txns = transactions_query.order_by(Transaction.created_at.desc()).all()
    total_transactions = len(all_txns)
    successful_transactions = sum(1 for t in all_txns if (t.status or '').lower() == 'completed')
    pending_transactions = sum(1 for t in all_txns if (t.status or '').lower() == 'pending')
    failed_transactions = sum(1 for t in all_txns if (t.status or '').lower() in {'failed', 'cancelled'})
    cancelled_transactions = sum(1 for t in all_txns if (t.status or '').lower() == 'cancelled')
    transaction_growth = 0
    transaction_success_rate = round((successful_transactions / total_transactions * 100), 1) if total_transactions else 0.0

    deposit_txns = [t for t in all_txns if t.transaction_type == 'deposit' and (t.status or '').lower() == 'completed']
    withdraw_txns = [t for t in all_txns if t.transaction_type == 'withdraw' and (t.status or '').lower() == 'completed']
    transfer_txns = [t for t in all_txns if t.transaction_type == 'transfer' and (t.status or '').lower() == 'completed']

    total_deposits = sum(t.amount for t in deposit_txns)
    deposit_count = len(deposit_txns)
    average_deposit = round(total_deposits / deposit_count, 2) if deposit_count else 0.0
    largest_deposit = max((t.amount for t in deposit_txns), default=0.0)

    total_withdrawals = sum(t.amount for t in withdraw_txns)
    withdrawal_count = len(withdraw_txns)
    average_withdrawal = round(total_withdrawals / withdrawal_count, 2) if withdrawal_count else 0.0
    largest_withdrawal = max((t.amount for t in withdraw_txns), default=0.0)

    total_transfers = sum(t.amount for t in transfer_txns)
    transfer_count = len(transfer_txns)
    average_transfer = round(total_transfers / transfer_count, 2) if transfer_count else 0.0
    total_transfer_value = total_transfers

    total_transaction_value = total_deposits + total_withdrawals + total_transfers
    deposit_percentage = round((total_deposits / total_transaction_value * 100), 1) if total_transaction_value else 0.0
    withdrawal_percentage = round((total_withdrawals / total_transaction_value * 100), 1) if total_transaction_value else 0.0
    transfer_percentage = round((total_transfers / total_transaction_value * 100), 1) if total_transaction_value else 0.0

    deposits_trend = 0
    withdrawals_trend = 0
    transfers_trend = 0

    today = datetime.utcnow().date()
    today_deposits = sum(t.amount for t in deposit_txns if t.created_at and t.created_at.date() == today)
    today_withdrawals = sum(t.amount for t in withdraw_txns if t.created_at and t.created_at.date() == today)
    today_transfers = sum(t.amount for t in transfer_txns if t.created_at and t.created_at.date() == today)

    week_start = datetime.combine(today, datetime.min.time()) - timedelta(days=today.weekday())
    month_start = datetime(today.year, today.month, 1)
    weekly_deposits = sum(t.amount for t in deposit_txns if t.created_at and t.created_at >= week_start)
    weekly_withdrawals = sum(t.amount for t in withdraw_txns if t.created_at and t.created_at >= week_start)
    weekly_transfers = sum(t.amount for t in transfer_txns if t.created_at and t.created_at >= week_start)
    monthly_deposits = sum(t.amount for t in deposit_txns if t.created_at and t.created_at >= month_start)
    monthly_withdrawals = sum(t.amount for t in withdraw_txns if t.created_at and t.created_at >= month_start)
    monthly_transfers = sum(t.amount for t in transfer_txns if t.created_at and t.created_at >= month_start)

    selected_report = SimpleNamespace(
        name='Executive Financial & Operational Summary',
        type='Monthly Consolidated Audit',
        generated_at=datetime.utcnow().strftime('%d %b %Y, %I:%M %p'),
        generated_by='Administrator',
        total_records=total_transactions,
        total_value=f"{total_transaction_value:,.2f}"
    )

    recent_reports = []
    reports = []

    return render_template('admin-reports.html',
                         total_customers=total_customers,
                         active_customers=active_customers,
                         inactive_customers=inactive_customers,
                         new_customers=new_customers,
                         customer_growth=customer_growth,
                         total_accounts=total_accounts,
                         active_accounts=active_accounts,
                         inactive_accounts=inactive_accounts,
                         savings_accounts=savings_accounts,
                         current_accounts=current_accounts,
                         account_growth=account_growth,
                         total_transactions=total_transactions,
                         successful_transactions=successful_transactions,
                         pending_transactions=pending_transactions,
                         failed_transactions=failed_transactions,
                         cancelled_transactions=cancelled_transactions,
                         transaction_growth=transaction_growth,
                         transaction_success_rate=transaction_success_rate,
                         total_deposits=total_deposits,
                         deposit_count=deposit_count,
                         average_deposit=average_deposit,
                         largest_deposit=largest_deposit,
                         deposit_percentage=deposit_percentage,
                         deposits_trend=deposits_trend,
                         total_withdrawals=total_withdrawals,
                         withdrawal_count=withdrawal_count,
                         average_withdrawal=average_withdrawal,
                         largest_withdrawal=largest_withdrawal,
                         withdrawal_percentage=withdrawal_percentage,
                         withdrawals_trend=withdrawals_trend,
                         total_transfers=total_transfers,
                         transfer_count=transfer_count,
                         average_transfer=average_transfer,
                         total_transfer_value=total_transfer_value,
                         transfer_percentage=transfer_percentage,
                         transfers_trend=transfers_trend,
                         today_deposits=today_deposits,
                         today_withdrawals=today_withdrawals,
                         today_transfers=today_transfers,
                         total_transaction_value=total_transaction_value,
                         weekly_deposits=weekly_deposits,
                         weekly_withdrawals=weekly_withdrawals,
                         weekly_transfers=weekly_transfers,
                         monthly_deposits=monthly_deposits,
                         monthly_withdrawals=monthly_withdrawals,
                         monthly_transfers=monthly_transfers,
                         selected_report=selected_report,
                         recent_reports=recent_reports,
                         reports=reports,
                         from_date=start_date.strftime('%Y-%m-%d') if start_date else '',
                         to_date=end_date.strftime('%Y-%m-%d') if end_date else '',
                         report_period=report_period)


@app.route('/admin-reports/export')
@admin_required
def admin_report_export():
    query = Transaction.query.order_by(Transaction.created_at.desc())
    try:
        if request.args.get('from_date'):
            start_date = datetime.strptime(request.args['from_date'], '%Y-%m-%d')
            query = query.filter(Transaction.created_at >= start_date)
        if request.args.get('to_date'):
            end_date = datetime.strptime(request.args['to_date'], '%Y-%m-%d')
            end_date = end_date.replace(hour=23, minute=59, second=59, microsecond=999999)
            query = query.filter(Transaction.created_at <= end_date)
    except ValueError:
        flash('Enter valid report dates before exporting.', 'danger')
        return redirect(url_for('admin_reports'))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Reference', 'Date', 'Type', 'Amount', 'Status', 'Customer', 'Account'])
    for txn in query.limit(10000).all():
        customer = User.query.get(txn.user_id)
        account = Account.query.filter_by(user_id=txn.user_id).first()
        writer.writerow([
            txn.transaction_reference,
            txn.created_at.isoformat() if txn.created_at else '',
            txn.transaction_type,
            txn.amount,
            txn.status,
            customer.full_name if customer else '',
            f'****{account.account_number[-4:]}' if account else ''
        ])
    return app.response_class(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=banking-report.csv'}
    )


@app.route('/admin-notifications', methods=['GET', 'POST'])
@admin_required
def admin_notifications():
    """Admin notifications page"""
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        message = (request.form.get('message') or '').strip()
        notification_type = (request.form.get('notification_type') or 'System').strip()
        priority = (request.form.get('priority') or 'Normal').strip()
        if not title or not message or len(title) > 200:
            flash('A title (up to 200 characters) and message are required.', 'danger')
        elif notification_type not in {'System', 'Transaction', 'Security', 'Account', 'Announcement'}:
            flash('Choose a valid notification type.', 'danger')
        elif priority not in {'Normal', 'High', 'Critical'}:
            flash('Choose a valid notification priority.', 'danger')
        else:
            notification = AdminNotification(
                admin_id=session.get('user_id'),
                title=title,
                message=message,
                notification_type=notification_type,
                priority=priority,
            )
            try:
                db.session.add(notification)
                db.session.flush()
                _record_admin_action(
                    'created notification',
                    'notification',
                    notification.notification_id,
                    f'Type: {notification_type}; priority: {priority}'
                )
                db.session.commit()
                flash('Notification created successfully.', 'success')
                return redirect(url_for('admin_notifications'))
            except SQLAlchemyError:
                db.session.rollback()
                logger.exception('Unable to save admin notification')
                flash('Unable to save notification. Please try again.', 'danger')

    archived_ids = db.session.query(ArchivedAdminNotification.notification_id)
    notifications = AdminNotification.query.filter(
        ~AdminNotification.notification_id.in_(archived_ids)
    ).order_by(
        AdminNotification.created_at.desc()
    ).limit(50).all()
    selected_id = request.args.get('selected', type=int)
    selected_notification = next(
        (item for item in notifications if item.notification_id == selected_id),
        notifications[0] if notifications else None
    )
    
    unread_notifications = sum(1 for n in notifications if not n.is_read)
    read_notifications = len(notifications) - unread_notifications
    high_priority_notifications = sum(1 for n in notifications if n.priority == 'High' or n.priority == 'Critical')

    return render_template(
        'admin-notifications.html',
        notifications=notifications,
        admin_user=User.query.get(session['user_id']),
        total_notifications=len(notifications),
        unread_notifications=unread_notifications,
        read_notifications=read_notifications,
        high_priority_notifications=high_priority_notifications,
        selected_notification=selected_notification
    )


@app.route('/admin-notifications/<int:notification_id>', methods=['POST'])
@admin_required
def admin_notification_action(notification_id):
    notification = AdminNotification.query.get_or_404(notification_id)
    action = request.form.get('action')
    if action == 'edit':
        title = (request.form.get('title') or '').strip()
        message = (request.form.get('message') or '').strip()
        if not title or len(title) > 200 or not message:
            flash('A title (up to 200 characters) and message are required.', 'danger')
            return redirect(url_for('admin_notifications'))
        notification.title = title
        notification.message = message
        _record_admin_action('edited notification', 'notification', notification_id)
    elif action == 'archive':
        already_archived = ArchivedAdminNotification.query.get(notification_id)
        if not already_archived:
            db.session.add(ArchivedAdminNotification(
                notification_id=notification_id,
                archived_by=session['user_id']
            ))
            _record_admin_action('archived notification', 'notification', notification_id)
    else:
        flash('Unknown notification action.', 'danger')
        return redirect(url_for('admin_notifications'))

    try:
        db.session.commit()
        flash('Notification updated.' if action == 'edit' else 'Notification archived.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update admin notification %s', notification_id)
        flash('Unable to update notification. Please try again.', 'danger')
    return redirect(url_for('admin_notifications'))


@app.route('/admin-settings', methods=['GET', 'POST'])
@admin_required
def admin_settings():
    """Admin settings page"""
    admin = User.query.get(session['user_id'])
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'change_password':
            curr_pass = request.form.get('current_password', '')
            new_pass = request.form.get('new_password', '')
            confirm_pass = request.form.get('confirm_password', '')
            password_is_strong = (
                len(new_pass) >= 8
                and re.search(r'[A-Z]', new_pass)
                and re.search(r'[a-z]', new_pass)
                and re.search(r'\d', new_pass)
                and re.search(r'[^A-Za-z0-9]', new_pass)
            )
            if admin and admin.check_password(curr_pass) and new_pass == confirm_pass and password_is_strong:
                admin.set_password(new_pass)
                admin.password_changed_at = datetime.utcnow()
                _record_admin_action('changed password', 'admin', admin.id)
                try:
                    db.session.commit()
                    session.clear()
                    flash('Admin password updated. Please sign in again.', 'success')
                    return redirect(url_for('admin_login'))
                except SQLAlchemyError:
                    db.session.rollback()
                    logger.exception('Unable to update administrator password for user id %s', admin.id)
                    flash('Unable to update the password. Please try again.', 'danger')
            else:
                flash('Verify your current password, confirm the new password, and use at least 8 characters with uppercase, lowercase, number, and symbol.', 'danger')
        elif action == 'update_profile':
            full_name = (request.form.get('full_name') or '').strip()
            email = (request.form.get('email') or '').strip().lower()
            phone = (request.form.get('phone') or '').strip()
            duplicate_email = User.query.filter(
                User.email == email,
                User.id != admin.id
            ).first() if email else None
            if (
                not full_name
                or len(full_name) > 100
                or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email)
                or len(email) > 120
            ):
                flash('Enter a valid name and email address.', 'danger')
            elif duplicate_email:
                flash('That email address is already in use.', 'danger')
            else:
                admin.full_name = full_name
                admin.email = email
                admin.phone = phone[:20] or None
                _record_admin_action('updated profile', 'admin', admin.id)
                try:
                    db.session.commit()
                    session['admin_name'] = full_name
                    flash('Administrator profile updated.', 'success')
                except SQLAlchemyError:
                    db.session.rollback()
                    logger.exception('Unable to update administrator profile for user id %s', admin.id)
                    flash('Unable to update the administrator profile. Please try again.', 'danger')
        else:
            flash('Unknown settings action.', 'danger')
        return redirect(url_for('admin_settings'))

    audit_logs = AdminAuditLog.query.filter_by(admin_id=admin.id).order_by(
        AdminAuditLog.created_at.desc()
    ).limit(20).all()
    return render_template(
        'admin-settings.html',
        admin=admin,
        audit_logs=audit_logs,
        last_login=admin.last_login.strftime('%d %B %Y, %I:%M %p') if admin.last_login else 'Not recorded'
    )



# ==========================================
# LOANS, CARDS, STATEMENTS, SUPPORT, SETTINGS ROUTES
# ==========================================

@app.route('/loans', methods=['GET', 'POST'])
@login_required
def loans():
    """User Loans & Application page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()

    loan_types_info = {
        'Personal Loan': {'rate': 10.5, 'min_amount': 10000, 'max_amount': 1500000, 'max_tenure': 60},
        'Home Loan': {'rate': 8.25, 'min_amount': 500000, 'max_amount': 10000000, 'max_tenure': 240},
        'Vehicle Loan': {'rate': 8.90, 'min_amount': 50000, 'max_amount': 3000000, 'max_tenure': 84},
        'Education Loan': {'rate': 7.50, 'min_amount': 50000, 'max_amount': 2500000, 'max_tenure': 120},
        'Business Loan': {'rate': 11.90, 'min_amount': 100000, 'max_amount': 5000000, 'max_tenure': 84}
    }

    if request.method == 'POST':
        loan_type = request.form.get('loan_type', 'Personal Loan')
        try:
            amount = float(request.form.get('amount') or 0)
            tenure = int(request.form.get('tenure_months') or 12)
            income = float(request.form.get('annual_income') or 0)
            purpose = (request.form.get('purpose') or '').strip()

            if amount <= 0 or tenure <= 0:
                flash('Please enter a valid loan amount and repayment period.', 'danger')
                return redirect(url_for('loans'))

            rate = loan_types_info.get(loan_type, {}).get('rate', 10.5)
            monthly_rate = rate / (12 * 100)
            emi = (amount * monthly_rate * ((1 + monthly_rate) ** tenure)) / (((1 + monthly_rate) ** tenure) - 1)

            new_loan = Loan(
                user_id=user.id,
                loan_reference=Loan.generate_reference(),
                loan_type=loan_type,
                amount=amount,
                interest_rate=rate,
                tenure_months=tenure,
                monthly_installment=round(emi, 2),
                purpose=purpose,
                annual_income=income,
                status='Pending'
            )
            db.session.add(new_loan)

            admin_notif = AdminNotification(
                title=f"New Loan Application: {user.full_name}",
                message=f"{user.full_name} applied for a {loan_type} of ?{amount:,.2f} for {tenure} months.",
                notification_type='Loan',
                priority='Normal'
            )
            db.session.add(admin_notif)
            db.session.commit()

            flash(f'Your application for {loan_type} (Ref: {new_loan.loan_reference}) has been submitted successfully!', 'success')
            return redirect(url_for('loans'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error submitting loan application: {str(e)}', 'danger')

    user_loans = Loan.query.filter_by(user_id=user.id).order_by(Loan.created_at.desc()).all()
    active_loans_count = sum(1 for l in user_loans if l.status in ['Active', 'Approved'])
    total_borrowed = sum(l.amount for l in user_loans if l.status in ['Active', 'Approved'])
    total_emi = sum(l.monthly_installment for l in user_loans if l.status in ['Active', 'Approved'])

    return render_template(
        'Loans.html',
        user=user,
        account=account,
        loans=user_loans,
        active_loans_count=active_loans_count,
        total_borrowed=total_borrowed,
        total_emi=total_emi,
        loan_types=loan_types_info
    )


@app.route('/cards', methods=['GET', 'POST'])
@login_required
def cards():
    """User Cards management page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()

    user_cards = Card.query.filter_by(user_id=user.id).order_by(Card.created_at.desc()).all()
    if not user_cards and account:
        default_card = Card(
            user_id=user.id,
            account_id=account.id,
            card_number=Card.generate_card_number(),
            card_holder_name=user.full_name.upper(),
            card_type='Debit',
            card_network='Visa',
            expiry_month=datetime.now().month,
            expiry_year=datetime.now().year + 5,
            cvv=Card.generate_cvv(),
            pin='1234',
            daily_limit=50000.0,
            status='Active'
        )
        db.session.add(default_card)
        db.session.commit()
        user_cards = [default_card]

    if request.method == 'POST':
        action = request.form.get('action')
        card_id = request.form.get('card_id')

        if action == 'apply':
            card_type = request.form.get('card_type', 'Debit')
            network = request.form.get('card_network', 'Visa')
            new_card = Card(
                user_id=user.id,
                account_id=account.id if account else None,
                card_number=Card.generate_card_number(),
                card_holder_name=user.full_name.upper(),
                card_type=card_type,
                card_network=network,
                expiry_month=datetime.now().month,
                expiry_year=datetime.now().year + 4,
                cvv=Card.generate_cvv(),
                pin='1234',
                daily_limit=75000.0 if card_type == 'Credit' else 50000.0,
                status='Active'
            )
            db.session.add(new_card)
            db.session.commit()
            flash(f'New {network} {card_type} Card generated and activated successfully!', 'success')
            return redirect(url_for('cards'))

        elif action == 'toggle_status' and card_id:
            card = Card.query.filter_by(id=card_id, user_id=user.id).first()
            if card:
                card.status = 'Blocked' if card.status == 'Active' else 'Active'
                db.session.commit()
                flash(f'Card ending in {card.card_number[-4:]} is now {card.status}.', 'info')
            return redirect(url_for('cards'))

        elif action == 'update_limit' and card_id:
            card = Card.query.filter_by(id=card_id, user_id=user.id).first()
            if card:
                new_limit = float(request.form.get('daily_limit') or card.daily_limit)
                if 1000 <= new_limit <= 500000:
                    card.daily_limit = new_limit
                    db.session.commit()
                    flash(f'Daily spending limit updated to ?{new_limit:,.2f}.', 'success')
                else:
                    flash('Daily limit must be between ?1,000 and ?5,00,000.', 'warning')
            return redirect(url_for('cards'))

        elif action == 'change_pin' and card_id:
            card = Card.query.filter_by(id=card_id, user_id=user.id).first()
            new_pin = request.form.get('new_pin', '').strip()
            if card and len(new_pin) == 4 and new_pin.isdigit():
                card.pin = new_pin
                db.session.commit()
                flash('Card ATM PIN updated successfully!', 'success')
            else:
                flash('Please enter a valid 4-digit numeric PIN.', 'danger')
            return redirect(url_for('cards'))

    return render_template(
        'Cards.html',
        user=user,
        account=account,
        cards=user_cards
    )


@app.route('/statements')
@login_required
@password_confirmation_required
def statements():
    """Account Statements page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()

    from_date_str = request.args.get('from_date')
    to_date_str = request.args.get('to_date')
    tx_type = request.args.get('type', 'all')

    query = Transaction.query.filter_by(user_id=user.id)

    if tx_type != 'all':
        query = query.filter_by(transaction_type=tx_type)

    if from_date_str:
        try:
            from_dt = datetime.strptime(from_date_str, '%Y-%m-%d')
            query = query.filter(Transaction.created_at >= from_dt)
        except ValueError:
            pass

    if to_date_str:
        try:
            to_dt = datetime.strptime(to_date_str, '%Y-%m-%d')
            to_dt = to_dt.replace(hour=23, minute=59, second=59)
            query = query.filter(Transaction.created_at <= to_dt)
        except ValueError:
            pass

    statement_transactions = query.order_by(Transaction.created_at.desc()).all()

    total_credits = sum(t.amount for t in statement_transactions if t.transaction_type == 'deposit')
    total_debits = sum(t.amount for t in statement_transactions if t.transaction_type in ['withdraw', 'transfer'])

    return render_template(
        'Statements.html',
        user=user,
        account=account,
        transactions=statement_transactions,
        total_credits=total_credits,
        total_debits=total_debits,
        from_date=from_date_str or '',
        to_date=to_date_str or '',
        selected_type=tx_type
    )


@app.route('/support', methods=['GET', 'POST'])
@login_required
def support():
    """Customer Support & Tickets page"""
    user = User.query.get(session['user_id'])
    account = Account.query.filter_by(user_id=user.id).first()

    if request.method == 'POST':
        subject = (request.form.get('subject') or '').strip()
        category = request.form.get('category', 'General')
        priority = request.form.get('priority', 'Medium')
        message = (request.form.get('message') or '').strip()

        if not subject or not message:
            flash('Please provide both subject and message for your support ticket.', 'danger')
        else:
            ticket = SupportTicket(
                user_id=user.id,
                ticket_reference=SupportTicket.generate_reference(),
                subject=subject,
                category=category,
                priority=priority,
                message=message,
                status='Open'
            )
            db.session.add(ticket)

            admin_notif = AdminNotification(
                title=f"Support Ticket: {subject[:50]}",
                message=f"Customer {user.full_name} submitted ticket {ticket.ticket_reference}: {message[:100]}",
                notification_type='Support',
                priority=priority
            )
            db.session.add(admin_notif)
            db.session.commit()

            flash(f'Support ticket {ticket.ticket_reference} submitted successfully! Our team will respond shortly.', 'success')
            return redirect(url_for('support'))

    tickets = SupportTicket.query.filter_by(user_id=user.id).order_by(SupportTicket.created_at.desc()).all()

    return render_template(
        'Support.html',
        user=user,
        account=account,
        tickets=tickets
    )


def _default_user_settings(user_id):
    return SimpleNamespace(
        user_id=user_id,
        email_notifications=True,
        transaction_notifications=True,
        security_alerts=True,
        theme='light'
    )


def _get_or_create_user_settings(user_id):
    settings = UserSettings.query.filter_by(user_id=user_id).first()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.session.add(settings)
    return settings


def _validate_settings_csrf():
    try:
        validate_csrf(request.form.get('csrf_token'))
        return True
    except ValidationError:
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            flash('This form expired. Please refresh the page and try again.', 'danger')
        return False


@app.route('/settings', methods=['GET'])
@login_required
def settings():
    """Show the signed-in user's account and preference settings."""
    user = User.query.get(session['user_id'])
    try:
        account = Account.query.filter_by(user_id=user.id).first()
        user_settings = UserSettings.query.filter_by(user_id=user.id).first()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to load settings for user id %s', user.id)
        flash('Settings could not be loaded. Please try again.', 'danger')
        account = None
        user_settings = None

    if user_settings is None:
        user_settings = _default_user_settings(user.id)

    return render_template(
        'settings.html',
        user=user,
        account=account,
        user_settings=user_settings,
        csrf_token=generate_csrf()
    )


@app.route('/settings/profile', methods=['POST'])
@login_required
def update_settings_profile():
    if not _validate_settings_csrf():
        return redirect(url_for('settings'))

    user = User.query.get(session['user_id'])
    full_name = (request.form.get('full_name') or '').strip()
    email = (request.form.get('email') or '').strip().lower()
    phone = (request.form.get('phone') or '').strip()

    if not full_name or len(full_name) > 100:
        flash('Enter a name between 1 and 100 characters.', 'danger')
        return redirect(url_for('settings'))
    if not email or len(email) > 120 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('settings'))
    if not re.fullmatch(r'[0-9+().\-\s]{7,20}', phone) or sum(char.isdigit() for char in phone) < 7:
        flash('Enter a valid phone number.', 'danger')
        return redirect(url_for('settings'))

    existing_user = User.query.filter(User.email == email, User.id != user.id).first()
    if existing_user:
        flash('That email address is already registered.', 'danger')
        return redirect(url_for('settings'))

    user.full_name = full_name
    user.email = email
    user.phone = phone
    try:
        db.session.commit()
        session['full_name'] = full_name
        flash('Profile settings saved.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash('That email address is already registered.', 'danger')
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update settings profile for user id %s', user.id)
        flash('Profile settings could not be saved. Please try again.', 'danger')
    return redirect(url_for('settings'))


@app.route('/settings/change-password', methods=['POST'])
@login_required
def change_settings_password():
    if not _validate_settings_csrf():
        return redirect(url_for('settings'))

    user = User.query.get(session['user_id'])
    current_password = request.form.get('current_password') or ''
    new_password = request.form.get('new_password') or ''
    confirm_password = request.form.get('confirm_password') or ''

    if not current_password or not user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
    elif len(new_password) < 8 or len(new_password) > 128:
        flash('The new password must be between 8 and 128 characters.', 'danger')
    elif new_password != confirm_password:
        flash('The new passwords do not match.', 'danger')
    elif user.check_password(new_password):
        flash('Choose a new password different from your current password.', 'danger')
    else:
        user.set_password(new_password)
        user.password_changed_at = datetime.utcnow()
        try:
            db.session.commit()
            session.pop('password_verified_at', None)
            flash('Password changed successfully.', 'success')
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception('Unable to change password for user id %s', user.id)
            flash('Password could not be changed. Please try again.', 'danger')
    return redirect(url_for('settings'))


@app.route('/settings/notifications', methods=['POST'])
@login_required
def update_settings_notifications():
    if not _validate_settings_csrf():
        return redirect(url_for('settings'))

    accepted_values = {'', 'on', 'true', '1'}
    fields = ('email_notifications', 'transaction_notifications', 'security_alerts')
    if any(request.form.get(field, '') not in accepted_values for field in fields):
        flash('Invalid notification preference submitted.', 'danger')
        return redirect(url_for('settings'))

    user = User.query.get(session['user_id'])
    try:
        user_settings = _get_or_create_user_settings(user.id)
        for field in fields:
            setattr(user_settings, field, request.form.get(field, '') in {'on', 'true', '1'})
        db.session.commit()
        flash('Notification preferences saved.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update notifications for user id %s', user.id)
        flash('Notification preferences could not be saved. Please try again.', 'danger')
    return redirect(url_for('settings'))


@app.route('/settings/theme', methods=['POST'])
@login_required
def update_settings_theme():
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if not _validate_settings_csrf():
        if is_ajax:
            return jsonify(success=False, message='Refresh the page and try again.'), 400
        return redirect(url_for('settings'))

    theme = request.form.get('theme', '')
    if theme not in {'light', 'dark'}:
        if is_ajax:
            return jsonify(success=False, message='Choose a valid appearance theme.'), 400
        flash('Choose a valid appearance theme.', 'danger')
        return redirect(url_for('settings'))

    user = User.query.get(session['user_id'])
    try:
        user_settings = _get_or_create_user_settings(user.id)
        user_settings.theme = theme
        db.session.commit()
        session['theme'] = theme
        if not is_ajax:
            flash('Appearance preference saved.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update theme for user id %s', user.id)
        if is_ajax:
            return jsonify(success=False, message='Appearance preference could not be saved.'), 503
        flash('Appearance preference could not be saved. Please try again.', 'danger')
    if is_ajax:
        return jsonify(success=True, theme=theme)
    return redirect(url_for('settings'))


@app.route('/admin-loans', methods=['GET', 'POST'])
@admin_required
def admin_loans():
    """Admin Loans management page"""
    if request.method == 'POST':
        loan_id = request.form.get('loan_id', type=int)
        action = request.form.get('action')
        remarks = (request.form.get('remarks') or '').strip()

        loan = Loan.query.get_or_404(loan_id) if loan_id else None
        if action not in {'approve', 'reject'}:
            flash('Choose a valid loan decision.', 'danger')
        elif loan.status != 'Pending':
            flash('This loan application has already been reviewed.', 'warning')
        elif not remarks or len(remarks) > 255:
            flash('A decision reason is required (maximum 255 characters).', 'danger')
        else:
            loan.status = 'Approved' if action == 'approve' else 'Rejected'
            loan.approved_at = datetime.utcnow() if action == 'approve' else None
            loan.admin_remarks = remarks
            disbursed_msg = ''
            if action == 'approve':
                borrower = User.query.get(loan.user_id)
                if borrower:
                    borrower.balance = (borrower.balance or 0.0) + loan.amount
                    borrower_acc = Account.query.filter_by(user_id=borrower.id).first()
                    txn = Transaction(
                        user_id=borrower.id,
                        transaction_type='credit',
                        amount=loan.amount,
                        description=f'Loan Disbursed - {loan.loan_type} ({loan.loan_reference})',
                        recipient_account=borrower_acc.account_number if borrower_acc else None,
                        recipient_name=borrower.full_name,
                        balance_after=borrower.balance,
                        status='completed'
                    )
                    txn.generate_reference()
                    db.session.add(txn)
                    disbursed_msg = f' and INR {loan.amount:,.2f} disbursed to account'
            _record_admin_action(
                f'{loan.status.lower()} loan',
                'loan',
                loan.id,
                f'Reference: {loan.loan_reference}; reason: {remarks}'
            )
            try:
                db.session.commit()
                flash(
                    f'Loan {loan.loan_reference} {loan.status.lower()}{disbursed_msg}.',
                    'success'
                )
                return redirect(url_for('admin_loans'))
            except SQLAlchemyError:
                db.session.rollback()
                logger.exception('Unable to record decision for loan %s', loan_id)
                flash('Unable to save the loan decision. Please try again.', 'danger')

    all_loans = Loan.query.order_by(Loan.created_at.desc()).all()
    for l in all_loans:
        u = User.query.get(l.user_id)
        l.customer_name = u.full_name if u else 'Unknown'
        l.customer_email = u.email if u else 'N/A'

    pending_loans = sum(1 for l in all_loans if l.status == 'Pending')
    approved_loans = sum(1 for l in all_loans if l.status == 'Approved')
    total_loan_value = sum(l.amount for l in all_loans if l.status == 'Approved')

    return render_template(
        'admin-loans.html',
        loans=all_loans,
        pending_loans=pending_loans,
        approved_loans=approved_loans,
        total_loan_value=total_loan_value
    )


@app.route('/admin-cards', methods=['GET', 'POST'])
@admin_required
def admin_cards():
    """Admin Cards management page"""
    if request.method == 'POST':
        card_id = request.form.get('card_id', type=int)
        card = Card.query.get_or_404(card_id) if card_id else None
        if card:
            card.status = 'Blocked' if card.status == 'Active' else 'Active'
            _record_admin_action('changed card status', 'card', card.id, card.status)
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                logger.exception('Unable to update card status for card id %s', card_id)
                flash('Unable to update card status. Please try again.', 'danger')
                return redirect(url_for('admin_cards'))
            flash(f'Card {card.card_number} status changed to {card.status}.', 'info')
        return redirect(url_for('admin_cards'))

    all_cards = Card.query.order_by(Card.created_at.desc()).all()
    for c in all_cards:
        u = User.query.get(c.user_id)
        c.customer_name = u.full_name if u else 'Unknown'
        c.customer_email = u.email if u else 'N/A'

    active_cards = sum(1 for c in all_cards if c.status == 'Active')
    blocked_cards = sum(1 for c in all_cards if c.status == 'Blocked')

    return render_template(
        'admin-cards.html',
        cards=all_cards,
        active_cards=active_cards,
        blocked_cards=blocked_cards
    )


@app.route('/admin-support', methods=['GET', 'POST'])
@admin_required
def admin_support():
    """Admin Support tickets management page"""
    if request.method == 'POST':
        ticket_id = request.form.get('ticket_id', type=int)
        reply = (request.form.get('admin_reply') or '').strip()
        status = request.form.get('status', 'Resolved')
        ticket = SupportTicket.query.get_or_404(ticket_id) if ticket_id else None
        if status not in {'Open', 'In Progress', 'Resolved', 'Closed'} or len(reply) > 5000:
            flash('Choose a valid ticket status and keep the reply under 5,000 characters.', 'danger')
            return redirect(url_for('admin_support'))
        if ticket:
            ticket.admin_reply = reply or None
            ticket.status = status
            ticket.updated_at = datetime.utcnow()
            _record_admin_action('updated support ticket', 'ticket', ticket.id, status)
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                logger.exception('Unable to update support ticket %s', ticket_id)
                flash('Unable to update the support ticket. Please try again.', 'danger')
                return redirect(url_for('admin_support'))
            flash(f'Ticket {ticket.ticket_reference} updated with response.', 'success')
        return redirect(url_for('admin_support'))

    all_tickets = SupportTicket.query.order_by(SupportTicket.created_at.desc()).all()
    for t in all_tickets:
        u = User.query.get(t.user_id)
        t.customer_name = u.full_name if u else 'Unknown'
        t.customer_email = u.email if u else 'N/A'

    open_tickets = sum(1 for t in all_tickets if t.status == 'Open')
    resolved_tickets = sum(1 for t in all_tickets if t.status in ['Resolved', 'Closed'])

    return render_template(
        'admin-support.html',
        tickets=all_tickets,
        open_tickets=open_tickets,
        resolved_tickets=resolved_tickets
    )


@app.route('/admin-customer/add', methods=['POST'])
@admin_required
def admin_add_customer():
    """Admin action to add a new customer"""
    full_name = (request.form.get('full_name') or '').strip()
    email = (request.form.get('email') or '').strip().lower()
    phone = (request.form.get('phone') or '').strip()
    username = (request.form.get('username') or '').strip().lower()
    password = request.form.get('password') or ''
    account_type = (request.form.get('account_type') or 'Savings').strip()

    if not full_name or len(full_name) > 100 or not username or len(username) > 80:
        flash('Enter a valid full name and username.', 'danger')
        return redirect(url_for('admin_customers'))
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or len(email) > 120:
        flash('Enter a valid email address.', 'danger')
        return redirect(url_for('admin_customers'))
    if len(password) < 8 or account_type not in {'Savings', 'Current'}:
        flash('Use a password of at least 8 characters and select a valid account type.', 'danger')
        return redirect(url_for('admin_customers'))

    if User.query.filter((User.username == username) | (User.email == email)).first():
        flash('Username or Email is already registered.', 'danger')
        return redirect(url_for('admin_customers'))

    new_user = User(
        username=username,
        email=email,
        full_name=full_name,
        phone=phone,
        balance=0,
        is_active=True,
        is_admin=False
    )
    new_user.set_password(password)
    new_user.generate_customer_id()
    account_num = new_user.generate_account_number()

    db.session.add(new_user)
    db.session.flush()

    new_account = Account(
        user_id=new_user.id,
        account_number=account_num,
        account_type=account_type,
        status='Active'
    )
    new_account.generate_ifsc()
    db.session.add(new_account)

    _record_admin_action('created customer', 'customer', new_user.id)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to create customer')
        flash('Unable to create customer. Please check the details and try again.', 'danger')
        return redirect(url_for('admin_customers'))
    flash(f'Customer {full_name} created successfully with Account: {account_num}!', 'success')
    return redirect(url_for('admin_customers'))


@app.route('/admin-customer/<int:user_id>/toggle-status', methods=['POST'])
@admin_required
def admin_toggle_customer(user_id):
    """Toggle customer active status"""
    customer = User.query.get_or_404(user_id)
    if customer.is_admin:
        flash('Administrator accounts cannot be managed as customers.', 'danger')
        return redirect(url_for('admin_customers'))
    customer.is_active = not customer.is_active
    _record_admin_action(
        'changed customer status',
        'customer',
        customer.id,
        'Active' if customer.is_active else 'Inactive'
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update customer status for user id %s', user_id)
        flash('Unable to update customer status. Please try again.', 'danger')
        return redirect(url_for('admin_customers'))
    flash(f"Customer {customer.full_name} is now {'Active' if customer.is_active else 'Inactive'}.", 'info')
    return redirect(url_for('admin_customers'))


@app.route('/admin-customer/<int:user_id>/delete', methods=['POST'])
@admin_required
def admin_delete_customer(user_id):
    """Deactivate customer"""
    customer = User.query.get_or_404(user_id)
    if customer.is_admin:
        flash('Administrator accounts cannot be managed as customers.', 'danger')
        return redirect(url_for('admin_customers'))
    customer.is_active = False
    _record_admin_action('deactivated customer', 'customer', customer.id)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to deactivate customer user id %s', user_id)
        flash('Unable to deactivate customer. Please try again.', 'danger')
        return redirect(url_for('admin_customers'))
    flash(f"Customer {customer.full_name} has been deactivated.", 'warning')
    return redirect(url_for('admin_customers'))


@app.route('/admin-account/add', methods=['POST'])
@admin_required
def admin_add_account():
    """Create account for customer"""
    user_id = request.form.get('user_id', type=int)
    account_type = (request.form.get('account_type') or 'Savings').strip()
    user = User.query.get(user_id)
    if not user or user.is_admin or account_type not in {'Savings', 'Current'}:
        flash('Select a valid customer and account type.', 'danger')
        return redirect(url_for('admin_accounts'))
    acc = Account(
        user_id=user.id,
        account_type=account_type,
        status='Active'
    )
    acc.generate_account_number()
    acc.generate_ifsc()
    db.session.add(acc)
    try:
        db.session.flush()
        _record_admin_action('created account', 'account', acc.id, account_type)
        db.session.commit()
        flash(f'New {account_type} account created for {user.full_name}.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to create account for user id %s', user_id)
        flash('Unable to create account. Please try again.', 'danger')
    return redirect(url_for('admin_accounts'))


@app.route('/admin-account/<int:account_id>/toggle-status', methods=['POST'])
@admin_required
def admin_toggle_account(account_id):
    """Toggle account status"""
    acc = Account.query.get_or_404(account_id)
    if acc.user and acc.user.is_admin:
        flash('Administrator accounts cannot be managed as customer accounts.', 'danger')
        return redirect(url_for('admin_accounts'))
    acc.status = 'Inactive' if acc.status == 'Active' else 'Active'
    _record_admin_action('changed account status', 'account', acc.id, acc.status)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception('Unable to update account status for account id %s', account_id)
        flash('Unable to update account status. Please try again.', 'danger')
        return redirect(url_for('admin_accounts'))
    flash(f'Account {acc.account_number} status updated to {acc.status}.', 'info')
    return redirect(url_for('admin_accounts'))


# ==========================================
# LEGACY PAGE ROUTES
# ==========================================

@app.route('/<page>.html')
def legacy_page(page):
    """Handle legacy .html page requests"""
    page_routes = {
        # User pages
        'index': 'index',
        'homepage': 'homepage',
        'login': 'login',
        'register': 'register',
        'Registration Page': 'register',
        'dashboard': 'dashboard',
        'User Dashboard': 'dashboard',
        'account': 'account',
        'Account Details': 'account',
        'profile': 'profile',
        'Profile Page': 'profile',
        'Profile Edit': 'edit_profile',
        'deposit': 'deposit',
        'Deposit Money': 'deposit',
        'withdraw': 'withdraw',
        'Withdraw Money': 'withdraw',
        'transfer': 'transfer',
        'Transfer Money': 'transfer',
        'transfer-confirmation': 'transfer_confirmation',
        'Transfer Confirmation Page': 'transfer_confirmation',
        'transactions': 'transactions',
        'Transaction History': 'transactions',
        # Admin pages
        'admin-login': 'admin_login',
        'Admin Login': 'admin_login',
        'admin-dashboard': 'admin_dashboard',
        'Admin Dashboard': 'admin_dashboard',
        'admin-accounts': 'admin_accounts',
        'Account Management': 'admin_accounts',
        'admin-customers': 'admin_customers',
        'Customer Management Prompt': 'admin_customers',
        'admin-transactions': 'admin_transactions',
        'Transaction Management': 'admin_transactions',
        'admin-transfers': 'admin_transfers',
        'admin-transfers.html': 'admin_transfers',
        'admin-withdrawals': 'admin_withdrawals',
        'admin-withdrawals.html': 'admin_withdrawals',
        'admin-reports': 'admin_reports',
        'admin-reports.html': 'admin_reports',
        'admin-notifications': 'admin_notifications',
        'admin-notifications.html': 'admin_notifications',
        'admin-settings': 'admin_settings',
        'Admin Settings': 'admin_settings',
        'loans': 'loans',
        'Loans': 'loans',
        'cards': 'cards',
        'Cards': 'cards',
        'statements': 'statements',
        'Statements': 'statements',
        'support': 'support',
        'Support': 'support',
        'settings': 'settings',
        'Settings': 'settings',
        'admin-loans': 'admin_loans',
        'admin-cards': 'admin_cards',
        'admin-support': 'admin_support',
        'admin-deposits': 'admin_deposits',
    }
    endpoint = page_routes.get(page)
    if endpoint:
        return redirect(url_for(endpoint))
    return redirect(url_for('index'))



# Compatibility URL Rules
app.add_url_rule('/admin-help', 'admin_help', lambda: redirect(url_for('admin_support')))
app.add_url_rule('/transaction_management', 'transaction_management', admin_transactions)

# ==========================================
# INIT DATABASE
# ==========================================

def init_db():
    """Create database tables if they don't exist"""
    with app.app_context():
        db.create_all()
        logger.info('Database tables initialized successfully.')
        
        # Auto issue debit cards to active users with accounts
        active_users = User.query.filter_by(is_admin=False).all()
        for u in active_users:
            acc = Account.query.filter_by(user_id=u.id).first()
            if acc:
                card = Card.query.filter_by(user_id=u.id).first()
                if not card:
                    new_c = Card(
                        user_id=u.id,
                        account_id=acc.id,
                        card_number=Card.generate_card_number(),
                        card_holder_name=u.full_name.upper(),
                        card_type='Debit',
                        card_network='Visa',
                        expiry_month=datetime.now().month,
                        expiry_year=datetime.now().year + 5,
                        cvv=Card.generate_cvv(),
                        pin='1234',
                        daily_limit=50000.0,
                        status='Active'
                    )
                    db.session.add(new_c)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logger.exception('Unable to persist startup card records.')
            raise

# ==========================================
# MAIN APPLICATION
# ==========================================

if __name__ == '__main__':
    init_db()
    
    print("\n" + "="*60)
    print("🚀 Starting Flask Banking Management System...")
    print("="*60)
    print("📊 Database: banking_system at localhost")
    print("🌐 Server: http://127.0.0.1:5000")
    print("\n📋 All Routes:")
    print("   ✅ /, /homepage - Home pages")
    print("   ✅ /login - User login")
    print("   ✅ /register - User registration")
    print("   ✅ /admin-login - Admin login")
    print("   ✅ /dashboard - User dashboard")
    print("   ✅ /account - Account details")
    print("   ✅ /profile - User profile")
    print("   ✅ /profile/edit - Edit profile")
    print("   ✅ /deposit - Customer deposit workflow")
    print("   ✅ /admin-deposits - Admin deposit records")
    print("   ✅ /withdraw - Withdraw money")
    print("   ✅ /transfer - Transfer money")
    print("   ✅ /transfer-confirmation - Transfer confirmation")
    print("   ✅ /transactions - Transaction history")
    print("   ✅ /admin-dashboard - Admin dashboard")
    print("   ✅ /admin-accounts - Account management")
    print("   ✅ /admin-customers - Customer management")
    print("   ✅ /admin-transactions - Transaction management")
    print("   ✅ /admin-transfers - Transfer management")
    print("   ✅ /admin-withdrawals - Withdrawal management")
    print("   ✅ /admin-reports - Reports")
    print("   ✅ /admin-notifications - Notifications")
    print("   ✅ /admin-settings - Settings")
    print("="*60)
    print("Press CTRL+C to stop the server.\n")
    
    app.run(debug=app.config['DEBUG'], host='127.0.0.1', port=5000)