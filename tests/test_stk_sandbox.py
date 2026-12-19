"""Pure STK sandbox input/config tests; no network or Flask dependency."""
import base64
import os
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stk_sandbox as sb

class SandboxTest(unittest.TestCase):
    def test_kenyan_phone_formats(self):
        self.assertEqual(sb.normalize_phone('0712345678'), '254712345678')
        self.assertEqual(sb.normalize_phone('+254712345678'), '254712345678')
        self.assertEqual(sb.normalize_phone('254708374149'), '254708374149')
        for invalid in ['123', '+2541234567', '254999000000', '254712345678000']:
            with self.assertRaises(ValueError):
                sb.normalize_phone(invalid)

    def test_password_is_shortcode_passkey_timestamp_base64(self):
        token = sb.make_password('174379', 'abc', '20261130120000')
        self.assertEqual(base64.b64decode(token).decode(), '174379abc20261130120000')

    def test_callback_parsing_is_strict(self):
        checkout, code = sb.parse_callback({'Body': {'stkCallback': {
            'CheckoutRequestID': 'ws_CO_SBX', 'ResultCode': 0}}})
        self.assertEqual((checkout, code), ('ws_CO_SBX', '0'))
        for data in [{}, {'Body': {'stkCallback': {'CheckoutRequestID': 'x'}}}, None]:
            with self.assertRaises(ValueError):
                sb.parse_callback(data)

    def test_requires_real_https_callback_and_no_production_mode(self):
        env = {
          'BOOKME_MPESA_MODE': 'sandbox',
          'BOOKME_MPESA_CONSUMER_KEY': 'demo-key',
          'BOOKME_MPESA_CONSUMER_SECRET': 'demo-secret',
          'BOOKME_MPESA_SHORTCODE': '174379',
          'BOOKME_MPESA_PASSKEY': 'demo-pass',
          'BOOKME_MPESA_CALLBACK_TOKEN': 'X'*40,
          'BOOKME_MPESA_CALLBACK_URL': 'http://127.0.0.1:5000/hooks/stk-test/' + 'X'*40,
        }
        with patch.dict(os.environ, env):
            with self.assertRaises(sb.DarajaError):
                sb.config()
            os.environ['BOOKME_MPESA_CALLBACK_URL'] = 'https://my-tunnel.example.org/hooks/stk-test/' + 'X'*40
            cfg = sb.config()
            self.assertEqual(cfg['shortcode'], '174379')
            os.environ['BOOKME_MPESA_MODE'] = 'production'
            with self.assertRaises(sb.DarajaError):
                sb.config()

    def test_stk_request_sends_fixed_test_amount(self):
        cfg = {'key': 'a', 'secret': 'b', 'shortcode': '174379',
               'passkey': 'pass', 'callback': 'https://dev.example.org/hooks/stk-test/demo'}
        from datetime import timezone, timedelta
        tz = timezone(timedelta(hours=3))
        with patch.object(sb, 'get_token', return_value='fake-token'), \
             patch.object(sb, 'provider_json', return_value={'ResponseCode': '0', 'CheckoutRequestID': 'ABC'}) as send:
            sb.initiate(cfg, '254708374149', tz)
        args, kwargs = send.call_args
        self.assertIn('sandbox.safaricom.co.ke', args[0])
        self.assertEqual(kwargs['body']['Amount'], 1)
        self.assertEqual(kwargs['body']['PhoneNumber'], '254708374149')
        self.assertEqual(kwargs['body']['TransactionType'], 'CustomerPayBillOnline')

if __name__ == '__main__':
    unittest.main()
