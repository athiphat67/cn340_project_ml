"""ทัวร์ข้อมูล 4 ชั้น ไล่วันเดียวกันตลอด: ไฟล์ดิบ -> ข้อมูลสะอาด -> ตารางฟีเจอร์ -> แถวที่เข้าโมเดล

    OMP_NUM_THREADS=1 .venv/bin/python -i src/task3/deployment/v9/demo/data_tour.py              # KBANK 2026-08-27
    OMP_NUM_THREADS=1 .venv/bin/python -i src/task3/deployment/v9/demo/data_tour.py 2024-03-05 ADVANC

รันจาก root ของ repo จบแล้วตัวแปรค้างไว้ให้พิมพ์ต่อ:
    eod      ราคารายวันดิบจาก SETSMART (JSON)        yahoo_raw  JSON ดิบจาก Yahoo (dict ต่อชื่อ)
    ledger   ตารางปันผล (CSV)                          m1         แท่ง 1 นาที 26 คอลัมน์ (parquet)
    official ราคารายวันที่ใช้จริง                        store_m / store_a  ตารางฟีเจอร์ เช้า / บ่าย
    X        แถวเทรนของแต่ละโมเดล {ชื่อ: DataFrame}    day("2024-03-05", "ADVANC")  ไล่วันอื่นทุกชั้น
ป้าย "ใช้ / ไม่ใช้" มาจากโค้ดจริง: load.py:85 (คอลัมน์ที่อ่าน), features.py:85 (bar_end), bundle/models.joblib (cols)
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("TASK3_V8_CONFIG", str(ROOT / "src/task3/deployment/v9/data_config.yaml"))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.task3.versions8.pipeline import load  # noqa: E402

pd.set_option("display.width", 200, "display.max_columns", 30, "display.max_colwidth", 60)

V9 = ROOT / "src/task3/deployment/v9"
EOD = ROOT / "data/raw/setsmart_eod/1d/{s}/task3-v5-raw-20260909/eod_N_2021-01-01_2026-09-04.json"
YAHOO = ROOT / "data/raw/yahoo_chart/1d/_v9_m5/task3-v9-m5-20261028"     # build_data.py default --yahoo
YAHOO_FILES = {"spx": "_GSPC", "thd": "THD", "thb": "THB_X", "n225": "_N225", "hsi": "_HSI"}
STORE = ROOT / "data/final_data/task3-v9-deploy-store"
TRAIN_FROM = dt.date(2017, 4, 1)                                          # ladder.py:34

# 26 columns of the 1m file, each with what the code does with it
M1_USED = {"timestamp": "เวลาเริ่มแท่ง (MT5 ติดป้ายด้วยเวลาเริ่ม) +1 นาที = เวลาที่รู้ค่า",
           "trade_date": "วันซื้อขาย", "session": "ช่วงตลาด: morning / afternoon / ...",
           "open": "ราคา", "high": "ราคา", "low": "ราคา", "close": "ราคา", "volume": "ปริมาณหุ้น",
           "is_complete": "ใช้กรอง: เก็บเฉพาะแท่งที่จบแล้ว (load.py:92)"}
M1_UNUSED = {
    "ที่มาของข้อมูล เก็บไว้ตรวจย้อนหลังว่าแถวมาจากไฟล์ไหน": [
        "source", "source_symbol", "market", "currency", "interval", "retrieved_at", "raw_record_id", "raw_file",
        "raw_sha256", "source_timezone"],
    "ธงตรวจคุณภาพตอนสร้างไฟล์ (ผ่านทุกแถว)": ["is_set_trading_window", "timezone_verified", "session_verified"],
    "MT5 ให้มา แต่ไม่มีฟีเจอร์ไหนใช้": ["tick_volume", "spread"],
    "โค้ดคำนวณใหม่จาก timestamp + 1 นาที แทน": ["bar_end"],
    "ไม่ต้องอ่าน เพราะไฟล์แยกตามหุ้นอยู่แล้ว (load.py:80)": ["symbol"],
}
# store columns no saved model reads, and why
NOT_IN_MODEL = {
    "fut_post": "ฟิวเจอร์ส S50 หลังตลาดปิด: ตัดออกใน v9.2 เพราะตอนรันจริงดึงข้อมูลสดไม่ได้ (fit.py:38)",
    "peer_prev": "ค่าเฉลี่ยหุ้นธนาคารอื่นเมื่อวาน: ตัดออกใน v9.2 เหตุผลเดียวกัน (fit.py:38)",
    "peer_am": "ค่าเฉลี่ยหุ้นธนาคารอื่นเช้านี้: ADVANC ไม่มีกลุ่มเทียบ โมเดลรวมสองหุ้นจึงไม่ใช้; มีแค่โมเดลสำรอง KBANK",
    "set50_am": "ดัชนี SET50 เช้านี้: ข้อมูลเริ่มปี 2019–2020 แต่เทรนตั้งแต่ 2017 จึงไม่อยู่ในชุดหลัก (ladder.py:42)",
    "set_am": "ดัชนี SET เช้านี้: เหตุผลเดียวกับ set50_am",
    "sector_am": "ดัชนีกลุ่มอุตสาหกรรมเช้านี้: เหตุผลเดียวกับ set50_am",
    "fut_am": "ฟิวเจอร์ส S50 เช้านี้: เหตุผลเดียวกับ set50_am",
    "basis_1230": "ส่วนต่างฟิวเจอร์สกับดัชนี 12:30: เหตุผลเดียวกับ set50_am",
}
NOT_IN_AFTERNOON = {   # the afternoon model was never offered these two, for a different reason than v9.2
    "fut_post": "ฟิวเจอร์ส S50 หลังตลาดปิด: ข้อมูลเริ่มปี 2019 แต่เทรนตั้งแต่ 2017 (ladder.py:42)",
    "peer_prev": "หุ้นธนาคารอื่นเมื่อวาน: โมเดลบ่ายใช้ร่วมสองหุ้น แต่ ADVANC ไม่มีกลุ่มเทียบ (features.py:50)",
}
DAY = "2026-08-27"   # KBANK moved in both rounds; ADVANC 2026-08-19 shows a dividend (D = 8.69)
ID_COLS = {"date": "วัน", "stock": "หุ้น", "C_prev": "ราคาปิดเมื่อวาน", "D": "ปันผลที่ขึ้น XD วันนี้",
           "P": "ราคาปิดภาคเช้า 12:30", "C": "ราคาปิดทางการ"}
TARGET = {"morning": ("y_m", "log(P / (C_prev − D))"), "afternoon": ("y_a", "log(C / P)")}


def head(title: str) -> None:
    print(f"\n{'═' * 100}\n{title}\n{'═' * 100}")


def labels(rows: list[tuple[str, str, str]]) -> None:
    print("\n".join(f"  {a:<24s} {b:<8s} {c}" for a, b, c in rows))


def as_date(x) -> dt.date:
    return pd.Timestamp(x).date()


# ── load everything once ────────────────────────────────────────────────────────────────────────────────────────
ledger = pd.read_csv(load.path("ledger"))
yahoo_raw = {n: json.loads((YAHOO / f"{f}.json").read_text()) for n, f in YAHOO_FILES.items()}
official = pd.concat([pd.read_parquet(load.path("official_daily") / p / "official_daily.parquet")
                      .assign(part=p) for p in ("development", "sealed")], ignore_index=True)
official["trade_date"] = pd.to_datetime(official["trade_date"]).dt.date
store_m, store_a = (pd.read_parquet(STORE / f"{r}.parquet") for r in ("morning", "afternoon"))
for s in (store_m, store_a):
    s["date"] = pd.to_datetime(s["date"]).dt.date
models = joblib.load(V9 / "bundle/models.joblib")
manifest = json.loads((V9 / "bundle/manifest.json").read_text())["models"]
_m1: dict = {}
_eod: dict = {}


def m1_of(sym: str) -> pd.DataFrame:
    if sym not in _m1:
        _m1[sym] = pd.read_parquet(next((ROOT / "data/raw/mt5_export_20261021/1m").glob(f"{sym}_1M_*.parquet")))
        _m1[sym]["trade_date"] = pd.to_datetime(_m1[sym]["trade_date"]).dt.date
    return _m1[sym]


def eod_of(sym: str) -> pd.DataFrame:
    if sym not in _eod:
        _eod[sym] = pd.DataFrame(json.loads(Path(str(EOD).format(s=sym)).read_text()))
    return _eod[sym]


# ── 1. raw files ────────────────────────────────────────────────────────────────────────────────────────────────
def layer1(day: dt.date, sym: str) -> None:
    head(f"ชั้น 1 · ไฟล์ดิบ · {sym} {day}")
    e = eod_of(sym)
    print(f"\n[1a] ราคารายวันทางการจาก SETSMART · {Path(str(EOD).format(s=sym)).relative_to(ROOT)}")
    print(f"     JSON {len(e):,} แถว × {e.shape[1]} ช่อง (ไฟล์ N = ราคาไม่ปรับปันผล) · มีถึง {e['date'].max()}")
    r = e[e["date"] == str(day)]
    if r.empty:
        print(f"     ไม่มีวัน {day} ในไฟล์นี้ (ไฟล์นี้ครอบคลุม 2021-01-04 ถึง 2026-09-04; หลังจากนั้นสร้างจากแท่ง 1 นาที)")
    else:
        o = official[(official["symbol"] == sym) & (official["trade_date"] == day)].iloc[0]
        vol = [c for c in e.columns if "olume" in c and r[c].notna().all() and np.isclose(float(r[c].iloc[0]), float(o["volume"]))]
        print(r.T.rename(columns=lambda _: "ค่า").to_string())
        used = ["date", "symbol", "open", "high", "low", "close", *vol]
        print(f"\n     ใช้: {', '.join(used)}   (volume ตรงกับช่อง {vol or 'ไม่พบ'} ของไฟล์ดิบ)")
        print(f"     ไม่ใช้: {', '.join(c for c in e.columns if c not in used)}")
    print(f"\n[1b] ตลาดต่างประเทศจาก Yahoo · {YAHOO.relative_to(ROOT)}/  (JSON 1 ไฟล์ต่อ 1 ตลาด)")
    q = yahoo_raw["spx"]["chart"]["result"][0]
    print(f"     โครงสร้าง: chart.result[0] = {list(q)}  ·  indicators.quote[0] = {list(q['indicators']['quote'][0])}")
    print("     ใช้: timestamp, meta.exchangeTimezoneName, open (n225, hsi), close (spx, thd, thb)   ไม่ใช้: high, low, volume")
    print(f"     ค่าที่รอบเช้าของ {day} อ่านจริง = ค่าที่รู้ก่อน 09:30 เท่านั้น (ราคาปิดของตลาดวันเดียวกันยังไม่เกิด จึงไม่ถูกใช้)")
    p1 = official[(official["symbol"] == sym) & (official["trade_date"] < day)]["trade_date"].max()   # previous Thai trading day
    feat = store_m[(store_m["stock"] == sym) & (store_m["date"] == day)]
    one = dt.timedelta(days=1)
    if feat.empty:
        print(f"     ไม่มีแถว {sym} {day} ในตารางฟีเจอร์ (มีถึง {store_m['date'].max()}) จึงไม่มีค่าให้ไล่")
    for n, j in (yahoo_raw.items() if len(feat) else ()):
        r = j["chart"]["result"][0]
        t = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(r["meta"]["exchangeTimezoneName"]).date
        q = pd.DataFrame(r["indicators"]["quote"][0], index=t).dropna(subset=["close"])
        last = lambda d: q[q.index <= d].iloc[-1:]  # noqa: E731
        if n in ("n225", "hsi"):   # opens before 09:30 Bangkok: today's open vs its close on the previous Thai trading day
            b = last(p1)
            if day not in q.index or not np.isfinite(q.loc[day, "open"]):
                print(f"     {n:5s} {r['meta']['symbol']:7s} ไม่มีราคาเปิดของวัน {day} (ตลาดนั้นหยุด) ฟีเจอร์ = 0")
                continue
            a_txt, a = f"open {day}", q.loc[day, "open"]
        else:                      # closes overnight: latest close before today vs latest close before the previous Thai day
            a_row, b = last(day - one), last(p1 - one)
            a_txt, a = f"close {a_row.index[0]}", a_row["close"].iloc[0]
        print(f"     {n:5s} {r['meta']['symbol']:7s} a = {a_txt} {a:,.4f}   b = close {b.index[0]} {b['close'].iloc[0]:,.4f}"
              f"   log(a/b) = {np.log(a / b['close'].iloc[0]):+.5f}   ชั้น 3 = {feat[n].iloc[0]:+.5f}")
    print(f"\n[1c] ราคา 1 นาทีจาก MetaTrader 5 · data/raw/mt5_export_20261021/1m/")
    b = m1_of(sym)
    print(f"     ไฟล์ CSV ต้นฉบับจาก MT5 (tab-delimited) ไม่ได้เก็บใน repo ไฟล์แรกสุดที่มีคือ parquet ที่แปลงแล้ว")
    print(f"     ทุกแถวบอกที่มาไว้: raw_file = {b['raw_file'].iloc[-1]}  ·  raw_sha256 = {b['raw_sha256'].iloc[-1][:16]}…")
    print(f"\n[1d] ตารางปันผล · {load.path('ledger').relative_to(ROOT)}  ({ledger.shape[1]} คอลัมน์)")
    print(ledger[ledger["symbol"] == sym].tail(3)[["symbol", "xd_date", "dividend_thb", "announce_datetime", "amount_source"]].to_string(index=False))
    print("     ใช้: symbol, xd_date, dividend_thb, announce_datetime (เวลาประกาศ = เวลาที่รู้ค่า)   ไม่ใช้: ที่เหลือ เป็นหมายเหตุและที่มา")


# ── 2. clean data ───────────────────────────────────────────────────────────────────────────────────────────────
def layer2(day: dt.date, sym: str) -> None:
    head(f"ชั้น 2 · ข้อมูลที่ทำความสะอาดแล้ว · {sym} {day}")
    b = m1_of(sym)
    unused = [c for v in M1_UNUSED.values() for c in v]
    assert sorted([*M1_USED, *unused]) == sorted(b.columns), set(b.columns) ^ {*M1_USED, *unused}
    print(f"\n[2a] แท่ง 1 นาที {sym}: {len(b):,} แถว × {b.shape[1]} คอลัมน์ · {b['trade_date'].min()} ถึง {b['trade_date'].max()}")
    labels([(c, "ใช้", w) for c, w in M1_USED.items()] +
           [(c, "ไม่ใช้", why) for why, cs in M1_UNUSED.items() for c in cs])
    d = b[b["trade_date"] == day]
    if len(d):
        print(f"\n     วัน {day}: {len(d)} แท่ง · 3 แท่งแรก, 3 แท่งก่อนปิดเช้า และ 3 แท่งสุดท้าย (เฉพาะคอลัมน์ที่ใช้)")
        cols = ["timestamp", "session", "open", "high", "low", "close", "volume", "is_complete"]
        am = d[d["session"] == "morning"]
        show = pd.concat([d.head(3), am.tail(3), d.tail(3)])[cols]
        print(show.astype({c: float for c in ("open", "high", "low", "close", "volume")}).to_string(index=False))
    o = official[(official["symbol"] == sym)]
    print(f"\n[2b] ราคารายวันทางการ {sym}: {len(o):,} วัน · ที่มา {o['source'].value_counts().to_dict()}")
    print("     ก่อน 2021 ใช้ Yahoo เพราะ SETSMART ย้อนได้ถึง 2021 · หลัง 2026-09-04 สร้างจากแท่ง 1 นาที (build_data.py)")
    print("     ใช้: trade_date, open, high, low, close, volume (load.py:106)   ราคาปิด = ราคาปิดทางการหลังประมูลปิด")
    print(o[(o["trade_date"] <= day)].tail(3)[["trade_date", "source", "open", "high", "low", "close", "volume"]].to_string(index=False))


# ── 3. feature store ────────────────────────────────────────────────────────────────────────────────────────────
def layer3(day: dt.date, sym: str) -> None:
    head(f"ชั้น 3 · ตารางฟีเจอร์ (1 แถว = 1 หุ้น 1 วัน) · {sym} {day}")
    for rnd, s in (("morning", store_m), ("afternoon", store_a)):
        y, f = TARGET[rnd]
        feats = [c for c in s.columns if c not in ID_COLS and c != y]
        print(f"\n[{rnd}] {STORE.relative_to(ROOT)}/{rnd}.parquet · {len(s):,} แถว × {s.shape[1]} คอลัมน์ "
              f"({s['date'].min()} ถึง {s['date'].max()}, สองหุ้น)")
        print(f"     คีย์/ราคาอ้างอิง {sum(c in ID_COLS for c in s.columns)} · เป้าหมาย 1 ({y} = {f}) · ฟีเจอร์ {len(feats)}")
        r = s[(s["stock"] == sym) & (s["date"] == day)]
        if r.empty:
            print(f"     ไม่มีแถว {sym} {day}")
            continue
        r = r.iloc[0]
        check = np.log(r["P"] / (r["C_prev"] - r["D"])) if rnd == "morning" else np.log(r["C"] / r["P"])
        print(f"     เป้าหมาย {y} = {r[y]:+.6f}   คิดมือจากราคาในแถว = {check:+.6f}")
        print("     " + "  ".join(f"{c}={r[c]:.6g}" if isinstance(r[c], float) else f"{c}={r[c]}" for c in ID_COLS if c in s))
        print("     " + "\n     ".join("  ".join(f"{c:>10s} {r[c]:+.5f}" for c in feats[i:i + 5]) for i in range(0, len(feats), 5)))


# ── 4. model rows ───────────────────────────────────────────────────────────────────────────────────────────────
def training_rows() -> dict:
    """The same rows fit.py feeds each model: store rows from TRAIN_FROM with no gap in its columns or target."""
    out = {}
    for key, m in models.items():
        rnd, _, who = key.split("/")
        s = (store_m if rnd == "morning" else store_a).copy()
        s["is_kbank"] = (s["stock"] == "KBANK").astype(float)
        s = s if who == "pooled" else s[s["stock"] == who]
        y = TARGET[rnd][0]
        t = s[s["date"] >= TRAIN_FROM].dropna(subset=[*m["cols"], y])
        assert len(t) == manifest[key]["rows"], (key, len(t), manifest[key]["rows"])   # same rows as the saved fit
        out[key] = t[["date", "stock", *m["cols"], y]].reset_index(drop=True)
    return out


def layer4(day: dt.date, sym: str) -> None:
    head("ชั้น 4 · ที่เข้าโมเดลจริง (bundle/models.joblib)")
    print(f"\n     แถวเทรน = แถวในชั้น 3 ตั้งแต่ {TRAIN_FROM} ที่ไม่มีช่องว่างในคอลัมน์ของโมเดล · จำนวนแถวตรงกับ manifest ทุกตัว")
    for key, t in X.items():
        main = "หลัก" if key.split("/")[1] in ("huber_lite", "hgb") else "สำรอง"
        print(f"  {key:28s} {main:5s} {len(t):5,} แถว  {t['date'].min()} → {t['date'].max()}  {len(models[key]['cols'])} ฟีเจอร์")
    for rnd, s, mk in (("morning", store_m, "morning/huber_lite/KBANK"), ("afternoon", store_a, "afternoon/hgb/pooled")):
        y = TARGET[rnd][0]
        feats = [c for c in s.columns if c not in ID_COLS and c != y]
        used = models[mk]["cols"]
        print(f"\n[{rnd}] ตารางฟีเจอร์มี {len(feats)} ตัว · โมเดลหลักใช้ {len([c for c in used if c != 'is_kbank'])}"
              f"{' + is_kbank (สร้างตอนเทรน)' if 'is_kbank' in used else ''}")
        print(f"     ใช้: {', '.join(c for c in used if c != 'is_kbank')}")
        missing = [c for c in feats if c not in used]
        assert set(missing) <= set(NOT_IN_MODEL), set(missing) - set(NOT_IN_MODEL)
        why = {**NOT_IN_MODEL, **(NOT_IN_AFTERNOON if rnd == "afternoon" else {})}
        labels([(c, "ไม่ใช้", why[c]) for c in missing])
    r = X["morning/huber_lite/KBANK" if sym == "KBANK" else "morning/huber_lite/ADVANC"]
    r = r[r["date"] == day]
    if len(r):
        print(f"\n     แถวเทรนของ {sym} {day} ที่โมเดลเช้าเห็น (x = ฟีเจอร์ 14 ตัว, y = เป้าหมาย):")
        print(r.T.rename(columns=lambda _: "ค่า").to_string())


def day(d: str | dt.date = DAY, sym: str = "KBANK") -> None:
    d = as_date(d)
    for f in (layer1, layer2, layer3, layer4):
        f(d, sym)
    print(f"\n{'─' * 100}\nตัวแปร: eod_of('{sym}'), yahoo_raw, ledger, m1_of('{sym}'), official, store_m, store_a, X, models"
          f"\nไล่วันอื่น: day('2024-03-05', 'ADVANC')")


X = training_rows()
eod, m1 = eod_of("KBANK"), m1_of("KBANK")
if __name__ == "__main__":
    day(*(sys.argv[1:3] or [DAY]))
