"""Put the sparrow-receiver service directory on sys.path for its main module."""
import os
import sys

_svc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "sparrow-receiver"))
if _svc not in sys.path:
    sys.path.insert(0, _svc)
