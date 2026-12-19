"""Daraja sandbox-only, admin-operated STK test playground.

No production API URLs. Never changes booking state, never represents proof of payment.
"""
import base64
from datetime import datetime
import hmac
import json
import os
import re
import sqlite3
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

SANDBOX = 'https://sandbox.safaricom.co.ke'
TEST_AMOUNT_KES = 1
CHECKOUT_LIMIT_SECONDS = 60
QUERY_LIMIT_SECONDS = 25


class DarajaError(Exception):
    pass


def normalize_phone(raw):
    phone = re.sub(r'[\s-]', '', str(raw or ''))
    if re.fullmatch(r'0[17]\d{8}', phone):
        phone = '254' + phone[1:]
    elif phone.startswith('+254'):
        phone = phone[1:]
    if not re.fullmatch(r'254[17]\d{8}', phone):
        raise ValueError('Use a valid Kenya mobile number, e.g. sandbox test number 254708374149.')
    return phone


def make_password(shortcode, passkey, timestamp):
    return base64.b64encode((shortcode + passkey + timestamp).encode('utf-8')).decode('ascii')


def parse_callback(body):
    if not isinstance(body, dict):
        raise ValueError('Callback must be a JSON object')
    data = body.get('Body', {}).get('stkCallback', {})
    if not isinstance(data, dict):
        raise ValueError('Missing stkCallback')
    checkout = data.get('CheckoutRequestID')
    code = data.get('ResultCode')
    if not isinstance(checkout, str) or len(checkout) > 200 or not checkout:
        raise ValueError('Missing checkout request ID')
    if isinstance(code, bool) or not isinstance(code, (str, int)) or not str(code).lstrip('-').isdigit():
        raise ValueError('Missing result code')
    return checkout, str(code)


def config():
    if os.getenv('BOOKME_MPESA_MODE', 'sandbox').lower() != 'sandbox':
        raise DarajaError('Sandbox tests are disabled unless BOOKME_MPESA_MODE=sandbox.')
    key = os.getenv('BOOKME_MPESA_CONSUMER_KEY', '').strip()
    secret = os.getenv('BOOKME_MPESA_CONSUMER_SECRET', '').strip()
    shortcode = os.getenv('BOOKME_MPESA_SHORTCODE', '174379').strip()
    passkey = os.getenv('BOOKME_MPESA_PASSKEY', '').strip()
    callback = os.getenv('BOOKME_MPESA_CALLBACK_URL', '').strip()
    callback_token = os.getenv('BOOKME_MPESA_CALLBACK_TOKEN', '').strip()
    if not key or not secret or not passkey:
        raise DarajaError('Set sandbox Consumer Key, Consumer Secret and sandbox STK Passkey.')
    if not re.fullmatch(r'\d{5,10}', shortcode):
        raise DarajaError('Set a numeric sandbox shortcode.')
    parsed = urlparse(callback)
    if (parsed.scheme != 'https' or not parsed.hostname or
            parsed.hostname in ('localhost', '127.0.0.1', 'example.com') or
            parsed.username or parsed.password or parsed.fragment or parsed.query):
        raise DarajaError('Set a real, publicly reachable HTTPS callback URL (not localhost).')
    if len(callback_token) < 32 or not re.fullmatch(r'[A-Za-z0-9_-]+', callback_token):
        raise DarajaError('Set BOOKME_MPESA_CALLBACK_TOKEN to a random string of 32+ letters/numbers.')
    if not callback.endswith('/hooks/stk-test/' + callback_token):
        raise DarajaError('Callback URL must end with /hooks/stk-test/YOUR_CALLBACK_TOKEN.')
    return dict(key=key, secret=secret, shortcode=shortcode, passkey=passkey,
                callback=callback, callback_token=callback_token)


def provider_json(url, body=None, access_token=None, basic=None):
    headers = {'Accept': 'application/json'}
    if access_token:
        headers['Authorization'] = 'Bearer ' + access_token
    if basic:
        headers['Authorization'] = 'Basic ' + base64.b64encode(basic.encode()).decode()
    if body is not None:
        headers['Content-Type'] = 'application/json'
    request = Request(url, data=json.dumps(body).encode('utf-8') if body is not None else None,
                      headers=headers, method='POST' if body is not None else 'GET')
    try:
        with urlopen(request, timeout=15) as response:
            data = response.read(20000)
        result = json.loads(data)
        if not isinstance(result, dict):
            raise DarajaError('Safaricom returned an unexpected response format.')
        return result
    except HTTPError as error:
        raise DarajaError(f'Safaricom sandbox rejected the request (HTTP {error.code}).') from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise DarajaError('Unable to reach Safaricom sandbox, or it returned invalid data.') from None


