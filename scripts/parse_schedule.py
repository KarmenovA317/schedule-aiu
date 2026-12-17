"""Parse ALL 1st-year groups from '1-курс с изменениями.pdf' using table cell geometry (pdfplumber).

Layout notes (verified visually on 200/300-dpi renders):
- One wide Excel sheet with days side-by-side was printed page by page, so the
  trailing DEU column(s) of day N spill onto the LEFT edge of page N+1.
  Proof: overflowing glyphs of "D302"/"D 205" continue across page borders in the same row.
- Cells come from drawn table lines, so merged cells keep their full span; a lesson
  is assigned to every group column it covers, plus every group named in its text
  (e.g. "KAZ A2 EIT26-3,4 BMT26-1" -> EIT26-3, EIT26-4, BI26-1).
- DEU columns (A/2, B1/B2) are not tied to a group -> assigned to all groups.
  A DEU cell spanning both level columns becomes two lessons (A2 and B1/B2).

Usage: python scripts/parse_schedule.py "1-курс итоговое.pdf" public/data/schedule.json [previous schedule.json]
"""
import json, re, sys
from collections import defaultdict
from datetime import date, datetime, timezone
import pdfplumber

PDF, OUT = sys.argv[1], sys.argv[2]
KEEP = sys.argv[3] if len(sys.argv) > 3 else None  # previous schedule.json: days before the PDF's first date are kept
GROUPS = ["EIT26-1", "EIT26-2", "EIT26-3", "EIT26-4", "BI26-1"]
ALIASES = {"BMT26-1": "BI26-1", "ВМТ26-1": "BI26-1"}  # KAZ cells name BI26-1 as BMT26-1
SLOTS = [("08:00", "09:30"), ("10:00", "11:30"), ("12:30", "14:00"), ("14:30", "16:00"), ("16:30", "18:00")]
DEU_ROOM = {"Лукас": "D205", "Ержигит": "D302"}
DEU_STEM = {"Лукас": "Лук", "Ержигит": "ржи"}  # cell text can be garbled by overlapping glyphs
# rooms clipped at the right page edge, read from the spill on the next page (verified on renders)
ROOM_FIX = {("2026-12-02", 4, "KAZ A2 EIT26-3,4 BMT26-1"): "Д207"}
HOLIDAYS = {"2026-12-16": "День Независимости"}
DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
TIME_TAIL = re.compile(r"\d{1,2}:\d{2}-\d{1,2}:\d{2}$")
HEADER_RE = re.compile(r"^(EIT26-\d|BI26-1|A/2|B1/B2|[А-ЯЁ]+)$")
notes = []


def norm(t):
    t = " ".join(t.split())
    return t.replace("ЕЕ", "EE").replace("А/2", "A/2").replace("В1/В2", "B1/B2").replace("ВМТ", "BMT")


def is_yellow(col):
    return isinstance(col, (list, tuple)) and len(col) == 3 and col[0] > .95 and col[1] > .95 and col[2] < .2


