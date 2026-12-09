#!/usr/bin/env python3
"""Collect the public pre-match football bulletin from iddaa.com.

The site does not publish a historical archive of its own prices. This job
therefore stores first-seen and latest pre-match 1X2 odds from the day the
collector is enabled, then attaches final results when they become available.
"""
import json, os, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

BASE = "https://sportsbookv2.iddaa.com/sportsbook"
STATS = "https://statisticsv2.iddaa.com"
OUT = "data"
BULLETIN_FILE = os.path.join(OUT, "iddaa-bulletin.json")
HISTORY_FILE = os.path.join(OUT, "iddaa-history.json")
TR = ZoneInfo("Europe/Istanbul")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AkritasAI/1.0)", "Accept": "application/json"}

def get_json(url, params=None):
    if params:
        url += ("&" if "?" in url else "?") + urlencode(params)
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))

def category(m):
    t, st, line = m.get("t"), m.get("st"), m.get("sov")
    known = {
        (1, 1): "Maç Sonucu (1-X-2)",
        (2, 88): "İlk Yarı Sonucu (1-X-2)",
        (2, 89): "Karşılıklı Gol",
        (2, 720): "İlk Yarı Karşılıklı Gol",
        (2, 90): "İlk Yarı / Maç Sonucu",
        (2, 717): "İlk Yarı Skor Seçenekleri",
        (2, 718): "İlk Yarı / Maç Skor Kombinasyonları",
    }
    if (t, st) in known:
        return known[(t, st)]
    if t == 2 and st == 101:
        return "Toplam Gol" + (f" ({line})" if line else "")
    if t == 2 and st == 60:
        return "İlk Yarı Toplam Gol" + (f" ({line})" if line else "")
    return str(m.get("n") or m.get("mn") or f"Diğer bahis seçeneği · {st or t or '?'}")

def extract_markets(raw):
    markets = []
    one_x_two = {}
    for m in raw or []:
        opts = []
        for o in m.get("o") or []:
            odd = o.get("odd")
            try:
                odd = round(float(odd), 2) if odd is not None else None
            except (TypeError, ValueError):
                odd = None
            if odd is not None:
                opts.append({"name": str(o.get("n") or "Seçenek"), "odd": odd})
        if not opts:
            continue
        label = category(m)
        markets.append({"category": label, "type": m.get("t"), "subtype": m.get("st"),
                        "line": m.get("sov"), "options": opts})
        if m.get("t") == 1 and m.get("st") == 1:
            for o in opts:
                key = {"1": "1", "0": "X", "2": "2"}.get(o["name"])
                if key:
                    one_x_two[key] = o["odd"]
    return markets, one_x_two

def extract_total_over(raw, target_line):
    """Return the official pre-match over price for the requested full-match goal line."""
    for market in raw or []:
        if market.get("t") != 2 or market.get("st") != 101:
            continue
        line = str(market.get("sov") or "").replace(",", ".")
        try:
            if abs(float(line) - float(target_line)) > 0.001:
                continue
        except (TypeError, ValueError):
            continue
        for option in market.get("o") or []:
            name = str(option.get("n") or "").strip().lower()
            if name in ("üst", "over", "o"):
                try:
                    return round(float(option.get("odd")), 2)
                except (TypeError, ValueError):
                    return None
    return None

def epoch_local_date(value):
    try:
        return datetime.fromtimestamp(float(value), TR).date()
    except (TypeError, ValueError, OSError):
        return None

def fetch_event_detail(event):
    eid = event.get("i")
    raw = event.get("m") or []
    if eid:
        try:
            detail = get_json(f"{BASE}/event/{eid}")
            if detail.get("isSuccess") and detail.get("data"):
                raw = detail["data"].get("m") or raw
        except Exception as exc:
            print(f"detail {eid}: {exc}")
    markets, one_x_two = extract_markets(raw)
    totals = {line: extract_total_over(raw, line) for line in ("2.5", "3.5")}
    return markets, one_x_two, totals