def get_token(cfg):
    payload = provider_json(SANDBOX + '/oauth/v1/generate?grant_type=client_credentials',
                            basic=cfg['key'] + ':' + cfg['secret'])
    token = payload.get('access_token')
    if not token or not isinstance(token, str):
        raise DarajaError('No access token returned by Safaricom.')
    return token


def initiate(cfg, phone, tz):
    timestamp = datetime.now(tz).strftime('%Y%m%d%H%M%S')
    payload = {
        'BusinessShortCode': cfg['shortcode'],
        'Password': make_password(cfg['shortcode'], cfg['passkey'], timestamp),
        'Timestamp': timestamp,
        'TransactionType': 'CustomerPayBillOnline',
        'Amount': TEST_AMOUNT_KES,
        'PartyA': phone,
        'PartyB': cfg['shortcode'],
        'PhoneNumber': phone,
        'CallBackURL': cfg['callback'],
        'AccountReference': 'BookMeTest',
        'TransactionDesc': 'SANDBOX TEST ONLY',
    }
    return provider_json(SANDBOX + '/mpesa/stkpush/v1/processrequest',
                         body=payload, access_token=get_token(cfg))


def query(cfg, checkout_id, tz):
    timestamp = datetime.now(tz).strftime('%Y%m%d%H%M%S')
    body = {'BusinessShortCode': cfg['shortcode'],
            'Password': make_password(cfg['shortcode'], cfg['passkey'], timestamp),
            'Timestamp': timestamp,
            'CheckoutRequestID': checkout_id}
    return provider_json(SANDBOX + '/mpesa/stkpushquery/v1/query',
                         body=body, access_token=get_token(cfg))


