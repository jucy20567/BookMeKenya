$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
Write-Host ""
Write-Host "BOOK ME KENYA - SANDBOX STK PUSH (NO REAL MONEY)" -ForegroundColor Cyan
Write-Host "This starts the local app with temporary sandbox settings."
Write-Host "The public HTTPS callback address must already point to port 5000 through a trusted tunnel or hosting." -ForegroundColor Yellow
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "First run SETUP_AND_START_WINDOWS.bat to install Flask." -ForegroundColor Red
    exit 1
}
$env:BOOKME_MPESA_MODE = 'sandbox'
$consumerKeySecure = Read-Host 'Sandbox Consumer Key (hidden)' -AsSecureString
$consumerSecretSecure = Read-Host 'Sandbox Consumer Secret (hidden)' -AsSecureString
$passkeySecure = Read-Host 'Sandbox STK Passkey (hidden; distinct from Consumer Secret)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($consumerKeySecure)
try { $env:BOOKME_MPESA_CONSUMER_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($consumerSecretSecure)
try { $env:BOOKME_MPESA_CONSUMER_SECRET = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($passkeySecure)
try { $env:BOOKME_MPESA_PASSKEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
Remove-Variable consumerKeySecure,consumerSecretSecure,passkeySecure -ErrorAction SilentlyContinue
$shortcode = Read-Host 'Sandbox shortcode [174379]'
if ([string]::IsNullOrWhiteSpace($shortcode)) { $shortcode = '174379' }
$env:BOOKME_MPESA_SHORTCODE = $shortcode.Trim()
$base = (Read-Host 'Your PUBLIC HTTPS base URL (example: https://abc.ngrok-free.app)').Trim().TrimEnd('/')
if (-not $base.StartsWith('https://')) { throw 'A PUBLIC HTTPS base URL is required. localhost is not supported.' }
# Different random token each time you start this temporary test server.
$bytes = New-Object byte[] 32
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
$env:BOOKME_MPESA_CALLBACK_TOKEN = $token
$env:BOOKME_MPESA_CALLBACK_URL = "$base/hooks/stk-test/$token"
Write-Host ""
Write-Host 'Prepared sandbox callback URL:' -ForegroundColor Green
Write-Host $env:BOOKME_MPESA_CALLBACK_URL
Write-Host 'Leave your HTTPS tunnel running in another terminal. Never share this URL publicly.'
Write-Host 'Open http://127.0.0.1:5000/admin/stk-sandbox after signing in as admin.' -ForegroundColor Cyan
Write-Host 'Ctrl+C stops this server. Credentials are not saved in any project file.'
& ".\.venv\Scripts\python.exe" app.py
