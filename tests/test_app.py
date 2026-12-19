"""End-to-end marketplace tests; run: python -m unittest discover -s tests -v"""
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from datetime import datetime

_TEMP = tempfile.TemporaryDirectory(prefix='bookme_test_')
os.environ['BOOKME_DB'] = str(Path(_TEMP.name) / 'test.db')
os.environ['BOOKME_SECRET_KEY'] = 'test-only-secret-string-do-not-deploy'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as site  # noqa: E402


class BookingFlow(unittest.TestCase):
    def setUp(self):
        self.owner = site.app.test_client()
        self.customer = site.app.test_client()

    @staticmethod
    def token(client, page='/signup'):
        res = client.get(page)
        assert res.status_code == 200, (page, res.status_code)
        match = re.search(rb'name="_csrf" value="([^"]+)"', res.data)
        assert match, page
        return match.group(1).decode()

    def post(self, client, page, data):
        get_page = page if page.startswith(('/signup', '/login', '/become-pro', '/offer/new', '/book/', '/forgot-password', '/account/reset/')) else '/dashboard'
        response = client.post(page, data={'_csrf': self.token(client, get_page), **data},
                               follow_redirects=True)
        # Tests explicitly mark new sample accounts verified so marketplace flow
        # tests can focus on scheduling. Token verification is tested separately.
        if page.startswith('/signup') and data.get('email'):
            with site.transaction() as db:
                db.execute('UPDATE users SET email_verified=1 WHERE email=?',
                           (data['email'],))
            return client.get('/become-pro' if data.get('as_pro') == '1' else '/dashboard')
        return response

    def test_any_career_multiple_offers_and_booking_controls(self):
        r = self.post(self.owner, '/signup?as_pro=1', {
            'name': 'Sample Performer', 'email': 'artist@example.com',
            'password': 'long-test-password-1', 'as_pro': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Turn your skill into bookings', r.data)

        r = self.post(self.owner, '/become-pro', {
            'display_name': 'The Creative Crew', 'profession': 'DJ / Dancer / Street Vendor',
            'city': 'Nairobi', 'bio': 'Performances and street-food popups.',
            'day_start': '09:00', 'day_end': '17:00',
            'workdays': ['0','1','2','3','4','5','6']})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Create a bookable offering', r.data)

        r = self.post(self.owner, '/offer/new', {
            'title': 'Amapiano DJ set', 'details': 'Live set for an event',
            'price_kes': '8000', 'duration_min': '60'})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Amapiano DJ set', r.data)
        r = self.post(self.owner, '/offer/new', {
            'title': 'Dance rehearsal', 'details': 'Practice session',
            'price_kes': '2000', 'duration_min': '30'})
        self.assertIn(b'Dance rehearsal', r.data)

        with site.transaction() as db:
            first = db.execute("SELECT id FROM offerings WHERE title='Amapiano DJ set'").fetchone()['id']
            second = db.execute("SELECT id FROM offerings WHERE title='Dance rehearsal'").fetchone()['id']
        self.assertIn(b'The Creative Crew', self.customer.get('/explore?q=DJ').data)
        self.assertIn(b'The Creative Crew', self.customer.get('/explore?q=Street%20Vendor').data)

        r = self.post(self.customer, '/signup', {
            'name': 'Sample Customer', 'email': 'customer@example.com',
            'password': 'long-test-password-2'})
        self.assertIn(b'Bookings you', r.data)

        chosen = (site.now().date() + timedelta(days=2)).isoformat()
        s = self.customer.get(f'/slots/{first}?date={chosen}')
        self.assertEqual(s.status_code, 200)
        self.assertIn('09:00', s.json['slots'])
        r = self.post(self.customer, f'/book/{first}', {
            'booking_date': chosen, 'start_time': '09:00', 'note': 'Sound system available'})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Booking request sent', r.data)
        self.assertNotIn('09:30', self.customer.get(f'/slots/{second}?date={chosen}').json['slots'])

        owner_dashboard = self.owner.get('/dashboard')
        self.assertIn(b'Sample Customer', owner_dashboard.data)
        with site.transaction() as db:
            bid = db.execute('SELECT id FROM bookings ORDER BY id DESC LIMIT 1').fetchone()['id']
        r = self.post(self.owner, f'/booking/{bid}/confirm', {})
        self.assertIn(b'Booking confirmed', r.data)
        r = self.post(self.customer, f'/booking/{bid}/cancel', {})
        self.assertIn(b'Booking cancelled', r.data)
        self.assertIn('09:30', self.customer.get(f'/slots/{second}?date={chosen}').json['slots'])

    def test_time_off_export_reports_and_moderation(self):
        owner = site.app.test_client()
        customer = site.app.test_client()
        self.post(owner, '/signup?as_pro=1', {
            'name':'Second Artist', 'email':'second-artist@example.com',
            'password':'strong-owner-pass-123', 'as_pro':'1'})
        self.post(owner, '/become-pro', {
            'display_name':'Nairobi Events Collective', 'profession':'Musician & DJ',
            'city':'Nairobi', 'day_start':'09:00', 'day_end':'17:00',
            'workdays':['0','1','2','3','4','5','6']})
        self.post(owner, '/offer/new', {
            'title':'Live music set', 'price_kes':'5000', 'duration_min':'60'})
        with site.transaction() as db:
            pid = db.execute('SELECT id FROM providers WHERE display_name=?',
                             ('Nairobi Events Collective',)).fetchone()['id']
            oid = db.execute('SELECT id FROM offerings WHERE provider_id=?',(pid,)).fetchone()['id']
        chosen=(site.now().date()+timedelta(days=3)).isoformat()
        self.assertIn('09:00', customer.get(f'/slots/{oid}?date={chosen}').json['slots'])
        res=self.post(owner, '/availability/block', {'blocked_date':chosen, 'note':'On tour'})
        self.assertIn(b'Date blocked',res.data)
        self.assertEqual(customer.get(f'/slots/{oid}?date={chosen}').json['slots'], [])
        self.assertEqual(owner.get('/dashboard/export.csv').status_code,200)
        with site.transaction() as db:
            blocked_id=db.execute('SELECT id FROM blocked_dates WHERE provider_id=?',(pid,)).fetchone()['id']
        self.post(owner, f'/availability/{blocked_id}/remove', {})
        self.assertIn('09:00', customer.get(f'/slots/{oid}?date={chosen}').json['slots'])
        self.post(customer, '/signup', {
            'name':'Reporter', 'email':'reporter@example.com',
            'password':'reporter-password-123'})
        r = self.post(customer, f'/pro/{pid}/report', {'reason':'This listing appears to be misleading'})
        self.assertIn(b'Report received',r.data)
        with site.transaction() as db:
            db.execute('UPDATE users SET is_admin=1 WHERE email=?',('reporter@example.com',))
        r = self.post(customer, f'/admin/provider/{pid}/toggle', {})
        self.assertIn(b'Professional visibility updated',r.data)
        self.assertEqual(customer.get(f'/pro/{pid}').status_code,404)
        self.assertEqual(customer.get(f'/slots/{oid}?date={chosen}').status_code,404)

    def test_verify_reset_and_notifications_security(self):
        from unittest.mock import patch
        account = site.app.test_client()
        captured = []
        with patch.object(site, 'send_account_email', side_effect=lambda e, p, t: (captured.append((e,p,t)) or True)):
            r = account.get('/signup')
            token = self.token(account)
            r = account.post('/signup', data={'_csrf':token, 'name':'New User',
                 'email':'new-user@example.com', 'password':'sample-test-pass-123'}, follow_redirects=True)
            self.assertIn(b'Email not verified',r.data)
        self.assertEqual(captured[0][1], 'verify')
        verify_token = captured[0][2]
        path = f'/account/verify/{verify_token}'
        self.assertIn(b'Confirm your email address', account.get(path).data)
        res = account.post(path, data={'_csrf':self.token(account,path)}, follow_redirects=True)
        self.assertIn(b'Email verified',res.data)
        with site.transaction() as db:
            row = db.execute('SELECT email_verified FROM users WHERE email=?', ('new-user@example.com',)).fetchone()
            self.assertEqual(row['email_verified'], 1)
        with patch.object(site, 'send_account_email', side_effect=lambda e,p,t: (captured.append((e,p,t)) or True)):
            self.post(site.app.test_client(), '/forgot-password', {'email':'new-user@example.com'})
        self.assertEqual(captured[-1][1], 'reset')
        reset_token = captured[-1][2]
        reset_path = f'/account/reset/{reset_token}'
        res = account.post(reset_path,
                           data={'_csrf':self.token(account,reset_path), 'password':'updated-test-pass-123'},
                           follow_redirects=True)
        self.assertIn(b'Password changed',res.data)
        self.assertEqual(account.get('/dashboard').status_code,302)
        self.assertIn(b'Your dashboard', self.post(account, '/login', {'email':'new-user@example.com','password':'updated-test-pass-123'}).data)

    def test_v13_privacy_export_preferences_and_request(self):
        person = site.app.test_client()
        self.post(person, '/signup', {
            'name': 'Privacy Tester', 'email': 'privacy-v13@example.com',
            'password': 'long-private-password-123'})
        self.assertIn(b'Booking email alerts', person.get('/account/security').data)
        with site.transaction() as db:
            row = db.execute('SELECT id,email_bookings FROM users WHERE email=?',
                             ('privacy-v13@example.com',)).fetchone()
            self.assertEqual(row['email_bookings'], 1)
            site.notify(db, row['id'], 'Test appointment', 'A test booking was created.')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM email_queue WHERE recipient_user_id=?',
                                        (row['id'],)).fetchone()[0],1)
        # Opting out also removes unsent email queued for this user.
        res = self.post(person, '/account/notifications', {})
        self.assertIn(b'Email preference updated', res.data)
        with site.transaction() as db:
            self.assertEqual(db.execute('SELECT email_bookings FROM users WHERE id=?',
                                        (row['id'],)).fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM email_queue WHERE recipient_user_id=?',
                                        (row['id'],)).fetchone()[0],0)
        export = person.get('/privacy/export')
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export.json['account']['email'], 'privacy-v13@example.com')
        self.assertNotIn('passhash', export.json['account'])
        self.assertIn('attachment', export.headers['Content-Disposition'])
        res = self.post(person, '/privacy/request-deletion', {'details':'Please review my request.'})
        self.assertIn(b'Your account has NOT been deleted', res.data)
        self.post(person, '/privacy/request-deletion', {'details':'Duplicate request.'})
        with site.transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM privacy_requests WHERE user_id=?',
                                        (row['id'],)).fetchone()[0],1)
        self.assertIn(b'DEVELOPMENT DRAFT', person.get('/privacy').data)
        self.assertIn(b'Not final legal terms', person.get('/terms').data)

    def test_public_page_and_security_basics(self):
        self.assertEqual(self.customer.get('/healthz').json['status'], 'ok')
        self.assertEqual(self.customer.get('/admin').status_code, 302)
        # A brand-new session with no CSRF cookie and no submitted token
        # must never be accepted (the v1.3 regression).
        self.assertEqual(self.customer.post('/signup', data={}).status_code, 400)
        # Neither absent nor forged tokens may pass in an existing session.
        csrf = self.token(self.customer)
        self.assertEqual(self.customer.post('/signup', data={}).status_code, 400)
        self.assertEqual(self.customer.post('/signup', data={'_csrf': 'invalid'}).status_code, 400)
        self.assertTrue(csrf)
        self.assertEqual(self.customer.get('/book/999999').status_code, 302)  # login required


if __name__ == '__main__':
    unittest.main()
