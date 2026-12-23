#!/usr/bin/env python3
"""Football value-bet picker. Standard library only.

  python football_picks.py            make picks.csv for upcoming fixtures
                                      (type your bookmaker's odds in my_odds, save, then:)
  python football_picks.py bets       list singles and an accumulator worth betting
  python football_picks.py backtest   replay this season to see if the rules made money
"""
import csv, io, math, os, sys, urllib.request
from datetime import datetime

LEAGUES = ["E0", "E1", "SP1", "D1", "I1", "F1", "N1"]
SEASONS = ["2425", "2526", "2627"]     # oldest to newest
TAX, KELLY, MIN_EDGE = 0.15, 0.25, 0.05
BANKROLL = 100000                      # UGX, change to yours
MODEL_WEIGHT = 0.3                     # the rest is the market's view
MAX_ODDS = 10.0
ACCA_LEGS = 3
BASE = "https://www.football-data.co.uk/"
MARKETS = {"home": "H", "draw": "D", "away": "A", "over2.5": ">2.5", "under2.5": "<2.5",
           "over1.5": ">1.5"}


def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
    text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig", "replace")
    return list(csv.DictReader(io.StringIO(text)))


def date(s):
    return datetime.strptime(s, "%d/%m/%Y" if len(s) == 10 else "%d/%m/%y")


def num(row, key):
    try:
        v = float(row.get(key) or 0)
        return v if v > 1 else None
    except ValueError:
        return None


def load(league):
    rows = []
    for s in SEASONS:
        for r in fetch(f"mmz4281/{s}/{league}.csv"):
            if r.get("FTHG") and r.get("HomeTeam"):
                r.update(d=date(r["Date"]), hg=int(r["FTHG"]), ag=int(r["FTAG"]), season=s)
                rows.append(r)
    return sorted(rows, key=lambda r: r["d"])


def fit(matches, today):
    """Attack and defence strengths; recent games count more (one-year half-life)."""
    teams = {t for m in matches for t in (m["HomeTeam"], m["AwayTeam"])}
    w = [0.5 ** ((today - m["d"]).days / 365) for m in matches]
    home = sum(x * m["hg"] for x, m in zip(w, matches)) / sum(w)
    away = sum(x * m["ag"] for x, m in zip(w, matches)) / sum(w)
    att = dict.fromkeys(teams, 1.0)
    dfn = dict.fromkeys(teams, 1.0)
    for _ in range(25):
        for target, other, is_att in ((att, dfn, True), (dfn, att, False)):
            got = dict.fromkeys(teams, 5.0)    # 5 average goals of caution
            exp = dict.fromkeys(teams, 5.0)
            for x, m in zip(w, matches):
                h, a = m["HomeTeam"], m["AwayTeam"]
                if is_att:
                    sides = ((h, a, m["hg"], home), (a, h, m["ag"], away))
                else:
                    sides = ((a, h, m["hg"], home), (h, a, m["ag"], away))
                for team, opp, goals, base in sides:
                    got[team] += x * goals
                    exp[team] += x * base * other[opp]
            for t in teams:
                target[t] = got[t] / exp[t]
    return home, away, att, dfn


def model_probs(model, h, a):
    home, away, att, dfn = model
    if h not in att or a not in att:
        return None
    lh, la = home * att[h] * dfn[a], away * att[a] * dfn[h]
    pmf = lambda l: [math.exp(-l) * l ** k / math.factorial(k) for k in range(13)]
    p = dict.fromkeys(MARKETS, 0.0)
    for i, x in enumerate(pmf(lh)):
        for j, y in enumerate(pmf(la)):
            p["home" if i > j else "draw" if i == j else "away"] += x * y
            p["over2.5" if i + j > 2 else "under2.5"] += x * y
            if i + j > 1:
                p["over1.5"] += x * y
    return p


def fair(row, keys, suffix):
    """Market average with the margin removed."""
    odds = [num(row, "Avg" + suffix + MARKETS[k]) for k in keys]
    if not all(odds):
        return {}
    total = sum(1 / o for o in odds)
    return {k: 1 / o / total for k, o in zip(keys, odds)}


def over15_from_over25(p25):
    """Find the average total goals that fits the over 2.5 price, then price over 1.5."""
    lo, hi = 0.01, 10.0
    for _ in range(50):
        t = (lo + hi) / 2
        if 1 - math.exp(-t) * (1 + t + t * t / 2) < p25:
            lo = t
        else:
            hi = t
    return 1 - math.exp(-t) * (1 + t)


def blended(row, model):
    m = model_probs(model, row["HomeTeam"], row["AwayTeam"])
    if not m:
        return {}
    market = {**fair(row, ["home", "draw", "away"], ""), **fair(row, ["over2.5", "under2.5"], "")}
    if "over2.5" in market:
        market["over1.5"] = over15_from_over25(market["over2.5"])
    return {k: MODEL_WEIGHT * m[k] + (1 - MODEL_WEIGHT) * q for k, q in market.items()}


