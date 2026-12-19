"""Book Me Kenya v1.3.1 — career-neutral booking marketplace (Flask + SQLite).

Run `python app.py` for local development. All bookings use Nairobi time.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
import hmac
import csv
import hashlib
import smtplib
import time
import logging
from email.message import EmailMessage
import io
import json
import os
import ssl
import re
import secrets
import sqlite3
import sys

from flask import (Flask, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for, Response)
from werkzeug.security import check_password_hash, generate_password_hash

HERE = Path(__file__).resolve().parent
if os.environ.get('BOOKME_PRODUCTION') == '1' and not os.environ.get('BOOKME_DB'):
    raise RuntimeError('For production set BOOKME_DB to a persistent path such as /data/bookme_platform.db')
DB_PATH = Path(os.environ.get('BOOKME_DB', str(HERE / 'bookme_platform.db')))
PRODUCTION = os.environ.get('BOOKME_PRODUCTION') == '1'
BASE_URL = os.environ.get('BOOKME_BASE_URL', 'http://127.0.0.1:5000').rstrip('/')
TZ = timezone(timedelta(hours=3), name='EAT')
DAYS = [('0', 'Monday'), ('1', 'Tuesday'), ('2', 'Wednesday'),
        ('3', 'Thursday'), ('4', 'Friday'), ('5', 'Saturday'), ('6', 'Sunday')]
EXAMPLES = ['DJs', 'Musicians', 'Artists', 'Dancers', 'MCs & Hosts',
            'Street Vendors', 'Caterers', 'Barbers', 'Hair Stylists',
            'Makeup Artists', 'Photographers', 'Videographers',
            'Tutors', 'Fitness Coaches', 'Mechanics', 'Electricians',
            'Tailors', 'Event Decorators', 'Cleaners', 'Technicians']
DURATIONS = [30, 60, 90, 120, 180, 240, 360, 480, 600, 720]
MODES = ['At my location', 'I travel to client', 'Online / remote', 'Arrange with client']
SLOT_STEP = 30
MAX_BOOKING_DAYS = 90


if PRODUCTION:
    if not BASE_URL.startswith('https://'):
        raise RuntimeError('BOOKME_BASE_URL must use HTTPS in production')
    if not os.environ.get('BOOKME_SMTP_HOST') or not os.environ.get('BOOKME_FROM_EMAIL'):
        raise RuntimeError('Production requires BOOKME_SMTP_HOST and BOOKME_FROM_EMAIL for verified accounts')


def load_secret():
    if os.environ.get('BOOKME_SECRET_KEY'):
        return os.environ['BOOKME_SECRET_KEY']
    if os.environ.get('BOOKME_PRODUCTION') == '1':
        raise RuntimeError('Set BOOKME_SECRET_KEY for production')
    path = HERE / '.bookme_secret'
    try:
        with path.open('x', encoding='utf-8') as f:
            f.write(secrets.token_urlsafe(48))
    except FileExistsError:
        pass
    return path.read_text(encoding='utf-8').strip()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('BOOKME_PRODUCTION') == '1',
    MAX_CONTENT_LENGTH=64 * 1024,
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)


def now():
    return datetime.now(TZ)


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=15000')
    return conn


@contextmanager
def transaction(immediate=False):
    conn = connect()
    try:
        if immediate:
            conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with transaction() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                passhash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS providers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
                display_name TEXT NOT NULL,
                profession TEXT NOT NULL,
                city TEXT NOT NULL,
                bio TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                show_phone INTEGER NOT NULL DEFAULT 0,
                day_start TEXT NOT NULL DEFAULT '09:00',
                day_end TEXT NOT NULL DEFAULT '18:00',
                workdays TEXT NOT NULL DEFAULT '0,1,2,3,4,5',
                suspended INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS offerings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES providers(id),
                title TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                price_kes INTEGER NOT NULL CHECK(price_kes >= 0),
                duration_min INTEGER NOT NULL CHECK(duration_min BETWEEN 30 AND 720),
                booking_mode TEXT NOT NULL DEFAULT 'Arrange with client',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES providers(id),
                offering_id INTEGER NOT NULL REFERENCES offerings(id),
                customer_id INTEGER NOT NULL REFERENCES users(id),
                booking_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'confirmed', 'declined', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS bookings_provider_date
                ON bookings(provider_id,booking_date,status);
            CREATE INDEX IF NOT EXISTS bookings_customer ON bookings(customer_id);
            CREATE INDEX IF NOT EXISTS offerings_provider ON offerings(provider_id,active);
            CREATE TABLE IF NOT EXISTS blocked_dates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
                blocked_date TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                UNIQUE(provider_id, blocked_date)
            );
            CREATE TABLE IF NOT EXISTS account_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                purpose TEXT NOT NULL CHECK(purpose IN ('verify','reset')),
                token_hash TEXT NOT NULL UNIQUE,
                expires_at INTEGER NOT NULL,
                used_at INTEGER,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS account_tokens_user ON account_tokens(user_id,purpose);
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                is_read INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS notifications_recipient ON notifications(user_id,is_read,id);
            CREATE TABLE IF NOT EXISTS auth_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS auth_attempts_key ON auth_attempts(key_hash,created_at);
            CREATE TABLE IF NOT EXISTS email_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                notification_id INTEGER UNIQUE REFERENCES notifications(id) ON DELETE CASCADE,
                recipient_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending'
                    CHECK(state IN ('pending', 'sending', 'sent', 'failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                reserved_at INTEGER,
                sent_at INTEGER,
                last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS email_queue_state ON email_queue(state,id);
            CREATE TABLE IF NOT EXISTS booking_reminders (
                booking_id INTEGER PRIMARY KEY REFERENCES bookings(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS privacy_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                request_kind TEXT NOT NULL CHECK(request_kind IN ('delete_account')),
                details TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open','acknowledged')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS privacy_requests_status ON privacy_requests(status,id);
            CREATE TABLE IF NOT EXISTS profile_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES providers(id),
                reporter_id INTEGER NOT NULL REFERENCES users(id),
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','reviewed')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(provider_id, reporter_id)
            );
        ''')
        columns = {r['name'] for r in db.execute('PRAGMA table_info(providers)')}
        if 'suspended' not in columns:
            db.execute('ALTER TABLE providers ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0')
        user_cols = {r['name'] for r in db.execute('PRAGMA table_info(users)')}
        if 'email_verified' not in user_cols:
            db.execute('ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0')
        if 'suspended' not in user_cols:
            db.execute('ALTER TABLE users ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0')
        if 'session_version' not in user_cols:
            db.execute('ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0')
        if 'email_bookings' not in user_cols:
            db.execute('ALTER TABLE users ADD COLUMN email_bookings INTEGER NOT NULL DEFAULT 1')
        pro_cols = {r['name'] for r in db.execute('PRAGMA table_info(providers)')}
        if 'profile_reviewed' not in pro_cols:
            db.execute('ALTER TABLE providers ADD COLUMN profile_reviewed INTEGER NOT NULL DEFAULT 0')


@app.after_request
def response_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['X-Frame-Options'] = 'DENY'
    if request.path in ('/dashboard', '/admin', '/notifications') or request.path.startswith(('/account/', '/admin/', '/privacy/export')):
        response.headers['Cache-Control'] = 'no-store'
    return response


def person():
    if not session.get('uid'):
        return None
    if not hasattr(g, 'person'):
        with transaction() as db:
            g.person = db.execute('SELECT * FROM users WHERE id=?',
                                  (session['uid'],)).fetchone()
    if g.person and (g.person['suspended'] or session.get('sv', 0) != g.person['session_version']):
        session.clear()
        g.person = None
    return g.person


@app.context_processor
def inject():
    if '_csrf' not in session:
        session['_csrf'] = secrets.token_urlsafe(32)
    return {'me': person(), 'csrf': session['_csrf'], 'example_jobs': EXAMPLES,
            'year': now().year, 'days_list': DAYS}


@app.before_request
def validate_csrf():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        # Daraja cannot supply our browser CSRF token. Callback is protected by
        # an unguessable URL token; it only records UNVERIFIED sandbox reports.
        if request.endpoint == 'stk_sandbox_callback.receive':
            return
        sent = request.form.get('_csrf') or request.headers.get('X-CSRF-Token') or ''
        expected = session.get('_csrf')
        # Missing tokens must never count as a matching pair.
        if not sent or not expected or not hmac.compare_digest(sent, expected):
            abort(400, description='The form expired. Refresh the page and try again.')


def must_login(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not person():
            flash('Sign in to continue.', 'info')
            return redirect(url_for('login'))
        return view(*a, **kw)
    return wrapped


def require_verified():
    user = person()
    if not user:
        return redirect(url_for('login'))
    if not user['email_verified']:
        flash('Verify your email before publishing services or booking. See Account security.', 'error')
        return redirect(url_for('account_security'))
    return None


def notify(db, uid, title, body):
    # In-app notifications always work without SMTP.
    title = title[:100]
    body = body[:400]
    row = db.execute('INSERT INTO notifications(user_id,title,body) VALUES(?,?,?)',
                     (uid, title, body))
    user = db.execute('SELECT email,email_verified,email_bookings,suspended FROM users WHERE id=?',
                      (uid,)).fetchone()
    if (user and user['email_verified'] and user['email_bookings'] and
            not user['suspended']):
        db.execute('''INSERT INTO email_queue
            (recipient_user_id,notification_id,recipient_email,subject,body)
            VALUES(?,?,?,?,?)''',
            (uid, row.lastrowid, user['email'], 'Book Me Kenya: ' + title, body +
             '\n\nSign in to Book Me Kenya to see the details. Never share your password.'))


def mail_transport(recipient, subject, body):
    host = os.environ.get('BOOKME_SMTP_HOST')
    sender = os.environ.get('BOOKME_FROM_EMAIL')
    if not host or not sender:
        raise RuntimeError('Set BOOKME_SMTP_HOST and BOOKME_FROM_EMAIL first')
    mode = os.environ.get('BOOKME_SMTP_MODE', 'starttls').lower()
    if mode not in ('ssl', 'starttls'):
        raise ValueError('BOOKME_SMTP_MODE must be ssl or starttls')
    port = int(os.environ.get('BOOKME_SMTP_PORT', '465' if mode == 'ssl' else '587'))
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = sender
    msg['To'] = recipient
    msg.set_content(body)
    if mode == 'ssl':
        server = smtplib.SMTP_SSL(host, port, timeout=12, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(host, port, timeout=12)
    with server as smtp:
        if mode == 'starttls':
            smtp.starttls(context=ssl.create_default_context())
        username = os.environ.get('BOOKME_SMTP_USER')
        password = os.environ.get('BOOKME_SMTP_PASSWORD')
        if username and password:
            smtp.login(username, password)
        smtp.send_message(msg)


def send_pending_emails(limit=30):
    '''Run this as a separate command; no emails are sent from web requests.'''
    if not os.environ.get('BOOKME_SMTP_HOST') or not os.environ.get('BOOKME_FROM_EMAIL'):
        print('SMTP not configured. Emails remain queued; notifications are visible in dashboards.')
        return 0
    sent = 0
    for _ in range(limit):
        with transaction(immediate=True) as db:
            ts = int(time.time())
            # Reclaim deliveries interrupted more than 20 minutes ago.
            row = db.execute('''SELECT q.* FROM email_queue q JOIN users u ON u.id=q.recipient_user_id
                WHERE (q.state='pending' OR (q.state='sending' AND q.reserved_at < ?))
                AND q.attempts < 3 AND u.email_verified=1 AND u.email_bookings=1
                AND u.suspended=0 ORDER BY q.id ASC LIMIT 1''', (ts-1200,)).fetchone()
            if not row:
                break
            db.execute('''UPDATE email_queue SET state='sending', attempts=attempts+1,
                reserved_at=? WHERE id=?''', (ts,row['id']))
        try:
            mail_transport(row['recipient_email'], row['subject'], row['body'])
        except Exception as exc:
            logging.warning('Email job %s delivery failed: %s', row['id'], type(exc).__name__)
            with transaction(immediate=True) as db:
                state = 'failed' if row['attempts'] + 1 >= 3 else 'pending'
                db.execute('UPDATE email_queue SET state=?,last_error=? WHERE id=?',
                           (state,type(exc).__name__,row['id']))
        else:
            with transaction(immediate=True) as db:
                db.execute('UPDATE email_queue SET state=?,sent_at=?,last_error=? WHERE id=?',
                           ('sent',int(time.time()),'',row['id']))
            sent += 1
    print(f'Email worker finished. Delivered {sent} messages.')
    return sent


def create_booking_reminders():
    '''Queue one reminder per confirmed booking when it is within 24h.'''
    current = now()
    count = 0
    with transaction(immediate=True) as db:
        rows = db.execute('''SELECT b.id,b.booking_date,b.start_time,b.customer_id,p.user_id AS owner_id,
               o.title AS offering_title
               FROM bookings b JOIN providers p ON p.id=b.provider_id
               JOIN offerings o ON o.id=b.offering_id
               WHERE b.status='confirmed' AND b.booking_date BETWEEN ? AND ?
               LIMIT 500''', (current.date().isoformat(),
                              (current.date()+timedelta(days=1)).isoformat())).fetchall()
        for booking in rows:
            appointment = datetime.fromisoformat(
                booking['booking_date'] + 'T' + booking['start_time']).replace(tzinfo=TZ)
            if not timedelta(0) < (appointment-current) <= timedelta(hours=24):
                continue
            inserted = db.execute('INSERT OR IGNORE INTO booking_reminders(booking_id) VALUES(?)',
                                  (booking['id'],))
            if not inserted.rowcount:
                continue
            description = (f'{booking["offering_title"]} is scheduled for '
                           f'{booking["booking_date"]} at {booking["start_time"]} EAT.')
            notify(db, booking['customer_id'], 'Appointment reminder', description)
            if booking['owner_id'] != booking['customer_id']:
                notify(db, booking['owner_id'], 'Appointment reminder', description)
            count += 1
    print(f'Queued reminders for {count} confirmed bookings.')
    return count


def rate_limited(db, key, limit, seconds):
    key_hash = hashlib.sha256(key.encode('utf-8')).hexdigest()
    ts = int(time.time())
    db.execute('DELETE FROM auth_attempts WHERE created_at < ?', (ts-86400,))
    count = db.execute('SELECT COUNT(*) FROM auth_attempts WHERE key_hash=? AND created_at>=?',
                       (key_hash, ts-seconds)).fetchone()[0]
    if count >= limit:
        return True
    db.execute('INSERT INTO auth_attempts(key_hash,created_at) VALUES(?,?)', (key_hash, ts))
    return False


def make_token(db, uid, purpose, lifetime=1800):
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    db.execute('DELETE FROM account_tokens WHERE user_id=? AND purpose=?', (uid,purpose))
    db.execute('INSERT INTO account_tokens(user_id,purpose,token_hash,expires_at,created_at) VALUES(?,?,?,?,?)',
               (uid, purpose, digest, int(time.time())+lifetime, int(time.time())))
    return raw


def send_account_email(email, purpose, token):
    path = url_for('verify_email', token=token) if purpose == 'verify' else url_for('reset_password', token=token)
    link = BASE_URL + path
    subject = 'Verify your Book Me Kenya email' if purpose == 'verify' else 'Reset your Book Me Kenya password'
    body = ('Open the link to verify your email. It expires in 24 hours:' if purpose == 'verify'
            else 'Open the link to reset your password. It expires in 30 minutes:')
    message = f'{body}\n\n{link}\n\nIf you did not request this, ignore this message.'
    host = os.environ.get('BOOKME_SMTP_HOST')
    if not host:
        if PRODUCTION:
            logging.error('Production mail is not configured')
            return False
        print('\n[LOCAL DEVELOPMENT EMAIL] ' + subject + ' to ' + email + '\n' + message + '\n', flush=True)
        return True
    try:
        mail_transport(email, subject, message)
        return True
    except (OSError, RuntimeError, smtplib.SMTPException, ValueError):
        logging.exception('Account email delivery failed')
        return False


def provider_for_user(db, uid):
    return db.execute('SELECT * FROM providers WHERE user_id=?', (uid,)).fetchone()


def cleaned(value, maxlen=150):
    return (value or '').strip()[:maxlen]


def phone_valid(phone):
    return not phone or bool(re.fullmatch(r'(?:\+254|0)[17]\d{8}', phone))


def min_of(hhmm):
    hh, mm = map(int, hhmm.split(':'))
    return hh * 60 + mm


def hour_of(minute):
    return f'{minute // 60:02d}:{minute % 60:02d}'


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def opening_times_valid(start, end):
    try:
        return (re.fullmatch(r'\d{2}:\d{2}', start) and
                re.fullmatch(r'\d{2}:\d{2}', end) and
                0 <= min_of(start) < 1440 and 0 < min_of(end) <= 1440 and
                min_of(end) - min_of(start) >= 30 and
                min_of(start) % 30 == 0 and min_of(end) % 30 == 0)
    except ValueError:
        return False


def available(db, provider, offering, chosen):
    if not chosen or chosen < now().date() or chosen > now().date() + timedelta(days=MAX_BOOKING_DAYS):
        return []
    if str(chosen.weekday()) not in provider['workdays'].split(','):
        return []
    provider_id = provider['provider_id'] if 'provider_id' in provider.keys() else provider['id']
    if db.execute('SELECT 1 FROM blocked_dates WHERE provider_id=? AND blocked_date=?',
                  (provider_id, chosen.isoformat())).fetchone():
        return []
    start = min_of(provider['day_start'])
    end = min_of(provider['day_end'])
    duration = offering['duration_min']
    conflicts = db.execute('''
        SELECT start_time, end_time FROM bookings
        WHERE provider_id=? AND booking_date=? AND status IN ('pending','confirmed')
    ''', (provider_id, chosen.isoformat())).fetchall()
    taken = [(min_of(b['start_time']), min_of(b['end_time'])) for b in conflicts]
    slots = []
    for minute in range(start, end-duration+1, SLOT_STEP):
        candidate = datetime.combine(chosen, datetime.min.time(), tzinfo=TZ) + timedelta(minutes=minute)
        if candidate <= now():
            continue
        if any(minute < finish and minute + duration > beginning for beginning, finish in taken):
            continue
        slots.append(hour_of(minute))
    return slots


def get_offering(db, oid):
    return db.execute('''
        SELECT o.*, p.display_name, p.profession, p.city, p.user_id,
               p.day_start, p.day_end, p.workdays
        FROM offerings o JOIN providers p ON p.id=o.provider_id
        JOIN users u ON u.id=p.user_id AND u.suspended=0 AND u.email_verified=1
        WHERE o.id=? AND o.active=1 AND p.suspended=0
    ''', (oid,)).fetchone()


@app.route('/')
def home():
    with transaction() as db:
        pros = db.execute('''
            SELECT p.*, MIN(o.price_kes) AS from_price, COUNT(o.id) AS offers
            FROM providers p JOIN users u ON u.id=p.user_id AND u.suspended=0 AND u.email_verified=1
            JOIN offerings o ON o.provider_id=p.id AND o.active=1
            WHERE p.suspended=0
            GROUP BY p.id ORDER BY p.id DESC LIMIT 8
        ''').fetchall()
    return render_template('home.html', pros=pros)


@app.route('/explore')
def explore():
    query = cleaned(request.args.get('q'), 70)
    city = cleaned(request.args.get('city'), 70)
    conditions = ['o.active=1', 'p.suspended=0', 'u.suspended=0', 'u.email_verified=1']
    args = []
    if query:
        conditions.append('(p.display_name LIKE ? OR p.profession LIKE ? OR p.bio LIKE ? OR o.title LIKE ?)')
        args.extend(['%' + query + '%'] * 4)
    if city:
        conditions.append('p.city LIKE ?')
        args.append('%' + city + '%')
    sql = '''SELECT DISTINCT p.*, (SELECT MIN(price_kes) FROM offerings
             WHERE provider_id=p.id AND active=1) AS from_price
             FROM providers p JOIN users u ON u.id=p.user_id JOIN offerings o ON o.provider_id=p.id
             WHERE ''' + ' AND '.join(conditions) + ' ORDER BY p.id DESC LIMIT 100'
    with transaction() as db:
        pros = db.execute(sql, args).fetchall()
    return render_template('explore.html', pros=pros, q=query, city=city)


@app.route('/pro/<int:pid>')
def pro(pid):
    with transaction() as db:
        profile = db.execute('''SELECT p.* FROM providers p JOIN users u ON u.id=p.user_id
                         WHERE p.id=? AND u.suspended=0 AND u.email_verified=1''', (pid,)).fetchone()
        if not profile or profile['suspended']:
            abort(404)
        offers = db.execute('SELECT * FROM offerings WHERE provider_id=? AND active=1 ORDER BY id DESC',
                            (pid,)).fetchall()
    return render_template('pro.html', p=profile, offers=offers)


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if person():
        return redirect(url_for('dashboard'))
    as_pro = request.values.get('as_pro') == '1'
    if request.method == 'POST':
        name = cleaned(request.form.get('name'), 80)
        email = cleaned(request.form.get('email'), 180).casefold()
        password = request.form.get('password', '')
        if len(name) < 2 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
            flash('Enter your name and a valid email.', 'error')
        elif not (10 <= len(password) <= 128):
            flash('Choose a password of at least 10 characters.', 'error')
        else:
            try:
                with transaction() as db:
                    cursor = db.execute('INSERT INTO users(name,email,passhash) VALUES(?,?,?)',
                                        (name, email, generate_password_hash(password)))
                    uid = cursor.lastrowid
                session.clear()
                session['uid'] = uid
                session['sv'] = 0
                session['_csrf'] = secrets.token_urlsafe(32)
                with transaction() as db:
                    token = make_token(db, uid, 'verify', lifetime=86400)
                delivered = send_account_email(email, 'verify', token)
                if delivered:
                    flash('Account created! Verify your email before making bookings or listing services. In local development, the link appears in your VS Code terminal.', 'info')
                else:
                    flash('Account created. The verification email could not be delivered; try resending it from Account security.', 'error')
                return redirect(url_for('account_security'))
            except sqlite3.IntegrityError:
                flash('An account with that email already exists.', 'error')
    return render_template('auth.html', mode='signup', as_pro=as_pro)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if person():
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = cleaned(request.form.get('email'), 180).casefold()
        password = request.form.get('password', '')
        ip = request.remote_addr or 'unknown'
        with transaction(immediate=True) as db:
            blocked = (rate_limited(db, 'login-ip:'+ip, 30, 900) or
                       rate_limited(db, 'login-account:'+ip+':'+email, 8, 900))
            user = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        if blocked:
            flash('Too many sign-in attempts. Try again later.', 'error')
            return render_template('auth.html', mode='login'), 429
        if user and not user['suspended'] and check_password_hash(user['passhash'], password):
            session.clear()
            session['uid'] = user['id']
            session['sv'] = user['session_version']
            session['_csrf'] = secrets.token_urlsafe(32)
            return redirect(url_for('dashboard'))
        flash('Incorrect email or password.', 'error')
    return render_template('auth.html', mode='login')


@app.route('/account/security')
@must_login
def account_security():
    return render_template('account_security.html')


@app.route('/account/notifications', methods=['POST'])
@must_login
def account_notifications():
    enabled = 1 if request.form.get('email_bookings') == 'on' else 0
    with transaction() as db:
        db.execute('UPDATE users SET email_bookings=? WHERE id=?',
                   (enabled, person()['id']))
        if not enabled:
            db.execute("DELETE FROM email_queue WHERE recipient_user_id=? AND state IN ('pending','sending')",
                       (person()['id'],))
    if hasattr(g, 'person'):
        delattr(g, 'person')
    flash('Email preference updated. In-app notifications are always available.', 'success')
    return redirect(url_for('account_security'))


@app.route('/privacy/export')
@must_login
def privacy_export():
    uid = person()['id']
    with transaction() as db:
        account = db.execute('SELECT id,name,email,email_verified,created_at FROM users WHERE id=?',
                             (uid,)).fetchone()
        profile = db.execute('SELECT * FROM providers WHERE user_id=?', (uid,)).fetchone()
        offers = db.execute('''SELECT o.* FROM offerings o JOIN providers p ON p.id=o.provider_id
                WHERE p.user_id=?''', (uid,)).fetchall()
        made = db.execute('''SELECT b.id,b.booking_date,b.start_time,b.end_time,b.note,b.status,
            o.title AS offering,p.display_name AS professional
            FROM bookings b JOIN offerings o ON o.id=b.offering_id
            JOIN providers p ON p.id=b.provider_id WHERE b.customer_id=?''', (uid,)).fetchall()
        received = db.execute('''SELECT b.id,b.booking_date,b.start_time,b.end_time,b.note,b.status,
            o.title AS offering FROM bookings b JOIN providers p ON p.id=b.provider_id
            JOIN offerings o ON o.id=b.offering_id WHERE p.user_id=?''', (uid,)).fetchall()
        messages = db.execute('SELECT title,body,created_at FROM notifications WHERE user_id=?',
                              (uid,)).fetchall()
    data = {
        'account': dict(account),
        'professional_profile': dict(profile) if profile else None,
        'offerings': [dict(r) for r in offers],
        'bookings_made': [dict(r) for r in made],
        'bookings_received': [dict(r) for r in received],
        'notifications': [dict(r) for r in messages],
        'exported_at': now().isoformat(),
        'explanation': 'Private account export. Does not include other users personal contact details.'
    }
    response = Response(json.dumps(data, ensure_ascii=False, indent=2),
                        mimetype='application/json')
    response.headers['Content-Disposition'] = 'attachment; filename="bookme_my_data.json"'
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/privacy/request-deletion', methods=['POST'])
@must_login
def privacy_delete_request():
    explanation = cleaned(request.form.get('details'), 300)
    with transaction(immediate=True) as db:
        existing = db.execute('''SELECT 1 FROM privacy_requests
            WHERE user_id=? AND request_kind='delete_account' AND status='open' ''',
            (person()['id'],)).fetchone()
        if not existing:
            db.execute('''INSERT INTO privacy_requests(user_id,request_kind,details)
                VALUES(?,?,?)''', (person()['id'],'delete_account',explanation))
    flash('Deletion request received for administrator review. Your account has NOT been deleted.', 'info')
    return redirect(url_for('account_security'))


@app.route('/privacy')
def privacy_page():
    return render_template('privacy.html')


@app.route('/terms')
def terms_page():
    return render_template('terms.html')


@app.route('/account/resend-verification', methods=['POST'])
@must_login
def resend_verification():
    if person()['email_verified']:
        flash('Your email is already verified.', 'success')
        return redirect(url_for('account_security'))
    with transaction(immediate=True) as db:
        limited = rate_limited(db, 'verify-resend:'+str(person()['id']), 3, 3600)
        if not limited:
            token = make_token(db, person()['id'], 'verify', lifetime=86400)
    if limited:
        flash('Too many verification requests. Try again later.', 'error')
    elif send_account_email(person()['email'], 'verify', token):
        flash('Verification link generated. Check your email or, for local testing, the VS Code terminal.', 'info')
    else:
        flash('Could not send verification email. Check mail settings.', 'error')
    return redirect(url_for('account_security'))


@app.route('/account/verify/<token>', methods=['GET', 'POST'])
def verify_email(token):
    if len(token) > 180:
        abort(404)
    if request.method == 'POST':
        digest = hashlib.sha256(token.encode()).hexdigest()
        with transaction(immediate=True) as db:
            row = db.execute('SELECT * FROM account_tokens WHERE purpose=? AND token_hash=? AND used_at IS NULL AND expires_at>=?',
                             ('verify', digest, int(time.time()))).fetchone()
            if row:
                db.execute('UPDATE users SET email_verified=1 WHERE id=?', (row['user_id'],))
                db.execute('UPDATE account_tokens SET used_at=? WHERE id=?', (int(time.time()),row['id']))
                flash('Email verified! You can now book or list services.', 'success')
                return redirect(url_for('dashboard' if person() else 'login'))
        flash('That link expired or was already used. Request another.', 'error')
    return render_template('token_action.html', kind='verify', token=token)


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = cleaned(request.form.get('email'), 180).casefold()
        ip = request.remote_addr or 'unknown'
        with transaction(immediate=True) as db:
            limited = (rate_limited(db, 'reset-ip:'+ip, 12, 3600) or
                       rate_limited(db, 'reset-email:'+email, 3, 3600))
            user = db.execute('SELECT id,email FROM users WHERE email=? AND suspended=0', (email,)).fetchone()
            token = make_token(db, user['id'], 'reset') if user and not limited else None
        if token:
            send_account_email(user['email'], 'reset', token)
        flash('If that account exists and requests are allowed, a reset link has been generated. In local development, check your VS Code terminal.', 'info')
        return redirect(url_for('login'))
    return render_template('forgot_password.html')


@app.route('/account/reset/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if len(token) > 180:
        abort(404)
    if request.method == 'POST':
        password = request.form.get('password', '')
        if len(password) < 10 or len(password) > 128:
            flash('Choose a password of 10–128 characters.', 'error')
        else:
            digest = hashlib.sha256(token.encode()).hexdigest()
            with transaction(immediate=True) as db:
                row = db.execute('SELECT * FROM account_tokens WHERE purpose=? AND token_hash=? AND used_at IS NULL AND expires_at>=?',
                                 ('reset',digest,int(time.time()))).fetchone()
                if row:
                    db.execute('UPDATE users SET passhash=?,session_version=session_version+1 WHERE id=?',
                               (generate_password_hash(password),row['user_id']))
                    db.execute('UPDATE account_tokens SET used_at=? WHERE id=?', (int(time.time()), row['id']))
                    db.execute('DELETE FROM account_tokens WHERE user_id=? AND purpose=? AND id<>?',
                               (row['user_id'],'reset',row['id']))
                    session.clear()
                    flash('Password changed. Sign in with the new password.', 'success')
                    return redirect(url_for('login'))
            flash('That link expired or was already used. Request a new one.', 'error')
    return render_template('token_action.html', kind='reset', token=token)


@app.route('/notifications/mark-read', methods=['POST'])
@must_login
def notifications_mark_read():
    with transaction() as db:
        db.execute('UPDATE notifications SET is_read=1 WHERE user_id=?', (person()['id'],))
    return redirect(url_for('dashboard'))


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('You are signed out.', 'success')
    return redirect(url_for('home'))


@app.route('/dashboard')
@must_login
def dashboard():
    with transaction() as db:
        notifications = db.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 12',
                                   (person()['id'],)).fetchall()
        profile = provider_for_user(db, person()['id'])
        offers = []
        received = []
        blocked_dates = []
        if profile:
            offers = db.execute('SELECT * FROM offerings WHERE provider_id=? ORDER BY id DESC',
                                (profile['id'],)).fetchall()
            blocked_dates = db.execute('SELECT * FROM blocked_dates WHERE provider_id=? AND blocked_date>=? ORDER BY blocked_date',
                                       (profile['id'], now().date().isoformat())).fetchall()
            received = db.execute('''
                SELECT b.*, o.title AS service_title, u.name AS customer_name, u.email AS customer_email
                FROM bookings b JOIN offerings o ON b.offering_id=o.id
                JOIN users u ON u.id=b.customer_id
                WHERE b.provider_id=? ORDER BY b.booking_date DESC, b.start_time DESC LIMIT 100
            ''', (profile['id'],)).fetchall()
        mine = db.execute('''
            SELECT b.*, o.title AS service_title, p.display_name, p.city, p.id AS public_provider_id
            FROM bookings b JOIN offerings o ON o.id=b.offering_id
            JOIN providers p ON p.id=b.provider_id
            WHERE b.customer_id=? ORDER BY b.booking_date DESC, b.start_time DESC LIMIT 100
        ''', (person()['id'],)).fetchall()
    return render_template('dashboard.html', profile=profile, offers=offers, notifications=notifications,
                           received=received, mine=mine, blocked_dates=blocked_dates,
                           today=now().date().isoformat(),
                           last_day=(now().date()+timedelta(days=365)).isoformat())


@app.route('/availability/block', methods=['POST'])
@must_login
def block_day():
    chosen = parse_date(request.form.get('blocked_date'))
    note = cleaned(request.form.get('note'), 100)
    if chosen is None or not (now().date() <= chosen <= now().date() + timedelta(days=365)):
        flash('Choose a valid date in the next year.', 'error')
        return redirect(url_for('dashboard'))
    with transaction(immediate=True) as db:
        profile = provider_for_user(db, person()['id'])
        if not profile:
            abort(403)
        existing = db.execute('''SELECT 1 FROM bookings WHERE provider_id=? AND booking_date=?
            AND status IN ('pending','confirmed') LIMIT 1''',
            (profile['id'], chosen.isoformat())).fetchone()
        if existing:
            flash('Active bookings exist on this date. Resolve them before blocking it.', 'error')
        else:
            db.execute('INSERT OR IGNORE INTO blocked_dates(provider_id, blocked_date, note) VALUES(?,?,?)',
                       (profile['id'], chosen.isoformat(), note))
            flash('Date blocked from new bookings.', 'success')
    return redirect(url_for('dashboard'))


@app.route('/availability/<int:blocked_id>/remove', methods=['POST'])
@must_login
def unblock_day(blocked_id):
    with transaction(immediate=True) as db:
        db.execute('DELETE FROM blocked_dates WHERE id=? AND provider_id IN '
                   '(SELECT id FROM providers WHERE user_id=?)',
                   (blocked_id, person()['id']))
    flash('Date unblocked.', 'success')
    return redirect(url_for('dashboard'))


@app.route('/dashboard/export.csv')
@must_login
def export_bookings():
    with transaction() as db:
        profile = provider_for_user(db, person()['id'])
        if not profile:
            abort(403)
        bookings = db.execute('''SELECT b.booking_date,b.start_time,b.end_time,b.status,
            o.title AS offering,u.name AS customer,u.email AS customer_email,b.note
            FROM bookings b JOIN offerings o ON o.id=b.offering_id
            JOIN users u ON u.id=b.customer_id
            WHERE b.provider_id=? ORDER BY b.booking_date DESC, b.start_time DESC''',
            (profile['id'],)).fetchall()
    def safe(value):
        text = str(value or '')
        return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date', 'Start', 'End', 'Status', 'Offering', 'Customer', 'Customer email', 'Note'])
    for booking in bookings:
        writer.writerow([safe(value) for value in booking])
    from flask import Response
    return Response('\ufeff' + output.getvalue(), mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="bookme_bookings.csv"',
                             'Cache-Control': 'no-store'})


@app.route('/become-pro', methods=['GET', 'POST'])
@must_login
def become_pro():
    redirect_to = require_verified()
    if redirect_to:
        return redirect_to
    with transaction() as db:
        profile = provider_for_user(db, person()['id'])
    if request.method == 'POST':
        display = cleaned(request.form.get('display_name'), 90)
        profession = cleaned(request.form.get('profession'), 100)
        city = cleaned(request.form.get('city'), 75)
        bio = cleaned(request.form.get('bio'), 1000)
        phone = re.sub(r'[\s-]', '', request.form.get('phone', ''))
        show_phone = 1 if request.form.get('show_phone') == 'on' else 0
        start = request.form.get('day_start', '09:00')
        end = request.form.get('day_end', '18:00')
        weekdays = sorted(set(request.form.getlist('workdays')))
        if (len(display) < 2 or len(profession) < 2 or len(city) < 2):
            flash('Enter a display name, your career or profession, and city.', 'error')
        elif not phone_valid(phone):
            flash('Enter a Kenyan phone number or leave it blank.', 'error')
        elif not opening_times_valid(start, end) or not weekdays or any(d not in dict(DAYS) for d in weekdays):
            flash('Choose valid working hours and at least one working day.', 'error')
        else:
            with transaction() as db:
                values = (display, profession, city, bio, phone, show_phone,
                          start, end, ','.join(weekdays))
                if profile:
                    db.execute('''UPDATE providers SET display_name=?,profession=?,city=?,bio=?,
                        phone=?,show_phone=?,day_start=?,day_end=?,workdays=?,profile_reviewed=0 WHERE user_id=?''',
                               (*values, person()['id']))
                else:
                    db.execute('''INSERT INTO providers(user_id,display_name,profession,city,bio,
                        phone,show_phone,day_start,day_end,workdays) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                               (person()['id'], *values))
            flash('Your professional profile is saved. Add a bookable service next.', 'success')
            return redirect(url_for('dashboard' if profile else 'new_offer'))
    return render_template('become_pro.html', profile=profile)


def offer_form_values():
    title = cleaned(request.form.get('title'), 100)
    details = cleaned(request.form.get('details'), 1000)
    try:
        price = int(request.form.get('price_kes', '-1'))
        duration = int(request.form.get('duration_min', '0'))
    except ValueError:
        price, duration = -1, 0
    booking_mode = request.form.get('booking_mode', 'Arrange with client')
    return title, details, price, duration, booking_mode


@app.route('/offer/new', methods=['GET', 'POST'])
@must_login
def new_offer():
    redirect_to = require_verified()
    if redirect_to:
        return redirect_to
    with transaction() as db:
        profile = provider_for_user(db, person()['id'])
    if not profile:
        flash('Create your professional profile first.', 'info')
        return redirect(url_for('become_pro'))
    if request.method == 'POST':
        title, details, price, duration, booking_mode = offer_form_values()
        if len(title) < 3 or not (0 <= price <= 10000000) or duration not in DURATIONS or booking_mode not in MODES:
            flash('Enter a service name, a valid KSh price and duration.', 'error')
        else:
            with transaction() as db:
                db.execute('''INSERT INTO offerings(provider_id,title,details,price_kes,duration_min,booking_mode)
                              VALUES(?,?,?,?,?,?)''', (profile['id'], title, details, price, duration, booking_mode))
            flash('Your service is live and bookable!', 'success')
            return redirect(url_for('dashboard'))
    return render_template('offer_form.html', offer=None, durations=DURATIONS, modes=MODES)


@app.route('/offer/<int:oid>/edit', methods=['GET', 'POST'])
@must_login
def edit_offer(oid):
    redirect_to = require_verified()
    if redirect_to:
        return redirect_to
    with transaction() as db:
        offer = db.execute('''SELECT o.* FROM offerings o JOIN providers p ON p.id=o.provider_id
                               WHERE o.id=? AND p.user_id=?''', (oid, person()['id'])).fetchone()
    if not offer:
        abort(404)
    if request.method == 'POST':
        title, details, price, duration, booking_mode = offer_form_values()
        if len(title) < 3 or not (0 <= price <= 10000000) or duration not in DURATIONS or booking_mode not in MODES:
            flash('Enter a service name, a valid price and duration.', 'error')
        else:
            with transaction() as db:
                db.execute('''UPDATE offerings SET title=?,details=?,price_kes=?,duration_min=?,booking_mode=?
                              WHERE id=?''', (title, details, price, duration, booking_mode, oid))
            flash('Service updated.', 'success')
            return redirect(url_for('dashboard'))
    return render_template('offer_form.html', offer=offer, durations=DURATIONS, modes=MODES)


@app.route('/offer/<int:oid>/toggle', methods=['POST'])
@must_login
def toggle_offer(oid):
    redirect_to = require_verified()
    if redirect_to:
        return redirect_to
    with transaction(immediate=True) as db:
        offer = db.execute('''SELECT o.id FROM offerings o JOIN providers p ON p.id=o.provider_id
                              WHERE o.id=? AND p.user_id=?''', (oid, person()['id'])).fetchone()
        if not offer:
            abort(404)
        db.execute('UPDATE offerings SET active=1-active WHERE id=?', (oid,))
    flash('Listing visibility updated. Existing bookings remain unchanged.', 'success')
    return redirect(url_for('dashboard'))


@app.route('/slots/<int:oid>')
def slots(oid):
    chosen = parse_date(request.args.get('date'))
    with transaction() as db:
        offer = get_offering(db, oid)
        if not offer:
            abort(404)
        return jsonify({'slots': available(db, offer, offer, chosen), 'timezone': 'Africa/Nairobi'})


@app.route('/book/<int:oid>', methods=['GET', 'POST'])
@must_login
def book(oid):
    redirect_to = require_verified()
    if redirect_to:
        return redirect_to
    with transaction() as db:
        offer = get_offering(db, oid)
    if not offer:
        abort(404)
    if offer['user_id'] == person()['id']:
        flash('You cannot book your own service.', 'error')
        return redirect(url_for('pro', pid=offer['provider_id']))
    if request.method == 'POST':
        chosen = parse_date(request.form.get('booking_date'))
        at = request.form.get('start_time', '')
        note = cleaned(request.form.get('note'), 500)
        try:
            with transaction(immediate=True) as db:
                fresh_offer = get_offering(db, oid)
                if not fresh_offer or at not in available(db, fresh_offer, fresh_offer, chosen):
                    flash('That slot is unavailable. Pick another time.', 'error')
                else:
                    end = hour_of(min_of(at) + fresh_offer['duration_min'])
                    db.execute('''INSERT INTO bookings(provider_id,offering_id,customer_id,
                        booking_date,start_time,end_time,note) VALUES(?,?,?,?,?,?,?)''',
                        (offer['provider_id'], oid, person()['id'],
                         chosen.isoformat(), at, end, note))
                    notify(db, fresh_offer['user_id'], 'New booking request',
                           f'{person()["name"]} requested {fresh_offer["title"]} for {chosen.isoformat()} at {at} EAT.')
                    notify(db, person()['id'], 'Request sent',
                           f'You requested {fresh_offer["title"]} on {chosen.isoformat()} at {at} EAT.')
                    flash('Booking request sent! The professional can confirm it in their dashboard.', 'success')
                    return redirect(url_for('dashboard'))
        except sqlite3.OperationalError:
            flash('The system was busy. Please try again.', 'error')
    return render_template('book.html', offer=offer, today=now().date().isoformat(),
                           max_date=(now().date()+timedelta(days=MAX_BOOKING_DAYS)).isoformat())


@app.route('/booking/<int:bid>/<action>', methods=['POST'])
@must_login
def change_booking(bid, action):
    if action not in ('confirm', 'decline', 'cancel'):
        abort(404)
    with transaction(immediate=True) as db:
        b = db.execute('''SELECT b.*, p.user_id AS owner_id FROM bookings b
            JOIN providers p ON p.id=b.provider_id WHERE b.id=?''', (bid,)).fetchone()
        if not b:
            abort(404)
        own = b['customer_id'] == person()['id']
        owner = b['owner_id'] == person()['id']
        if action == 'cancel':
            if not (own or owner) or b['status'] not in ('pending', 'confirmed'):
                abort(403)
            status = 'cancelled'
        else:
            if not owner or b['status'] != 'pending':
                abort(403)
            status = 'confirmed' if action == 'confirm' else 'declined'
        db.execute('UPDATE bookings SET status=? WHERE id=?', (status, bid))
        notify(db, b['customer_id'], 'Booking '+status,
               f'Your booking on {b["booking_date"]} at {b["start_time"]} EAT is {status}.')
        if b['owner_id'] != person()['id']:
            notify(db, b['owner_id'], 'Booking '+status,
                   f'A booking on {b["booking_date"]} at {b["start_time"]} EAT is {status}.')
    flash(f'Booking {status}.', 'success')
    return redirect(url_for('dashboard'))


@app.route('/pro/<int:pid>/report', methods=['POST'])
@must_login
def report_profile(pid):
    reason = cleaned(request.form.get('reason'), 500)
    if len(reason) < 10:
        flash('Explain the issue in at least 10 characters.', 'error')
        return redirect(url_for('pro', pid=pid))
    with transaction(immediate=True) as db:
        profile = db.execute('SELECT * FROM providers WHERE id=? AND suspended=0', (pid,)).fetchone()
        if not profile:
            abort(404)
        if profile['user_id'] == person()['id']:
            abort(403)
        db.execute('''INSERT INTO profile_reports(provider_id, reporter_id, reason)
            VALUES(?,?,?) ON CONFLICT(provider_id, reporter_id)
            DO UPDATE SET reason=excluded.reason, status='open', created_at=CURRENT_TIMESTAMP''',
            (pid, person()['id'], reason))
    flash('Report received for review.', 'success')
    return redirect(url_for('pro', pid=pid))


@app.route('/admin/provider/<int:pid>/toggle', methods=['POST'])
@must_login
def admin_toggle_provider(pid):
    if not person()['is_admin']:
        abort(403)
    with transaction(immediate=True) as db:
        profile = db.execute('SELECT * FROM providers WHERE id=?', (pid,)).fetchone()
        if not profile:
            abort(404)
        db.execute('UPDATE providers SET suspended=1-suspended WHERE id=?', (pid,))
    flash('Professional visibility updated. Existing bookings remain unchanged.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/report/<int:rid>/review', methods=['POST'])
@must_login
def admin_review_report(rid):
    if not person()['is_admin']:
        abort(403)
    with transaction(immediate=True) as db:
        db.execute("UPDATE profile_reports SET status='reviewed' WHERE id=?", (rid,))
    flash('Report marked as reviewed.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/user/<int:uid>/toggle', methods=['POST'])
@must_login
def admin_toggle_user(uid):
    if not person()['is_admin'] or uid == person()['id']:
        abort(403)
    with transaction(immediate=True) as db:
        user = db.execute('SELECT id,is_admin,suspended FROM users WHERE id=?', (uid,)).fetchone()
        if not user or user['is_admin']:
            abort(403)
        db.execute('UPDATE users SET suspended=1-suspended WHERE id=?', (uid,))
    flash('Account access updated. Existing bookings are not automatically cancelled.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/provider/<int:pid>/review', methods=['POST'])
@must_login
def admin_review_provider(pid):
    if not person()['is_admin']:
        abort(403)
    with transaction(immediate=True) as db:
        row = db.execute('SELECT id FROM providers WHERE id=?', (pid,)).fetchone()
        if not row:
            abort(404)
        db.execute('UPDATE providers SET profile_reviewed=1-profile_reviewed WHERE id=?', (pid,))
    flash('Profile review label updated. This is not an identity verification.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/privacy/<int:rid>/acknowledge', methods=['POST'])
@must_login
def admin_acknowledge_privacy(rid):
    if not person()['is_admin']:
        abort(403)
    with transaction(immediate=True) as db:
        db.execute("UPDATE privacy_requests SET status='acknowledged' WHERE id=?", (rid,))
    flash('Request marked acknowledged. Data is NOT deleted; follow your approved process.', 'info')
    return redirect(url_for('admin'))


@app.route('/admin')
@must_login
def admin():
    if not person()['is_admin']:
        abort(403)
    with transaction() as db:
        counts = {table: db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                  for table in ('users', 'providers', 'offerings', 'bookings', 'profile_reports')}
        recent = db.execute('''SELECT p.id,p.suspended,p.profile_reviewed,u.name,u.email,p.profession,p.city,p.display_name
                              FROM providers p JOIN users u ON u.id=p.user_id
                              ORDER BY p.id DESC LIMIT 40''').fetchall()
        users = db.execute('SELECT id,name,email,is_admin,email_verified,suspended,created_at FROM users ORDER BY id DESC LIMIT 100').fetchall()
        bookings = db.execute('''SELECT b.id,b.booking_date,b.start_time,b.status,u.name AS customer,
            p.display_name AS professional,o.title AS offering FROM bookings b
            JOIN users u ON u.id=b.customer_id JOIN providers p ON p.id=b.provider_id
            JOIN offerings o ON o.id=b.offering_id ORDER BY b.id DESC LIMIT 80''').fetchall()
        privacy_requests = db.execute('''SELECT r.*,u.name,u.email FROM privacy_requests r
            JOIN users u ON u.id=r.user_id
            ORDER BY (r.status='open') DESC,r.id DESC LIMIT 100''').fetchall()
        reports = db.execute('''SELECT r.id,r.reason,r.status,r.created_at,p.display_name,p.id AS provider_id,
            u.email AS reporter_email FROM profile_reports r
            JOIN providers p ON p.id=r.provider_id
            JOIN users u ON u.id=r.reporter_id
            ORDER BY (r.status='open') DESC, r.id DESC LIMIT 50''').fetchall()
    return render_template('admin.html', counts=counts, recent=recent, reports=reports, users=users, bookings=bookings, privacy_requests=privacy_requests)


@app.route('/healthz')
def healthz():
    return jsonify({'status': 'ok', 'app': 'Book Me Kenya'})


@app.errorhandler(404)
def missing(e):
    return render_template('error.html', title='Page not found',
                           message='This page does not exist.'), 404


@app.errorhandler(403)
def denied(e):
    return render_template('error.html', title='Access denied',
                           message='You cannot perform that action.'), 403


@app.errorhandler(400)
def invalid(e):
    return render_template('error.html', title='Invalid request',
                           message='Refresh the page and try again.'), 400


def grant_admin(email):
    with transaction() as db:
        count = db.execute('UPDATE users SET is_admin=1 WHERE email=?', (email.casefold(),)).rowcount
    if not count:
        raise SystemExit('No account found. Create an account in the browser first.')
    print('Admin access enabled for', email)


initialize()

# Additive sandbox-only payment test setup. Existing accounts and bookings remain intact.
from stk_sandbox import register as register_stk_sandbox
register_stk_sandbox(app, transaction, person, TZ)

if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'grant-admin':
        grant_admin(sys.argv[2])
    elif len(sys.argv) == 2 and sys.argv[1] == 'send-reminders':
        create_booking_reminders()
    elif len(sys.argv) == 2 and sys.argv[1] == 'send-emails':
        send_pending_emails()
    elif len(sys.argv) == 2 and sys.argv[1] == 'run-notifications':
        create_booking_reminders()
        send_pending_emails()
    elif len(sys.argv) > 1:
        raise SystemExit('Usage: python app.py [grant-admin EMAIL | send-reminders | send-emails | run-notifications]')
    else:
        app.run(host='127.0.0.1', port=5000, debug=(os.environ.get('BOOKME_DEBUG') == '1'))
