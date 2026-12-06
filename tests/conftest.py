"""Test setup: use a throwaway database and make project modules importable."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DNSCARE_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
