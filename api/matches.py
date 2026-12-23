import json, math, os, sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import _core as c


def form(data, team):
    games = [m for m in data if team in (m["HomeTeam"], m["AwayTeam"])][-5:][::-1]
    out, scored, conceded = "", 0, 0
    for m in games:
        f, a = (m["hg"], m["ag"]) if m["HomeTeam"] == team else (m["ag"], m["hg"])
        out += "W" if f > a else "D" if f == a else "L"
        scored, conceded = scored + f, conceded + a
    n = len(games) or 1
    return {"last": out, "scored": round(scored / n, 2), "conceded": round(conceded / n, 2)}


def matches():
    fixtures, out, today = c.fetch("fixtures.csv"), [], datetime.now()
    for lg in c.LEAGUES:
        upcoming = [r for r in fixtures if r.get("Div") == lg and c.date(r["Date"]).date() >= today.date()]
        if not upcoming:
            continue
        data = c.load(lg)
        model = c.fit(data, today)
        home, away, att, dfn = model
        for r in upcoming:
            h, a = r["HomeTeam"], r["AwayTeam"]
            probs = c.model_probs(model, h, a)
            if not probs:
                continue
            lh, la = home * att[h] * dfn[a], away * att[a] * dfn[h]
            values = c.blended(r, model)
            out.append({
                "date": c.date(r["Date"]).strftime("%Y-%m-%d"), "time": r.get("Time", ""), "league": lg,
                "home": h, "away": a, "xg": [round(lh, 2), round(la, 2)],
                "form": [form(data, h), form(data, a)],
                "value": {k: round(v, 4) for k, v in values.items()},
                "extra": {"Both teams score": (1 - math.exp(-lh)) * (1 - math.exp(-la)),
                          "Home or draw": probs["home"] + probs["draw"],
                          "Away or draw": probs["away"] + probs["draw"],
                          "Home or away": probs["home"] + probs["away"]},
            })
    return sorted(out, key=lambda m: (m["date"], m["time"]))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            code, body = 200, {"matches": matches()}
        except Exception as e:
            code, body = 500, {"error": str(e)}
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if code == 200:
            self.send_header("Cache-Control", "public, s-maxage=21600")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
