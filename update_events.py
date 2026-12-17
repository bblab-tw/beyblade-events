#!/usr/bin/env python3
"""Draft: refresh index.html EVENTS from beybladeai.com/events/ without an LLM.

Runs in GitHub Actions (daily 06:00 Asia/Taipei = 22:00 UTC previous day).
Safety: refuses to write if parsed count is implausibly low, so a source
outage / layout change leaves the previous snapshot untouched instead of
publishing an empty or partial list.
"""
import json, re, sys, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

SOURCE = "https://beybladeai.com/events/"
CITIES = ["台北市","新北市","桃園市","台中市","台南市","高雄市","基隆市","新竹市",
          "嘉義市","新竹縣","苗栗縣","彰化縣","南投縣","雲林縣","嘉義縣","屏東縣",
          "宜蘭縣","花蓮縣","台東縣","澎湖縣","金門縣","連江縣"]
MIN_EVENTS = 100  # current snapshot has 238; a big drop means parse failure

class EventListParser(HTMLParser):
    """Collect (href, title, trailing_text) for each /events/<id>/ anchor."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.cur, self.in_a = [], None, False
    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        if tag == "a" and re.fullmatch(r"/events/[^/]+/", href or ""):
            self.cur = {"href": href, "title": "", "rest": ""}
            self.in_a = True
    def handle_endtag(self, tag):
        if tag == "a" and self.in_a:
            self.in_a = False
            self.items.append(self.cur)
        elif tag == "li":
            self.cur = None
    def handle_data(self, data):
        if self.cur is None:
            return
        self.cur["title" if self.in_a else "rest"] += data

def parse(html, today):
    p = EventListParser(); p.feed(html)
    events = []
    for it in p.items:
        rest = " ".join(it["rest"].split())
        m = re.search(r"(\d{4})/(\d{2})/(\d{2})（.）\s*(\d{2}:\d{2})・(.+)", rest)
        if not m:
            continue
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        if date < today:            # drop past events, like the current snapshot
            continue
        tail = m.group(5)
        location, _, meta = tail.partition("・")
        location = location.strip()
        city = next((c for c in CITIES if location.startswith(c)), None)
        venue = (location[len(city):].strip() or city) if city else location
        title = " ".join(it["title"].split())
        level = next((lv for lv in ("G3", "G2", "G1")
                      if f"{lv}官方賽" in title or f"{lv}官方賽" in meta), "other")
        cap = re.search(r"上限\s*(\d+)\s*人", meta)
        fee = re.search(r"報名費\s*\$(\d+)", meta)
        events.append({
            "id": it["href"], "title": title, "date": date, "time": m.group(4),
            "city": city, "venue": venue, "level": level,
            "capacity": int(cap.group(1)) if cap else None,
            "fee": int(fee.group(1)) if fee else None,
            "division": None, "url": "https://beybladeai.com" + it["href"],
        })
    events.sort(key=lambda e: (e["date"], e["time"]))
    return events

def main():
    taipei = timezone(timedelta(hours=8))
    now = datetime.now(taipei)
    html = urllib.request.urlopen(
        urllib.request.Request(SOURCE, headers={"User-Agent": "bblab-tw-events-updater"}),
        timeout=30).read().decode("utf-8", "replace")
    events = parse(html, now.strftime("%Y-%m-%d"))
    if len(events) < MIN_EVENTS:
        print(f"Only {len(events)} events parsed; keeping old snapshot.", file=sys.stderr)
        return 1
    page = Path("index.html")
    s = page.read_text(encoding="utf-8")
    s, n = re.subn(r"var EVENTS = \[.*?\];",
                   "var EVENTS = " + json.dumps(events, ensure_ascii=False) + ";",
                   s, count=1, flags=re.S)
    assert n == 1, "EVENTS block not found"
    s = re.sub(r'var SNAPSHOT_DATE = "[^"]*";',
               f'var SNAPSHOT_DATE = "{now:%Y-%m-%d}";', s, count=1)
    s = re.sub(r"資料快照 \d{4}/\d{2}/\d{2}( \d{2}:\d{2}（台北時間）)?",
               f"資料快照 {now:%Y/%m/%d %H:%M}（台北時間）", s)
    page.write_text(s, encoding="utf-8")
    print(f"{len(events)} events, snapshot {now:%Y-%m-%d %H:%M} Taipei")
    return 0

if __name__ == "__main__":
    sys.exit(main())