def main():
    os.makedirs(OUT, exist_ok=True)
    now = datetime.now(TR)
    day = now.date()
    events_json = get_json(f"{BASE}/events", {"st": 1, "type": 0, "version": 0})
    if not events_json.get("isSuccess"):
        raise RuntimeError("iddaa.com bülten akışı isSuccess=false döndürdü")
    comp_json = get_json(f"{BASE}/competitions")
    competitions = {str(c.get("i")): c.get("n", "Lig bilgisi yok")
                   for c in (comp_json.get("data") or [])}
    raw_events = (events_json.get("data") or {}).get("events") or []
    todays = [e for e in raw_events if epoch_local_date(e.get("d")) == day]
    history = {}
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, encoding="utf-8") as f:
            history = json.load(f)

    details = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch_event_detail, e): e for e in todays}
        for future in as_completed(futures):
            e = futures[future]
            try:
                details[str(e.get("i"))] = future.result()
            except Exception as exc:
                print(f"event {e.get('i')}: {exc}")
                details[str(e.get("i"))] = ([], {}, {})

    published = []
    for e in todays:
        eid = str(e.get("i") or "")
        if not eid:
            continue
        markets, odds, totals = details.get(eid, ([], {}, {}))
        league = competitions.get(str(e.get("ci")), str(e.get("ci") or "Diğer"))
        kickoff = datetime.fromtimestamp(float(e["d"]), TR).isoformat() if e.get("d") else ""
        item = {
            "id": eid, "kickoff": kickoff, "timestamp": e.get("d"),
            "league": league, "home": e.get("hn") or "",
            "away": e.get("an") or "", "markets": markets, "odds": odds,
            "totals": totals
        }
        published.append(item)
        if odds:
            rec = history.setdefault(eid, {
                "id": eid, "kickoff": kickoff, "league": league,
                "home": item["home"], "away": item["away"],
                "opening": dict(odds), "latest": dict(odds),
                "totals_opening": dict(totals), "totals_latest": dict(totals),
                "result": None
            })
            rec.update({"kickoff": kickoff, "league": league, "home": item["home"], "away": item["away"]})
            if not rec.get("opening"):
                rec["opening"] = dict(odds)
            rec["latest"] = dict(odds)
            rec.setdefault("totals_opening", {})
            rec.setdefault("totals_latest", {})
            for line, price in totals.items():
                if price and line not in rec["totals_opening"]:
                    rec["totals_opening"][line] = price
                if price:
                    rec["totals_latest"][line] = price

    # Collect final scores for recent football fixtures and close their odds archive.
    for back in range(0, 8):
        date = (day - timedelta(days=back)).isoformat()
        try:
            result_json = get_json(f"{STATS}/live-results", {"sportId": 1, "date": date})
            score_map = (result_json.get("data") or {}).get("sc") or {}
            for eid, score in score_map.items():
                rec = history.get(str(eid))
                if not rec or score.get("s") != 6:
                    continue
                home, away = score.get("ht") or {}, score.get("at") or {}
                if "c" not in home or "c" not in away:
                    continue
                h, a = int(home["c"]), int(away["c"])
                rec["result"] = "1" if h > a else "X" if h == a else "2"
                rec["score"] = f"{h}-{a}"
                total_goals = h + a
                rec["total_goals"] = total_goals
                rec["over25"] = total_goals >= 3
                rec["over35"] = total_goals >= 4
        except Exception as exc:
            print(f"results {date}: {exc}")

    published.sort(key=lambda x: (x.get("kickoff", ""), x.get("league", ""), x.get("home", "")))
    bulletin = {
        "source": "iddaa.com",
        "date": day.isoformat(),
        "timezone": "Europe/Istanbul",
        "updated_at": now.isoformat(),
        "event_count": len(published),
        "events": published
    }
    with open(BULLETIN_FILE, "w", encoding="utf-8") as f:
        json.dump(bulletin, f, ensure_ascii=False, separators=(",", ":"))
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, separators=(",", ":"))

    # Mirror the public historical odds dataset into this repository so the
    # browser never depends on third-party CORS/CDN availability.
    archive_path = os.path.join(OUT, "tipsaudit-history.json")
    archive_urls = [
        "https://raw.githubusercontent.com/tipsaudit/track-record-public/main/datasets/tipsaudit-predictions-all.csv",
        "https://cdn.jsdelivr.net/gh/tipsaudit/track-record-public@main/datasets/tipsaudit-predictions-all.csv",
    ]
    archive_rows = []
    for archive_url in archive_urls:
        try:
            req = Request(archive_url, headers=HEADERS)
            with urlopen(req, timeout=60) as response:
                import csv, io
                reader = csv.DictReader(io.TextIOWrapper(response, encoding="utf-8-sig"))
                keep = ["kickoff_utc","date","league","home","away","result",
                        "pin_open_home","pin_open_draw","pin_open_away",
                        "pin_close_home","pin_close_draw","pin_close_away","void_reason"]
                for row in reader:
                    if row.get("void_reason") or str(row.get("result","")).upper() not in ("1","X","2"):
                        continue
                    try:
                        if not all(float(row.get(k) or 0)>1 for k in ("pin_open_home","pin_open_draw","pin_open_away")):
                            continue
                    except ValueError:
                        continue
                    archive_rows.append({k: row.get(k,"") for k in keep})
            break
        except Exception as exc:
            print(f"historical archive mirror: {exc}")
    if archive_rows:
        with open(archive_path, "w", encoding="utf-8") as f:
            json.dump({"source":"TipsAudit","license":"CC BY 4.0",
                       "updated_at":now.isoformat(),"count":len(archive_rows),
                       "rows":archive_rows},f,ensure_ascii=False,separators=(",",":"))
        print(f"Mirrored {len(archive_rows)} historical odds records")
    else:
        print("WARNING: historical archive mirror failed; keeping previous local archive if present")

    print(f"IDDAA bulletin: {len(published)} fixtures for {day.isoformat()}")
    print(f"IDDAA history archive: {len(history)} fixtures")
    if not published:
        print("WARNING: the official feed returned no events for the Istanbul calendar day")

if __name__ == "__main__":
    main()
