"""Vercel Python Serverless entrypoint — tái sử dụng PipelineWebHandler từ web_app.py."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web_app import PipelineWebHandler


class handler(PipelineWebHandler):
    """Vercel automatically invokes BaseHTTPRequestHandler subclasses named `handler`."""