def ovl(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def named_groups(t):
    """Groups explicitly listed in cell text: 'EIT26-3,4 BMT26-1' -> {EIT26-3, EIT26-4, BI26-1}."""
    out = set()
    for pre, nums in re.findall(r"(EIT|BMT|BI)-?26-([\d,]+)", t):
        for n in nums.split(","):
            if n:
                out.add(ALIASES.get(f"{pre}26-{n}", f"{pre}26-{n}"))
    return out


def parse_text(t):
    subj = t.split()[0]
    rooms = re.findall(r"(?:[ДDБB]\s?\d{3}|(?<![\d-])\d{3}(?!\d))", t)
    rooms = list(dict.fromkeys(r.replace(" ", "") for r in rooms))
    les = dict(subject=subj, type="class", labGroup=None, level=None, teacher=None, room=rooms[0] if rooms else None)
    if subj == "EE":
        if "лекция" in t: les["type"] = "lecture"
        elif "практика" in t: les["type"] = "practice"
        elif "лаб" in t:
            les["type"] = "lab"
            m = re.search(r"п([12])", t)
            les["labGroup"] = f"p{m.group(1)}" if m else None
    elif subj == "HIS":
        les["type"] = "lecture" if re.search(r"\bL\b", t) else "practice"
    elif subj == "STEM":
        m = re.match(r"STEM\s+(.+?)\s+[ДD]\s?\d{3}", t)
        les["teacher"] = m.group(1) if m else None
    elif subj == "KAZ":
        les["type"] = "language"
        les["level"] = "A2" if re.search(r"\bA2\b", t) else "B1/B2"
    return les


pdf = pdfplumber.open(PDF)
lessons, days = [], {}
END_SLOT = {"9:30": 0, "11:30": 1, "14:00": 2, "16:00": 3, "18:00": 4}
TIME_END = re.compile(r"-(\d{1,2}:\d{2})$")
WEEK0 = date(2026, 11, 23)  # Monday of week 13


def page_cells(page):
    """Table cells with text. Text is built from words: a word belongs to the cell where it STARTS
    (overflowing glyphs like the '7' of 'Д207' clipped into the neighbour cell stay with their owner);
    a word crossing a border is split there unless the tail is only digits (clipped room number)."""
    raw = []
    for tb in page.find_tables({"vertical_strategy": "lines", "horizontal_strategy": "lines",
                                "snap_tolerance": 3, "join_tolerance": 3, "intersection_tolerance": 4}):
        raw += [dict(x0=x0, x1=x1, top=top, bot=bot, parts=[]) for x0, top, x1, bot in tb.cells]

    def find(x, y):
        best = [c for c in raw if c["x0"] - .5 <= x < c["x1"] + .5 and c["top"] - .5 <= y < c["bot"] + .5]
        return min(best, key=lambda c: (c["x1"] - c["x0"]) * (c["bot"] - c["top"])) if best else None

    for w in page.extract_words(x_tolerance=1.2, y_tolerance=2, keep_blank_chars=False, return_chars=True):
        frags, cur, cell = [], [], None
        for ch in w["chars"]:
            c = find((ch["x0"] + ch["x1"]) / 2, (ch["top"] + ch["bottom"]) / 2)
            if c is not cell and cur:
                frags.append((cell, cur)); cur = []
            cell = c; cur.append(ch)
        if cur: frags.append((cell, cur))
        owner = frags[0][0]
        for i, (c, chs) in enumerate(frags):
            txt = "".join(ch["text"] for ch in chs)
            tgt = owner if (i > 0 and txt.isdigit()) or c is None else c
            if tgt is None: continue
            if tgt is owner and i > 0 and owner["parts"]:
                owner["parts"][-1] = (owner["parts"][-1][0], owner["parts"][-1][1], owner["parts"][-1][2] + txt)
            else:
                tgt["parts"].append((round(chs[0]["top"] / 4), chs[0]["x0"], txt))
    for c in raw:
        c["t"] = norm(" ".join(p[2] for p in sorted(c["parts"])))
    # yellow fill marks Combinatorics inside the STEM block (PDF of 11.12.2026)
    yellow = [r for r in page.rects if r.get("fill") and is_yellow(r.get("non_stroking_color"))]
    for c in raw:
        area = (c["x1"] - c["x0"]) * (c["bot"] - c["top"])
        c["yellow"] = area > 0 and any(ovl(c["x0"], c["x1"], r["x0"], r["x1"]) * ovl(c["top"], c["bot"], r["top"], r["bottom"]) >= 0.5 * area for r in yellow)
    # clipped room digits that landed at the start of the right neighbour: "…Д20" | "2STEM…" -> "…Д202" | "STEM…"
    for c in raw:
        m = re.match(r"^(\d{1,2})(?=[^\d\s])", c["t"])
        if not m: continue
        left = [o for o in raw if abs(o["x1"] - c["x0"]) < 1 and ovl(o["top"], o["bot"], c["top"], c["bot"]) > 3
                and re.search(r"[ДD]\s?\d{1,2}$", o["t"]) and len(re.search(r"\d+$", o["t"]).group()) + len(m.group(1)) == 3]
        if left:
            left[0]["t"] += m.group(1)
            c["t"] = c["t"][len(m.group(1)):]
    return raw


for pi, page in enumerate(pdf.pages, start=1):
    cells = page_cells(page)
    cols = {}
    for c in cells:
        if c["t"] in GROUPS and c["t"] not in cols:
            cols[c["t"]] = (c["x0"], c["x1"])
    assert set(cols) == set(GROUPS), (pi, cols)
    date_cells = sorted([c for c in cells if DATE_RE.match(c["t"])], key=lambda c: c["top"])
    dx = date_cells[0]["x0"]
    # time column: the 5 cells under each date cell (text may be garbled by overflowing DEU glyphs)
    time_cells = [c for c in cells if abs(c["x0"] - dx) < 2 and not DATE_RE.match(c["t"])]
    # DEU level columns: header cells "A/2" / "B1/B2"; left of the date column -> previous day (spill), right -> this day
    deu_cols = {}
    for c in cells:
        if c["t"] in ("A/2", "B1/B2"):
            deu_cols.setdefault((round(c["x0"]), round(c["x1"])), "A2" if c["t"] == "A/2" else "B1/B2")

    blocks = []
    for wi, dc in enumerate(date_cells):
        mo, dd, yy = map(int, DATE_RE.match(dc["t"]).groups())
        d = date(yy, mo, dd)
        assert d.weekday() == pi - 1, (pi, d)
        nxt = date_cells[wi + 1]["top"] if wi + 1 < len(date_cells) else 1e9
        rows = sorted([c for c in time_cells if dc["bot"] - 1 <= c["top"] < nxt], key=lambda c: c["top"])[:5]
        for si, r in enumerate(rows):
            m = TIME_END.search(r["t"])
            if m and m.group(1) in END_SLOT: assert END_SLOT[m.group(1)] == si, (pi, d, r["t"])
            elif r["t"]: notes.append(f"{d}: время слота {si + 1} нечитаемо «{r['t']}» → по позиции строки")
        assert len(rows) == 5, (pi, d, len(rows))
        blocks.append((d, rows))
        days.setdefault(d.isoformat(), {"week": 13 + (d - WEEK0).days // 7})

        for c in cells:
            t = c["t"]
            if not t or c in time_cells or DATE_RE.match(t) or HEADER_RE.match(t): continue
            if c["x0"] < dx: continue  # left spill columns (DEU of previous day) handled below
            if any(ovl(c["x0"], c["x1"], x0, x1) > 3 for (x0, x1) in deu_cols): continue
            hit = [si for si, r in enumerate(rows) if ovl(c["top"], c["bot"], r["top"], r["bot"]) >= 3]
            if not hit: continue
            if "DEU" in t or any(stem in t for stem in DEU_STEM.values()):
                notes.append(f"{d}: DEU вне столбцов A/2, B1/B2: «{t}»"); continue
            spanned = [g for g, (gx0, gx1) in cols.items() if ovl(c["x0"], c["x1"], gx0, gx1) >= 0.5 * (gx1 - gx0)]
            named = named_groups(t)
            # groups named in the text win: long text can overflow into a neighbour's empty column
            groups = named or set(spanned)
            if named and set(spanned) - named:
                notes.append(f"{d} {SLOTS[hit[0]][0]}: «{t}» заходит в столбцы {sorted(set(spanned) - named)}, а в тексте {sorted(named)} → беру группы из текста")
            if named - set(spanned):
                notes.append(f"{d} {SLOTS[hit[0]][0]}: «{t}» добавлено группам {sorted(named - set(spanned))} по тексту (ячейка вне их столбцов)")
            if len(hit) > 1:
                notes.append(f"{d}: ячейка на несколько строк «{t}» → слоты {[h + 1 for h in hit]}")
            for si in hit:
                les = parse_text(t)
                if c["yellow"] and les["subject"] == "STEM":
                    les["subject"] = "COMB"
                les["room"] = les["room"] or ROOM_FIX.get((d.isoformat(), si + 1, t))
                if not les["room"]:
                    notes.append(f"{d} {SLOTS[si][0]}: нет аудитории в «{t}»")
                les.update(date=d.isoformat(), slot=si + 1, groups=[g for g in GROUPS if g in groups], raw=t)
                lessons.append(les)

    for (x0, x1), lvl in deu_cols.items():
        for d, rows in blocks:
            target = d if x0 > dx else date.fromordinal(d.toordinal() - 1)
            for si, r in enumerate(rows):
                for c in cells:
                    names = [n for n, stem in DEU_STEM.items() if stem in c["t"]]
                    if len(names) != 1: continue
                    if ovl(c["top"], c["bot"], r["top"], r["bot"]) < 3: continue
                    if ovl(c["x0"], c["x1"], x0, x1) < 0.5 * (x1 - x0): continue
                    if c["x1"] - c["x0"] > 1.6 * (x1 - x0):
                        notes.append(f"{target} {SLOTS[si][0]}: DEU {names[0]} — объединённая ячейка на оба уровня → две записи")
                    lessons.append(dict(subject="DEU", type="language", labGroup=None, level=lvl, teacher=names[0],
                                        room=DEU_ROOM[names[0]], date=target.isoformat(), slot=si + 1,
                                        groups=list(GROUPS), raw=f"DEU {names[0]} {DEU_ROOM[names[0]]}"))

# keep days outside the PDF's date range from the previous schedule.json
# (past weeks the new PDF no longer lists, and weeks added later in admin mode)
first, last = min(days), max(days)
kept, prev_version, prev = [], 0, None
if KEEP:
    try:
        prev = json.load(open(KEEP))
        outside = lambda ds: ds < first or ds > last
        for dd in prev["days"]:
            if outside(dd["date"]):
                days[dd["date"]] = {k: dd[k] for k in ("week", "holiday") if k in dd}
        kept = [dict(l) for l in prev["lessons"] if outside(l["date"])]
        notes.append(f"сохранено из {KEEP.split('/')[-1]}: {len(kept)} записей вне диапазона {first} – {last}")
        prev_version = prev["meta"].get("version", 0)
    except FileNotFoundError:
        pass

# dedupe parsed lessons (kept ones are taken as they are) + ids
seen, final = set(), []
for l in sorted(lessons, key=lambda l: (l["date"], l["slot"], l["subject"], l["level"] or "", l["labGroup"] or "", l["raw"])):
    k = (l["date"], l["slot"], l["raw"], l["level"], tuple(l["groups"]))
    if k in seen: continue
    seen.add(k)
    final.append(l)
final = sorted(final + kept, key=lambda l: (l["date"], l["slot"]))  # stable: keeps the order inside a slot
# unchanged lessons keep their previous id (admin drafts are merged by id), the rest get fresh ones
def same_key(l):
    return tuple(str(l.get(k)) for k in ("date", "slot", "groups", "subject", "type", "labGroup", "level", "teacher", "room", "title"))

old_ids = defaultdict(list)
for l in (prev["lessons"] if prev else []):
    old_ids[same_key(l)].append(l["id"])
used = {l["id"] for l in (prev["lessons"] if prev else [])}
# new ids start after the highest one in use: an id freed earlier may still sit in someone's admin draft
n = max((int(i[1:]) for i in used if re.fullmatch(r"l\d+", i)), default=0)
for l in final:
    if old_ids[same_key(l)]:
        l["id"] = old_ids[same_key(l)].pop(0)
        continue
    while True:
        n += 1
        if f"l{n:04d}" not in used: break
    l["id"] = f"l{n:04d}"

day_list = []
for ds in sorted(days):
    dd = {"date": ds, "week": days[ds]["week"]}
    holiday = days[ds].get("holiday") or (HOLIDAYS.get(ds) if first <= ds <= last else None)
    if holiday: dd["holiday"] = holiday
    day_list.append(dd)

KEYS = ("id", "date", "slot", "groups", "subject", "type", "labGroup", "level", "teacher", "room", "raw")
data = {
    "meta": {"title": "Schedule AIU", "version": prev_version + 1,
             "updatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
             "source": PDF.split("/")[-1], "timezone": "Asia/Almaty"},
    "groups": GROUPS,
    "slots": [{"n": i + 1, "start": s, "end": e} for i, (s, e) in enumerate(SLOTS)],
    "days": day_list,
    "lessons": [{**{k: l.get(k) for k in KEYS}, **({"title": l["title"]} if l.get("title") else {})} for l in final],
}
json.dump(data, open(OUT, "w"), ensure_ascii=False, indent=1)

# ---------- report ----------
def tag(l):
    x = {"lecture": "лек", "practice": "пр", "lab": f"лаб {l['labGroup']}", "language": l["level"], "class": l["teacher"] or ""}[l["type"]]
    return f"{l['subject']}[{x}] {l['room'] or '—'}"

def clash(a, b):
    """Could one student see both? Different levels of the same language or different lab subgroups never clash."""
    if a["subject"] == b["subject"] and a["level"] and b["level"] and a["level"] != b["level"]: return False
    if a["labGroup"] and b["labGroup"] and a["labGroup"] != b["labGroup"]: return False
    return True

print(f"Всего записей: {len(final)}   (дней: {len(day_list)})\n")
WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб"]
for g in GROUPS:
    mine = [l for l in final if g in l["groups"]]
    nodeu = [l for l in mine if l["subject"] != "DEU"]
    print(f"══ {g}: {len(nodeu)} пар без DEU (+{len(mine) - len(nodeu)} DEU) ══")
    for w in sorted({d["week"] for d in day_list}):
        wd = [d for d in day_list if d["week"] == w]
        parts = []
        for d in wd:
            n = len({l["slot"] for l in nodeu if l["date"] == d["date"]})
            parts.append(f"{WD[date.fromisoformat(d['date']).weekday()]} {n}" + ("🎉" if d.get("holiday") else ""))
        print(f"  Нед.{w}: " + "  ".join(parts))
    conf = defaultdict(list)
    for l in nodeu:
        conf[(l["date"], l["slot"])].append(l)
    real = [(k, v) for k, v in sorted(conf.items()) if len(v) > 1 and any(clash(a, b) for i, a in enumerate(v) for b in v[i + 1:])]
    alts = [(k, v) for k, v in sorted(conf.items()) if len(v) > 1 and (k, v) not in real]
    for (ds, s), v in real:
        print(f"  ⚠ НАКЛАДКА {ds} {SLOTS[s - 1][0]}: " + " | ".join(tag(l) for l in v))
    print(f"  Параллельные варианты (уровни/подгруппы, не накладки): {len(alts)}")
    print()

print("Накладки DEU (8:00) с другими парами группы — только для изучающих немецкий:")
for g in GROUPS:
    xs = []
    for l in final:
        if l["subject"] != "DEU" or g not in l["groups"]: continue
        others = [o for o in final if g in o["groups"] and o["date"] == l["date"] and o["slot"] == l["slot"] and o["subject"] != "DEU"]
        if others: xs.append(f"{l['date'][5:]} {SLOTS[l['slot'] - 1][0]}→{','.join(tag(o) for o in others)}")
    print(f"  {g}: {len(set(xs))}" + (" — " + "; ".join(sorted(set(xs))) if xs else ""))

if notes:
    print("\nЗамечания парсера:")
    for n in dict.fromkeys(notes):
        print("  •", n)
