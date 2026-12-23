import json, os, sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import _core


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            code, body = 200, {"picks": _core.get_picks()}
        except Exception as e:
            code, body = 500, {"error": str(e)}
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if code == 200:    # reuse the answer for 6 hours
            self.send_header("Cache-Control", "public, s-maxage=21600")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
