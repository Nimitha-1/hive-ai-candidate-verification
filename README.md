# HiVe AI • Candidate contact verification

HiVe helps recruiters collect missing contact details before an interview. A candidate can correct one or more fields in chat, inspect a proposed change and choose whether to save it. This demo uses fictional data only. It does not rank applicants, prove identity, verify mailbox ownership or establish that an address exists.

## Reviewer walkthrough

1. Open the recruiter workspace and use the private reviewer key.
2. Choose Rahul or add a fictional profile with missing contact information. Create an invitation and open the candidate view.
3. Try an invalid email, then enter demo@example.com. Select Edit and confirm a different value. Try +1 202 555 0123 for the phone.
4. Give the address in parts, such as Kerala, India then Chalakudy then North Chalakudy. Review the assembled address.
5. Return to the dashboard to inspect the saved profile and candidate confirmations. In a separate session, try three failed attempts to see the HR review path.

## How it works

React sends replies to FastAPI. LangGraph tracks pending fields and retries in SQLite. Local checks validate formats. Live mode uses structured Groq output through the OpenAI-compatible Python client. Extracted values are checked against the reply. Only pending fields can be proposed. Confirmation gates candidate updates and the database version protects against stale changes. HR edits are separate operations and invalidate prior invitations.

## Run a local reviewer demo

Use Python 3.12 and Node 24. From this directory in PowerShell run

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Push-Location frontend/hive
    npm.cmd ci
    npm.cmd run build
    Pop-Location
    $env:HIVE_HR_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
    Set-Clipboard -Value $env:HIVE_HR_KEY
    .\.venv\Scripts\python.exe serve_demo.py

Open http://127.0.0.1:8012 and paste the key. Clear your clipboard afterward. For the focused regression suite use the same virtual environment and run

    .\.venv\Scripts\python.exe -m unittest tests.test_hive tests.test_phase6 tests.test_profiles tests.test_address_slots tests.test_retry_messages tests.test_demo_server -v

## Hosting a temporary assessment demo

Use one Docker instance with TLS at the hosting platform. Set HIVE_HR_KEY to a fresh high-entropy random secret, sent separately to a trusted reviewer. Render supplies PORT and RENDER_EXTERNAL_HOSTNAME. For another host set HIVE_HOST to the bare public hostname. Use /healthz. Start offline. For live extraction set HIVE_LIVE=true and GROQ_API_KEY in the server secret settings after rotating any exposed keys. Check the provider settings with synthetic inputs before sharing. Never put credentials in frontend code or a URL.

## Boundaries

The shared reviewer key grants access to every demo profile and conversation. This is a single-process demo with shared in-memory request limits. It has no per-user identity, tenant isolation or automatic data deletion. Invitations expire after 15 minutes and are single-use. Candidate sessions expire after one hour. Transcripts and checkpoints can outlive sessions. Live mode sends replies and addresses to Groq. The three SQLite files use /data in Docker. Use a writable persistent volume there if records must survive redeployment. Otherwise treat them as disposable. Remove the service and its data after review. Use a separate environment, individual accounts, retention controls and an access review before handling real candidate data.
