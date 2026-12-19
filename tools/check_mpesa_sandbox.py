"""SAFE Daraja OAuth connectivity check. Does not initiate or record payments.

Never send credentials to chat or commit them to a repository.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

SANDBOX_OAUTH = ('https://sandbox.safaricom.co.ke/oauth/v1/generate'
                 '?grant_type=client_credentials')


def main():
    if os.getenv('BOOKME_MPESA_MODE', 'sandbox').lower() != 'sandbox':
        raise SystemExit('REFUSED: This tool supports sandbox only, not live payment credentials.')
    key = os.getenv('BOOKME_MPESA_CONSUMER_KEY', '').strip()
    secret = os.getenv('BOOKME_MPESA_CONSUMER_SECRET', '').strip()
    if not key or not secret:
        print('No M-Pesa sandbox credentials found.')
        print('1. Create a Safaricom Daraja developer account and sandbox app.')
        print('2. Set BOOKME_MPESA_MODE=sandbox.')
        print('3. Set BOOKME_MPESA_CONSUMER_KEY and BOOKME_MPESA_CONSUMER_SECRET locally.')
        print('4. Run this tool again. It tests OAuth connectivity only.')
        print('Never paste your keys in ChatGPT, screenshots, or a public GitHub repository.')
        return 2
    token = base64.b64encode((key+':'+secret).encode('ascii')).decode('ascii')
    req = urllib.request.Request(
        SANDBOX_OAUTH,
        headers={'Authorization': 'Basic '+token, 'Accept': 'application/json'},
        method='GET')
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            body = json.load(r)
        if not body.get('access_token'):
            print('Sandbox responded, but did not return an OAuth access token.')
            return 1
        print('SUCCESS: Safaricom Daraja SANDBOX OAuth credentials were accepted.')
        print('No payment was requested. No transaction was recorded.')
        print('Next integration stage: STK sandbox prompts, callback handling, status queries, and reconciliation.')
        return 0
    except urllib.error.HTTPError as exc:
        print(f'Daraja sandbox authentication failed (HTTP {exc.code}). Check sandbox credentials.')
        return 1
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        print('Connection or response error:', type(exc).__name__)
        print('Check internet, Safaricom sandbox availability and your network settings.')
        return 1


if __name__ == '__main__':
    sys.exit(main())
