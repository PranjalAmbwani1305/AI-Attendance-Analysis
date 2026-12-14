"""Container health probe. Sends the first allowed Host so TrustedHostMiddleware accepts it."""
import os
import sys
import urllib.request

host = (os.environ.get("ALLOWED_HOSTS", "localhost").split(",")[0].strip() or "localhost").strip('[]"')
req = urllib.request.Request("http://127.0.0.1:8000/health/live", headers={"Host": host})
try:
    sys.exit(0 if urllib.request.urlopen(req, timeout=3).status == 200 else 1)
except Exception:
    sys.exit(1)
