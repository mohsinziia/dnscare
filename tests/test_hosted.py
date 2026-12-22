"""Ensure the Vercel entry point works without a writable project directory."""
import os
import subprocess
import sys
from pathlib import Path


def test_serverless_mode(tmp_path):
    env = dict(os.environ, VERCEL="1", DNSCARE_DB=str(tmp_path / "missing" / "db.sqlite"))
    subprocess.run([sys.executable, "-c", """
from app import app
client = app.test_client()
assert client.get('/').status_code == 200
assert b'id="watch-form"' in client.get('/monitor').data
assert client.get('/static/watches.js').status_code == 200
assert client.post('/monitor/add').location == '/monitor'
assert client.get('/snapshot/1').location == '/monitor'
assert client.get('/api/check?domain=bad%20name').status_code == 400
"""], cwd=Path(__file__).resolve().parents[1], env=env, check=True)