def edge(p, odds):
    return p * (1 + (odds - 1) * (1 - TAX)) - 1


def stake(p, odds):
    return max(0, BANKROLL * KELLY * edge(p, odds) / ((odds - 1) * (1 - TAX)))


def min_odds(p):
    return 1 + ((1 + MIN_EDGE) / p - 1) / (1 - TAX)


def get_picks():
    fixtures, out, today = fetch("fixtures.csv"), [], datetime.now()
    for lg in LEAGUES:
        upcoming = [r for r in fixtures if r.get("Div") == lg
                    and date(r["Date"]).date() >= today.date()]
        if not upcoming:
            continue
        model = fit(load(lg), today)
        for r in upcoming:
            for k, p in blended(r, model).items():
                need, best = min_odds(p), num(r, "Max" + MARKETS[k])
                if need <= MAX_ODDS:
                    out.append(dict(date=r["Date"], league=lg, home=r["HomeTeam"], away=r["AwayTeam"],
                                    market=k, chance=round(p, 4), min_odds=round(need, 2),
                                    best_listed=best or "", my_odds=""))
    if not out:
        return []
    # most promising first
    out.sort(key=lambda x: -(float(x["best_listed"] or 0) / x["min_odds"]))
    return out


def make_picks():
    out = get_picks()
    if not out:
        sys.exit("No upcoming fixtures with odds in the file yet. Try again later.")
    with open("picks.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"picks.csv written with {len(out)} rows. Fill in my_odds, then run: bets")


def show_bets():
    good = []
    with open("picks.csv", newline="") as f:
        for r in csv.DictReader(f):
            odds, p = num(r, "my_odds"), float(r["chance"])
            if odds and odds <= MAX_ODDS and edge(p, odds) >= MIN_EDGE:
                good.append((edge(p, odds), p, odds, r))
    if not good:
        print("No bet today. Nothing you priced beats the threshold.")
        return
    good.sort(key=lambda g: -g[0])
    print("SINGLES")
    best = {}
    for e, p, o, r in good:
        match = (r["home"], r["away"])
        if match in best:          # one bet per match
            continue
        best[match] = (e, p, o, r)
        print(f"  {r['date']} {r['home']} v {r['away']}: {r['market']} @ {o}  "
              f"edge {e:.1%}  stake {stake(p, o):,.0f}")
    legs = list(best.values())[:ACCA_LEGS]
    if len(legs) > 1:
        p, o = math.prod(g[1] for g in legs), math.prod(g[2] for g in legs)
        print(f"\nACCUMULATOR (instead of those singles, not as well): odds {o:.2f}, "
              f"win chance {p:.1%}, edge {edge(p, o):.1%}, stake {stake(p, o):,.0f}")
        for g in legs:
            print(f"  {g[3]['home']} v {g[3]['away']}: {g[3]['market']} @ {g[2]}")


def backtest():
    n, profit, clv = 0, 0.0, []
    for lg in LEAGUES:
        data, model, fitted = load(lg), None, None
        for r in (m for m in data if m["season"] == SEASONS[-1]):
            if fitted is None or (r["d"] - fitted).days >= 7:
                model, fitted = fit([m for m in data if m["d"] < r["d"]], r["d"]), r["d"]
            options = []
            for k, p in blended(r, model).items():
                o = num(r, "Max" + MARKETS[k])
                if o and o <= MAX_ODDS and edge(p, o) >= MIN_EDGE:
                    options.append((edge(p, o), k, o))
            if not options:
                continue
            _, k, o = max(options)
            goals = r["hg"] + r["ag"]
            won = {"home": r["hg"] > r["ag"], "draw": r["hg"] == r["ag"], "away": r["hg"] < r["ag"],
                   "over2.5": goals > 2, "under2.5": goals < 3}[k]
            n += 1
            profit += (o - 1) * (1 - TAX) if won else -1
            keys = ["over2.5", "under2.5"] if "2.5" in k else ["home", "draw", "away"]
            close = fair(r, keys, "C")
            if close:
                clv.append(o * close[k] - 1)
    if not n:
        print("The rules found no bets this season.")
        return
    print(f"{n} flat bets, return after tax {profit / n:+.1%} per bet")
    if clv:
        print(f"Average closing line value {sum(clv) / len(clv):+.1%}")
    print("Uses the best listed price, which your bookmaker may not match.")


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))    # keep picks.csv beside the script
    choice = (sys.argv[1:] or [""])[0]
    if not choice:
        answer = input("1 = new picks, 2 = show bets, 3 = backtest: ").strip()
        choice = {"1": "picks", "2": "bets", "3": "backtest"}.get(answer, "")
    actions = {"picks": make_picks, "bets": show_bets, "backtest": backtest}
    if choice in actions:
        actions[choice]()
    else:
        print("Nothing done. Choose 1, 2 or 3.")
