"""
update_prices.py — ดึงราคายางท้องถิ่นจากสมาคมยางพาราไทย แล้วเขียน prices.json ให้แอป "คนตัดยาง"

แหล่งข้อมูล 1: https://www.thainr.com/th/?detail=pr-local  (สมาคมยางพาราไทย ราคาเสนอซื้อ บาท/กก.)
แหล่งข้อมูล 2: https://rakakaset.com/ยางพารา/  (ยางแผ่นดิบชั้น 3 เฉลี่ยทั้งประเทศ อ้างอิง สศก.)
ตารางรายวันของเดือนปัจจุบัน 1 แถวต่อ 1 วันทำการ เรียงคอลัมน์ดังนี้
  วันที่ | ยางแผ่นดิบ: หาดใหญ่ คลองแงะ ตรัง ภูเก็ต สุราษฎร์ธานี เฉลี่ย | ยางลูกขุน | ขี้ยางก้อนถ้วย | น้ำยาง*

หลักความปลอดภัย: ถ้าอ่านหน้าเว็บไม่ได้ หรือตัวเลขผิดปกติ จะ "ไม่แก้ไฟล์" และจบด้วยรหัสผิดพลาด
แอปจะยังแสดงราคาเดิมพร้อมแถบเตือนว่าราคาเก่า และผู้ดูแลยังใช้ price-admin.html ได้

รัน:  python scripts/update_prices.py            (ดึงจากเว็บ เขียน prices.json)
      python scripts/update_prices.py --file a.html --file2 b.html --dry   (ทดสอบกับไฟล์)
ไม่ต้องติดตั้งไลบรารีเพิ่ม (ใช้ Python มาตรฐาน)
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

URL = "https://www.thainr.com/th/?detail=pr-local"
OUT = Path(__file__).resolve().parent.parent / "prices.json"
BKK = timezone(timedelta(hours=7))
TH_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
             "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]

# ตำแหน่งคอลัมน์ราคา (นับหลังคอลัมน์วันที่) → รายการที่แอปแสดง
# basis: "drc" = ราคาต่อ กก. เนื้อยางแห้ง (คำนวณด้วย %DRC), "weight" = ราคาต่อ กก. ที่ชั่งได้
ITEMS = [
    {"id": "latex",      "col": 8, "name": "น้ำยางสด",                 "basis": "drc",    "name_en": "Field latex"},
    {"id": "usss_trang", "col": 2, "name": "ยางแผ่นดิบ (ตลาดตรัง)",      "basis": "weight", "name_en": "Unsmoked sheet (Trang market)"},
    {"id": "usss",       "col": 5, "name": "ยางแผ่นดิบ (เฉลี่ย 5 ตลาด)", "basis": "weight", "name_en": "Unsmoked sheet (5-market avg.)"},
    {"id": "cup",        "col": 7, "name": "ขี้ยางก้อนถ้วย",            "basis": "drc",    "name_en": "Cup lump"},
]
N_COLS = 9


class _Rows(HTMLParser):
    """เก็บข้อความทุกเซลล์ของทุก <tr> ในหน้า โดยไม่ขึ้นกับ class/id ของตาราง"""
    def __init__(self):
        super().__init__()
        self.rows, self._row, self._cell, self.text = [], None, None, []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)


def _num(s: str):
    s = s.replace(",", "").strip()
    return float(s) if re.fullmatch(r"\d+(\.\d+)?", s) else None


def parse_thainr(page: str, today: date | None = None) -> dict:
    p = _Rows()
    p.feed(page)
    full_text = html.unescape(" ".join(p.text))

    # เดือน/ปีของตาราง: จากข้อความ "พฤศจิกายน 2569" หรือ "ปรับปรุงล่าสุด 26/11/2569"
    month = year = None
    m = re.search(r"(\d{1,2})/(\d{1,2})/(25\d\d)", full_text)
    if m:
        month, year = int(m.group(2)), int(m.group(3)) - 543
    else:
        for i, name in enumerate(TH_MONTHS):
            m = re.search(name + r"\s*(25\d\d)", full_text)
            if m:
                month, year = i + 1, int(m.group(1)) - 543
                break
    if not month:
        today = today or datetime.now(BKK).date()
        month, year = today.month, today.year

    data = []  # (day, [9 ราคา])
    for row in p.rows:
        if len(row) < N_COLS + 1:
            continue
        dm = re.match(r"^(\d{1,2})(?:/\d{1,2}/\d{2,4})?$", row[0])
        vals = [_num(c) for c in row[1:N_COLS + 1]]
        if dm and all(v is not None for v in vals) and 1 <= int(dm.group(1)) <= 31:
            data.append((int(dm.group(1)), vals))
    if not data:
        raise ValueError("ไม่พบแถวราคาในตาราง (หน้าเว็บอาจเปลี่ยนรูปแบบ หรือยังไม่มีข้อมูลของเดือนนี้)")

    data.sort(key=lambda r: r[0], reverse=True)
    day, cur = data[0]
    prev = data[1][1] if len(data) > 1 else None

    # ตรวจความสมเหตุสมผล
    for v in cur:
        if not 10 <= v <= 400:
            raise ValueError(f"ราคาผิดปกติ: {v}")
    avg5 = sum(cur[0:5]) / 5
    if abs(avg5 - cur[5]) > 0.6:
        raise ValueError(f"ค่าเฉลี่ยยางแผ่นดิบไม่ตรงกับ 5 ตลาด ({avg5:.2f} ≠ {cur[5]}) ลำดับคอลัมน์อาจเปลี่ยน")

    items = []
    for it in ITEMS:
        price = cur[it["col"]]
        change = round(price - prev[it["col"]], 2) if prev else 0
        items.append({"id": it["id"], "name": it["name"], "name_en": it["name_en"], "price": price, "change": change, "basis": it["basis"],
                      "date": date(year, month, day).isoformat(), "src": "thainr"})

    return {
        "updated": date(year, month, day).isoformat(),
        "source": "สมาคมยางพาราไทย (thainr.com) ราคาเสนอซื้อในตลาดท้องถิ่น",
        "source_url": URL,
        "fetched_at": datetime.now(BKK).isoformat(timespec="minutes"),
        "auto": True,
        "items": items,
    }


# ---------------------------------------------------------------- แหล่งที่ 2: ราคาเกษตร (rakakaset.com)
URL2 = "https://rakakaset.com/ยางพารา/"
TH_ABBR = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def parse_rakakaset(page: str) -> dict:
    """ตาราง 'ราคายางแผ่นดิบชั้น 3 ย้อนหลัง 30 วัน': วันที่ | ต่ำสุด | เฉลี่ย | สูงสุด | หมายเหตุ
    (ข้อมูลอ้างอิง สศก.) ใช้แถวล่าสุดที่ไม่ใช่ค่า 'ประมาณ'"""
    p = _Rows()
    p.feed(page)
    rows = []
    for row in p.rows:
        if len(row) < 4:
            continue
        m = re.match(r"^(\d{1,2})\s*(\S+)\s*(25\d\d)$", row[0])
        if not m or m.group(2) not in TH_ABBR:
            continue
        lo, avg, hi = (_num(c) for c in row[1:4])
        if None in (lo, avg, hi):
            continue
        note = row[4] if len(row) > 4 else ""
        d = date(int(m.group(3)) - 543, TH_ABBR.index(m.group(2)) + 1, int(m.group(1)))
        rows.append((d, lo, avg, hi, "ประมาณ" in note))
    real = sorted([r for r in rows if not r[4]], key=lambda r: r[0], reverse=True)
    if not real:
        raise ValueError("rakakaset: ไม่พบแถวราคา")
    d, lo, avg, hi, _ = real[0]
    if not (10 <= lo <= avg <= hi <= 400):
        raise ValueError(f"rakakaset: ราคาผิดปกติ {lo}/{avg}/{hi}")
    change = round(avg - real[1][2], 2) if len(real) > 1 else 0
    return {"id": "usss_nat", "name": "ยางแผ่นดิบชั้น 3 (เฉลี่ยทั้งประเทศ)", "name_en": "Unsmoked sheet grade 3 (national avg.)", "price": avg, "change": change,
            "basis": "weight", "low": lo, "high": hi, "date": d.isoformat(), "src": "rakakaset"}


def fetch(url: str = URL) -> str:
    url = urllib.parse.quote(url, safe=":/?=&%")
    req = urllib.request.Request(url, headers={
        "User-Agent": "KonTadYang-price-bot/1.0 (school project; once per weekday)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    for enc in ("utf-8", "tis-620", "cp874"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


SOURCES_EN = {
    "thainr": "Thai Rubber Association (thainr.com)",
    "rakakaset": "Rakakaset.com (ref. Office of Agricultural Economics)",
}
SOURCES = {
    "thainr": "สมาคมยางพาราไทย (thainr.com)",
    "rakakaset": "ราคาเกษตร (rakakaset.com) อ้างอิงสำนักงานเศรษฐกิจการเกษตร",
}


def build(page1: str | None, page2: str | None, old: dict | None = None) -> dict:
    """เลือก "แหล่งเดียว" ที่ราคาล่าสุดใหม่กว่า ถ้าวันที่เท่ากันใช้สมาคมยางพาราไทย (มีหลายชนิดยาง รวมตลาดตรัง)"""
    cands, errors = [], []
    try:
        if page1 is None:
            raise ValueError("thainr: ดึงหน้าเว็บไม่ได้")
        items = parse_thainr(page1)["items"]
        cands.append((items[0]["date"], 1, "thainr", items))
    except ValueError as e:
        errors.append(str(e))
    try:
        if page2 is None:
            raise ValueError("rakakaset: ดึงหน้าเว็บไม่ได้")
        it = parse_rakakaset(page2)
        cands.append((it["date"], 0, "rakakaset", [it]))
    except ValueError as e:
        errors.append(str(e))
    if not cands:
        raise ValueError("ทุกแหล่งดึงไม่ได้: " + "; ".join(errors))
    d, _, src, items = max(cands)
    # ตรวจไขว้: ยางแผ่นดิบเฉลี่ยของ 2 แหล่งไม่ควรต่างกันเกิน 15%
    if len(cands) == 2:
        a = next(i for i in cands[0][3] if i["id"] == "usss")
        b = cands[1][3][0]
        if abs(a["price"] - b["price"]) / b["price"] > 0.15:
            errors.append(f"เตือน: ราคายางแผ่นดิบ 2 แหล่งต่างกันมาก ({a['price']} vs {b['price']})")
    return {
        "updated": d,
        "source": SOURCES[src],
        "source_en": SOURCES_EN[src],
        "source_url": URL if src == "thainr" else URL2,
        "fetched_at": datetime.now(BKK).isoformat(timespec="minutes"),
        "auto": True,
        "items": items,
        "warnings": errors,
    }


def _get(url):
    try:
        return fetch(url)
    except Exception as e:  # เครือข่าย/เว็บล่ม
        print("ดึงไม่ได้:", url, e, file=sys.stderr)
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="HTML ของ thainr (ทดสอบ)")
    ap.add_argument("--file2", help="HTML ของ rakakaset (ทดสอบ)")
    ap.add_argument("--dry", action="store_true", help="แสดงผล ไม่เขียน prices.json")
    a = ap.parse_args()
    if a.file or a.file2:
        p1 = Path(a.file).read_text(encoding="utf-8") if a.file else None
        p2 = Path(a.file2).read_text(encoding="utf-8") if a.file2 else None
    else:
        p1, p2 = _get(URL), _get(URL2)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    try:
        new = build(p1, p2, old)
    except ValueError as e:
        print("ไม่อัปเดต:", e, file=sys.stderr)
        sys.exit(1)
    for w in new["warnings"]:
        print(f"::warning::{w}")   # ขึ้นเป็นคำเตือนสีเหลืองในแท็บ Actions
    strip = lambda d: {k: v for k, v in d.items() if k not in ("fetched_at", "warnings")}
    if strip(old) == strip(new):
        print("ราคาไม่เปลี่ยน (ล่าสุด", new["updated"], ")")
        return
    text = json.dumps(new, ensure_ascii=False, indent=2) + "\n"
    if a.dry:
        print(text)
    else:
        OUT.write_text(text, encoding="utf-8")
        print("อัปเดตราคา ล่าสุดวันที่", new["updated"])


if __name__ == "__main__":
    main()
