"""Paper trading: record picks before kickoff, settle them later. No money involved."""
import json, os, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
import _core as c

FILE = os.path.join(ROOT, "paper.json")
AHEAD = timedelta(hours=72)


def kickoff(r):
    t = datetime.strptime(r.get("Time") or "00:00", "%H:%M")
    return c.date(r["Date"]).replace(hour=t.hour, minute=t.minute, tzinfo=ZoneInfo("Europe/London"))


def record(picks, data, fixtures, now):
    seen = {p["id"] for p in picks}
    for r in fixtures:
        lg = r.get("Div")
        if lg not in c.LEAGUES or not now < kickoff(r) <= now + AHEAD:
            continue
        day = c.date(r["Date"]).strftime("%Y-%m-%d")
        key = f"{day}|{r['HomeTeam']}|{r['AwayTeam']}"
        if key in seen:
            continue
        model = c.fit(data(lg), now.replace(tzinfo=None))
        market = {**c.fair(r, ["home", "draw", "away"], ""), **c.fair(r, ["over2.5", "under2.5"], "")}
        options = []
        for k, p in c.blended(r, model).items():
            odds = c.num(r, "Avg" + c.MARKETS[k])      # market average, not the best price
            if k in market and odds and odds <= c.MAX_ODDS:
                options.append((c.edge(p, odds), k, p, odds))
        if not options:
            continue
        e, k, p, odds = max(options)
        picks.append(dict(id=key, date=day, league=lg, home=r["HomeTeam"], away=r["AwayTeam"],
                          market=k, p=round(p, 4), q=round(market[k], 4), odds=odds, edge=round(e, 4),
                          kind="bet" if e >= c.MIN_EDGE else "watch", recorded=now.isoformat(timespec="minutes")))
        seen.add(key)


def settle(picks, data):
    for x in picks:
        if "won" in x:
            continue
        for r in data(x["league"]):
            if (r["d"].strftime("%Y-%m-%d"), r["HomeTeam"], r["AwayTeam"]) != (x["date"], x["home"], x["away"]):
                continue
            h, a = r["hg"], r["ag"]
            k = x["market"]
            won = {"home": h > a, "draw": h == a, "away": h < a, "over2.5": h + a > 2, "under2.5": h + a < 3}[k]
            close = c.fair(r, ["over2.5", "under2.5"] if "2.5" in k else ["home", "draw", "away"], "C")
            x.update(won=won, score=f"{h}-{a}",
                     profit=round((x["odds"] - 1) * (1 - c.TAX) if won else -1, 4),
                     clv=round(x["odds"] * close[k] - 1, 4) if close else None)
            break


def main():
    try:
        with open(FILE) as f:
            picks = json.load(f)
    except FileNotFoundError:
        picks = []
    cache = {}

    def data(lg):
        if lg not in cache:
            cache[lg] = c.load(lg)
        return cache[lg]

    settle(picks, data)
    record(picks, data, c.fetch("fixtures.csv"), datetime.now(ZoneInfo("Europe/London")))
    with open(FILE, "w") as f:
        json.dump(picks, f, indent=1)
    print(len(picks), "picks,", sum("won" in x for x in picks), "settled")


if __name__ == "__main__":
    main()