def register(app, transaction, person, tz):
    """Register endpoints and apply additive schema migration. Runs after main app initialize()."""
    from flask import Blueprint, abort, flash, redirect, render_template, request, url_for, jsonify

    with transaction() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS sandbox_stk_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER NOT NULL REFERENCES users(id),
            phone_last4 TEXT NOT NULL,
            amount_kes INTEGER NOT NULL DEFAULT 1,
            checkout_id TEXT UNIQUE,
            merchant_id TEXT,
            state TEXT NOT NULL DEFAULT 'initiating',
            last_provider_code TEXT,
            callback_result_code TEXT,
            query_result_code TEXT,
            created_epoch INTEGER NOT NULL,
            queried_epoch INTEGER NOT NULL DEFAULT 0,
            updated_epoch INTEGER NOT NULL
        )''')
        db.execute('CREATE INDEX IF NOT EXISTS sandbox_stk_admin ON sandbox_stk_tests(admin_id,id)')

    dashboard = Blueprint('stk_sandbox', __name__, url_prefix='/admin/stk-sandbox')
    callback_blueprint = Blueprint('stk_sandbox_callback', __name__)

    def admin_only():
        user = person()
        if not user or not user['is_admin'] or user['suspended']:
            abort(403)
        return user

    @dashboard.route('', methods=['GET'])
    def panel():
        user = admin_only()
        with transaction() as db:
            attempts = db.execute('''SELECT * FROM sandbox_stk_tests
                 WHERE admin_id=? ORDER BY id DESC LIMIT 20''', (user['id'],)).fetchall()
        try:
            config()
            configured = True
            config_error = ''
        except DarajaError as ex:
            configured = False
            config_error = str(ex)
        return render_template('sandbox_stk.html', attempts=attempts,
                               configured=configured, config_error=config_error,
                               test_amount=TEST_AMOUNT_KES)

    @dashboard.route('/start', methods=['POST'])
    def start():
        user = admin_only()
        try:
            cfg = config()
            phone = normalize_phone(request.form.get('phone', ''))
        except (ValueError, DarajaError) as ex:
            flash(str(ex), 'error')
            return redirect(url_for('stk_sandbox.panel'))
        stamp = int(time.time())
        with transaction(immediate=True) as db:
            last = db.execute('''SELECT created_epoch FROM sandbox_stk_tests
                WHERE admin_id=? ORDER BY id DESC LIMIT 1''', (user['id'],)).fetchone()
            if last and stamp - last['created_epoch'] < CHECKOUT_LIMIT_SECONDS:
                flash('Please wait at least 60 seconds before another sandbox prompt.', 'error')
                return redirect(url_for('stk_sandbox.panel'))
            cursor = db.execute('''INSERT INTO sandbox_stk_tests
                (admin_id,phone_last4,created_epoch,updated_epoch)
                VALUES (?,?,?,?)''', (user['id'], phone[-4:], stamp, stamp))
            attempt_id = cursor.lastrowid
        try:
            result = initiate(cfg, phone, tz)
            code = str(result.get('ResponseCode', ''))
            checkout = result.get('CheckoutRequestID', '')
            merchant = result.get('MerchantRequestID', '')
            accepted = code == '0' and isinstance(checkout, str) and checkout
            with transaction(immediate=True) as db:
                db.execute('''UPDATE sandbox_stk_tests
                    SET state=?,last_provider_code=?,checkout_id=?,merchant_id=?,updated_epoch=?
                    WHERE id=?''', ('accepted_waiting' if accepted else 'request_rejected',
                         code[:20], checkout if accepted else None,
                         merchant if accepted and isinstance(merchant,str) else None,
                         int(time.time()), attempt_id))
            flash('Sandbox STK request accepted; this is NOT a completed payment.' if accepted
                  else 'Sandbox did not accept the STK request. Check configuration.',
                  'success' if accepted else 'error')
        except DarajaError as ex:
            with transaction() as db:
                db.execute('''UPDATE sandbox_stk_tests SET state=?,updated_epoch=? WHERE id=?''',
                           ('request_error', int(time.time()), attempt_id))
            flash(str(ex), 'error')
        except sqlite3.IntegrityError:
            flash('Duplicate Safaricom checkout ID; review sandbox records.', 'error')
        return redirect(url_for('stk_sandbox.panel'))

    @dashboard.route('/query/<int:test_id>', methods=['POST'])
    def check(test_id):
        user = admin_only()
        try:
            cfg = config()
        except DarajaError as ex:
            flash(str(ex), 'error')
            return redirect(url_for('stk_sandbox.panel'))
        stamp = int(time.time())
        with transaction(immediate=True) as db:
            row = db.execute('''SELECT * FROM sandbox_stk_tests
                WHERE id=? AND admin_id=?''', (test_id, user['id'])).fetchone()
            if not row or not row['checkout_id']:
                abort(404)
            if stamp - row['queried_epoch'] < QUERY_LIMIT_SECONDS:
                flash('Wait 25 seconds before repeating the sandbox status query.', 'error')
                return redirect(url_for('stk_sandbox.panel'))
            db.execute('UPDATE sandbox_stk_tests SET queried_epoch=? WHERE id=?', (stamp, test_id))
            checkout_id = row['checkout_id']
        try:
            result = query(cfg, checkout_id, tz)
            code = result.get('ResultCode')
            provider_code = str(result.get('ResponseCode', ''))
            # A sandbox response is *never* proof of real payment.
            state = ('query_reported_success' if str(code) == '0' else
                     'query_reported_failure' if code is not None else
                     'query_unavailable')
            with transaction() as db:
                db.execute('''UPDATE sandbox_stk_tests
                    SET state=?,query_result_code=?,last_provider_code=?,updated_epoch=? WHERE id=?''',
                    (state, str(code)[:20] if code is not None else None,
                     provider_code[:20], int(time.time()), test_id))
            flash('Sandbox query completed. No booking was marked paid.', 'success')
        except DarajaError as ex:
            flash(str(ex), 'error')
        return redirect(url_for('stk_sandbox.panel'))

    @callback_blueprint.route('/hooks/stk-test/<token>', methods=['POST'])
    def receive(token):
        configured_token = os.environ.get('BOOKME_MPESA_CALLBACK_TOKEN', '')
        if len(configured_token) < 32 or not hmac.compare_digest(token, configured_token):
            abort(404)
        try:
            checkout_id, result_code = parse_callback(request.get_json(silent=True))
        except (ValueError, AttributeError):
            abort(400)
        with transaction(immediate=True) as db:
            row = db.execute('''SELECT id FROM sandbox_stk_tests WHERE checkout_id=?''',
                             (checkout_id,)).fetchone()
            if row:
                db.execute('''UPDATE sandbox_stk_tests
                  SET callback_result_code=?,state=?,updated_epoch=? WHERE id=?''',
                  (result_code,
                   'callback_reported_success_unverified' if result_code == '0'
                   else 'callback_reported_failure', int(time.time()), row['id']))
        return jsonify({'ResultCode': 0, 'ResultDesc': 'Received test callback'}), 200

    app.register_blueprint(dashboard)
    app.register_blueprint(callback_blueprint)
