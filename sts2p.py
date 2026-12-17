#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=====================================================================================
 ST-S2 PAPER  STP1.1  —  Supertrend दिशेने NIFTY OTM2 option SELL (फक्त PAPER, खरे order नाहीत)
 त्याच Flattrade server वर, ST-SF2 (bot.py) ला हात न लावता.
=====================================================================================
 नियम :
   Signal : ST-SF2 चाच 15-min Supertrend 14 / 3 / hlc3 (RMA). फक्त दिशा. EMA100 filter नाही.
            GREEN → NIFTY OTM2 PUT SELL  (ATM − 100)   ·   RED → NIFTY OTM2 CALL SELL (ATM + 100)
            ATM = spot जवळचा 50 चा strike · जवळची weekly expiry · expiry दिवशी 14:45 नंतर नवी entry → पुढची weekly
   Exit   : (1) flip → जुने option बंद + लगेच उलट बाजूचे OTM2 sell
            (2) expiry दिवशी 15:15 → बंद + त्याच दिशेने पुढच्या expiry चे OTM2 sell
            SL / target नाही.
   Paper fill : SELL = त्या क्षणाचा खरा BID (bp1) · BUY back = खरा ASK (sp1) · Qty 1 lot (65)
   Charges : brokerage + STT 0.15% sell + exchange + SEBI + stamp + GST (ST-SF2 च्या .env मधले दर)
   Telegram : STS2P|YYYY-MM-DD|HH:MM|ENTRY/EXIT|PUT/CALL|strike|expiry|bid|ask|ltp|spot|reason|pnl_pts|pnl_rs|charges|slip_pts
              (slip_pts = ltp आणि भरलेल्या bid/ask मधला फरक : SELL = ltp − bid · BUY = ask − ltp)
              रोज 15:30 : STS2P_DAY|दिनांक|आजचे trades|आजचा pnl ₹|एकूण pnl ₹|एकूण trades n|सरासरी slip pts|चालू position
   /sts2p command : ST-SF2 (bot.py) उत्तर देतो — हा program Telegram ऐकत नाही.
   🆕 STP1.1 : repo च्या मुख्य folder मध्ये चालतो · data/logs ~/sts2p_data मध्ये (ST-SF2 च्या data/ पासून वेगळे)

 सुरक्षितता (महत्त्वाचे) :
   • हा program कधीही order टाकत नाही (PlaceOrder / Modify / Cancel चा code यात नाहीच).
   • हा कधीही Flattrade login करत नाही — ST-SF2 ने बनवलेला आजचा token (data/token.json) फक्त वाचतो.
     (स्वतः login केला असता तर ST-SF2 चे session बंद पडू शकले असते.)
   • ST-SF2 चा .env फक्त वाचतो, बदलत नाही. Telegram वर फक्त संदेश पाठवतो (commands ऐकत नाही —
     त्यामुळे ST-SF2 च्या /status वगैरे commands ला अडथळा नाही).
   • स्वतःचा data / logs ~/sts2p_data मध्येच.
=====================================================================================
"""
import os
import re
import csv
import json
import time
import math
import logging
import traceback
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

import requests
from dotenv import dotenv_values

VERSION = "STP1.1"
IST = ZoneInfo("Asia/Kolkata")
BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = BASE if os.path.exists(os.path.join(BASE, ".env")) else os.path.dirname(BASE)   # ~/super-synthetic-bot (फक्त वाचणे)
DATA = os.path.expanduser("~/sts2p_data")                     # 🆕 STP1.1 — ST-SF2 च्या data/ पासून वेगळे
LOGS = os.path.join(DATA, "logs")
os.makedirs(DATA, exist_ok=True)
os.makedirs(LOGS, exist_ok=True)
STATE_FILE = os.path.join(DATA, "state.json")
TRADES_CSV = os.path.join(DATA, "trades.csv")
SCRIP_FILE = os.path.join(DATA, "nfo_index.csv")
LIVE_TOKEN = os.path.join(LIVE, "data", "token.json")
LIVE_HOLIDAYS = os.path.join(LIVE, "holidays.txt")

ENV = dotenv_values(os.path.join(LIVE, ".env"))               # read-only


def _e(k, d=""):
    v = ENV.get(k)
    return d if v is None or str(v).strip() == "" else str(v).strip()


def _f(k, d):
    try:
        return float(_e(k, d))
    except Exception:
        return float(d)


class C:
    USER = _e("FT_USER_ID")
    HOSTS = [h.strip().rstrip("/") + "/" for h in _e(
        "FT_HOSTS", "https://piconnect.flattrade.in/PiConnectTP/,https://piconnect.flattrade.in/PiConnectAPI/").split(",") if h.strip()]
    SCRIP_URL = _e("FT_SCRIP_URL", "https://flattrade.s3.ap-south-1.amazonaws.com/scripmaster/Nfo_Index_Derivatives.csv")
    INDEX_EXCH, INDEX_TOKEN, UNDERLYING = "NSE", _e("INDEX_TOKEN", "26000"), "NIFTY"
    ST_PERIOD, ST_MULT = 14, 3.0                               # ST-SF2 सारखेच (hlc3, RMA)
    STEP, OTM = 50, 100                                        # ATM 50 चा · OTM2 = ±100
    QTY = 65
    LAST_ENTRY_EXP_DAY = (14, 45)                              # expiry दिवशी यानंतर नवी entry → पुढची expiry
    EXP_EXIT = (15, 15)
    EVAL_DELAY = 15                                            # candle close नंतर 15 सेकंद (ST-SF2 12 सेकंद — थोडे नंतर)
    BROKERAGE = _f("BROKERAGE_PER_ORDER", 0)
    STT_SELL_PCT = _f("STT_SELL_PCT", 0.15)
    EXCH_PCT = _f("EXCH_TXN_PCT", 0.03503)
    SEBI_PER_CR = _f("SEBI_PER_CRORE", 10)
    STAMP_BUY_PCT = _f("STAMP_BUY_PCT", 0.003)
    GST_PCT = _f("GST_PCT", 18)
    TG_TOKEN = _e("TG_BOT_TOKEN")
    TG_CHAT = _e("TG_CHAT_ID")


log = logging.getLogger("sts2p")
log.setLevel(logging.INFO)
_fh = TimedRotatingFileHandler(os.path.join(LOGS, "paper.log"), when="midnight", backupCount=60, encoding="utf-8")
_fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
_fmt.converter = lambda *a: datetime.now(IST).timetuple()
_fh.setFormatter(_fmt)
log.addHandler(_fh)
_sh = logging.StreamHandler()
_sh.setFormatter(_fmt)
log.addHandler(_sh)


def now_ist():
    return datetime.now(IST)


def ts():
    return now_ist().strftime("%Y-%m-%d %H:%M:%S")


def tg(text):
    log.info("TG: " + text.replace("\n", " | "))
    if not (C.TG_TOKEN and C.TG_CHAT):
        return
    for _ in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{C.TG_TOKEN}/sendMessage",
                              data={"chat_id": C.TG_CHAT, "text": text[:4000]}, timeout=15)
            if r.ok:
                return
        except Exception as ex:
            log.warning(f"tg: {ex}")
        time.sleep(3)


# ================================================================= Flattrade (फक्त data — order नाही)
class Feed:
    def __init__(self):
        self.host = None
        self.warned_day = None

    def token(self):
        try:
            with open(LIVE_TOKEN) as f:
                j = json.load(f)
            if j.get("date") == now_ist().strftime("%Y-%m-%d"):
                return j.get("token")
        except Exception:
            pass
        return None

    def call(self, route, payload):
        tok = self.token()
        if not tok:
            raise RuntimeError("ST-SF2 चा आजचा token अजून नाही (8:50 login नंतर येतो)")
        payload = dict(payload)
        payload.setdefault("uid", C.USER)
        hosts = ([self.host] if self.host else []) + [h for h in C.HOSTS if h != self.host]
        last = None
        for h in hosts:
            try:
                r = requests.post(h + route, data="jData=" + json.dumps(payload) + "&jKey=" + tok, timeout=20)
                j = r.json()
            except Exception as ex:
                last = f"{h} {ex}"
                continue
            if isinstance(j, dict) and j.get("stat") == "Not_Ok":
                last = f"{route}: {j.get('emsg')}"
                if "session" in str(j.get("emsg", "")).lower():
                    break                                   # token जुना — ST-SF2 पुन्हा login करेल, पुढच्या वेळी नवा वाचू
                continue
            self.host = h
            return j
        raise RuntimeError(str(last)[:200])

    def quote(self, exch, token):
        return self.call("GetQuotes", {"exch": exch, "token": str(token)})

    def tpseries(self, st, et):
        return self.call("TPSeries", {"exch": C.INDEX_EXCH, "token": str(C.INDEX_TOKEN),
                                      "st": str(int(st)), "et": str(int(et)), "intrv": "15"})


# ================================================================= scripmaster (स्वतःची copy)
_MON = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
_TSYM_RE = re.compile(r"^([A-Z]+?)(\d{2})([A-Z]{3})(\d{2})([CP])(\d+(?:\.\d+)?)$")


def _pdate(s):
    s = str(s).strip().upper()
    for fmt in ("%d-%b-%Y", "%d%b%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%y", "%d %b %Y", "%d%b%y"):
        try:
            return datetime.strptime(s.title() if "b" in fmt else s, fmt).date()
        except Exception:
            pass
    return None


class Scrips:
    def __init__(self):
        self.opts, self.expiries, self.loaded_on = {}, [], None

    def load(self):
        today = now_ist().date()
        if self.loaded_on == today:
            return
        fresh = os.path.exists(SCRIP_FILE) and datetime.fromtimestamp(os.path.getmtime(SCRIP_FILE), IST).date() == today
        if not fresh:
            try:
                r = requests.get(C.SCRIP_URL, timeout=60)
                r.raise_for_status()
                with open(SCRIP_FILE, "wb") as f:
                    f.write(r.content)
            except Exception as ex:
                log.error(f"scripmaster download fail: {ex} — जुनी file वापरतो")
        with open(SCRIP_FILE, encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        hdr = [x.strip().lower().replace(" ", "").replace("_", "") for x in rows[0]]

        def find(names, contains=None):
            for n in names:
                if n in hdr:
                    return hdr.index(n)
            if contains:
                for i, x in enumerate(hdr):
                    if contains in x:
                        return i
            return None
        ix = {"token": find(["token", "exchangetoken", "instrumenttoken"]), "lot": find(["lotsize", "lot", "ls"], "lot"),
              "symbol": find(["symbol", "underlying", "name"]), "tsym": find(["tradingsymbol", "tsym"], "trading"),
              "expiry": find(["expiry", "expirydate", "expdate"], "exp"), "strike": find(["strike", "strikeprice", "strprc"], "strike"),
              "opt": find(["optiontype", "opttype", "optt"], "option")}
        opts, exps = self._parse(rows, ix, ix["symbol"] is not None)
        if not opts and ix["symbol"] is not None:
            opts, exps = self._parse(rows, ix, False)
        if not opts:
            raise RuntimeError("scripmaster मध्ये NIFTY options सापडले नाहीत")
        self.opts, self.expiries, self.loaded_on = opts, sorted(e for e in exps if e >= today), today
        log.info(f"scripmaster : {len(opts)} options | expiries {[str(e) for e in self.expiries[:3]]}")

    def _parse(self, rows, ix, use_symcol):
        opts, exps = {}, set()
        for row in rows[1:]:
            try:
                tsym = row[ix["tsym"]].strip().upper()
                m = _TSYM_RE.match(tsym)
                sym = row[ix["symbol"]].strip().upper() if use_symcol else (m.group(1) if m else "")
                if sym != C.UNDERLYING:
                    continue
                opt = row[ix["opt"]].strip().upper() if ix["opt"] is not None else ""
                if opt not in ("CE", "PE"):
                    if not m:
                        continue
                    opt = "CE" if m.group(5) == "C" else "PE"
                exp = _pdate(row[ix["expiry"]]) if ix["expiry"] is not None else None
                if exp is None and m:
                    exp = date(2000 + int(m.group(4)), _MON[m.group(3)], int(m.group(2)))
                stk = float(row[ix["strike"]]) if ix["strike"] is not None and row[ix["strike"]].strip() else (float(m.group(6)) if m else None)
                if exp is None or stk is None:
                    continue
                opts[(exp, int(round(stk)), opt)] = {"tsym": tsym, "token": row[ix["token"]].strip()}
                exps.add(exp)
            except Exception:
                continue
        return opts, exps

    def weekly(self, now):
        """जवळची weekly expiry · expiry दिवशी 14:45 नंतर → पुढची"""
        ex = [e for e in self.expiries if e >= now.date()]
        if ex and ex[0] == now.date() and (now.hour, now.minute) >= C.LAST_ENTRY_EXP_DAY:
            ex = ex[1:]
        if not ex:
            raise RuntimeError("weekly expiry सापडली नाही")
        return ex[0]


# ================================================================= Supertrend (ST-SF2 सारखाच : custom, hlc3, RMA)
def _rma(vals, n):
    out, prev, buf = [], None, []
    for v in vals:
        if prev is None:
            buf.append(v)
            if len(buf) < n:
                out.append(None)
                continue
            prev = sum(buf[-n:]) / n
        else:
            prev = (v + (n - 1) * prev) / n
        out.append(prev)
    return out


def supertrend(bars):
    h = [b["h"] for b in bars]
    l = [b["l"] for b in bars]
    c = [b["c"] for b in bars]
    n = len(bars)
    tr = [h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(n)]
    atr = _rma(tr, C.ST_PERIOD)
    src = [(h[i] + l[i] + c[i]) / 3 for i in range(n)]
    cUp = cDn = None
    cDir, dirs, lines = 1, [], []
    for i in range(n):
        a = atr[i]
        bUp = None if a is None else src[i] - C.ST_MULT * a
        bDn = None if a is None else src[i] + C.ST_MULT * a
        pUp = cUp if cUp is not None else bUp
        pDn = cDn if cDn is not None else bDn
        prevc = c[i - 1] if i > 0 else None
        cUp = (None if bUp is None else max(bUp, pUp)) if (prevc is not None and pUp is not None and prevc > pUp) else bUp
        cDn = (None if bDn is None else min(bDn, pDn)) if (prevc is not None and pDn is not None and prevc < pDn) else bDn
        if cDir == -1 and pDn is not None and c[i] > pDn:
            cDir = 1
        elif cDir == 1 and pUp is not None and c[i] < pUp:
            cDir = -1
        dirs.append(cDir)
        lines.append(cUp if cDir == 1 else cDn)
    return dirs, lines


# ================================================================= state / charges
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"position": None, "day": {}}


def save_state(s):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False, default=str)
    os.replace(tmp, STATE_FILE)


def leg_charges(price, qty, bs):
    t = price * qty
    brk = C.BROKERAGE
    stt = t * C.STT_SELL_PCT / 100 if bs == "S" else 0.0
    exch = t * C.EXCH_PCT / 100
    sebi = t * C.SEBI_PER_CR / 1e7
    stamp = t * C.STAMP_BUY_PCT / 100 if bs == "B" else 0.0
    gst = (brk + exch + sebi) * C.GST_PCT / 100
    return brk + stt + exch + sebi + stamp + gst


def fnum(x):
    try:
        return float(x)
    except Exception:
        return 0.0


# ================================================================= PAPER engine
class Paper:
    def __init__(self):
        self.feed = Feed()
        self.sc = Scrips()
        self.s = load_state()

    def candles(self, include_forming=False):
        now = now_ist()
        boundary = now.replace(second=0, microsecond=0, minute=(now.minute // 15) * 15)
        j = None
        for _ in range(3):
            j = self.feed.tpseries((now - timedelta(days=30)).timestamp(), now.timestamp())
            if isinstance(j, list) and j:
                break
            time.sleep(3)
        if not isinstance(j, list):
            raise RuntimeError(f"TPSeries fail: {str(j)[:150]}")
        out = {}
        for r in j:
            if r.get("stat") != "Ok":
                continue
            t = None
            for fmt in ("%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
                try:
                    t = datetime.strptime(r["time"], fmt).replace(tzinfo=IST)
                    break
                except Exception:
                    pass
            if t is None or not ((9, 15) <= (t.hour, t.minute) <= (15, 15)):
                continue
            if t >= boundary and not include_forming:
                continue
            out[t] = {"t": t, "h": float(r["inth"]), "l": float(r["intl"]), "c": float(r["intc"])}
        return [out[k] for k in sorted(out)]

    def spot(self):
        try:
            return fnum(self.feed.quote(C.INDEX_EXCH, C.INDEX_TOKEN).get("lp"))
        except Exception:
            return 0.0

    def q(self, token):
        j = self.feed.quote("NFO", token)
        return fnum(j.get("bp1")), fnum(j.get("sp1")), fnum(j.get("lp"))

    def line(self, act, p, bid, ask, ltp, spot, reason, pts="", rs="", chg="", slip=0.0):
        n = now_ist()
        tg(f"STS2P|{n:%Y-%m-%d}|{n:%H:%M}|{act}|{p['side']}|{p['strike']}|{p['expiry']}|{bid:.2f}|{ask:.2f}|{ltp:.2f}|"
           f"{spot:.2f}|{reason}|{pts}|{rs}|{chg}|{slip:+.2f}")

    def enter(self, d, reason):
        now = now_ist()
        self.sc.load()
        sp = self.spot()
        if sp <= 0:
            raise RuntimeError("NIFTY spot मिळाला नाही")
        atm = int(round(sp / C.STEP) * C.STEP)
        side, strike, opt = ("PUT", atm - C.OTM, "PE") if d == 1 else ("CALL", atm + C.OTM, "CE")
        exp = self.sc.weekly(now)
        inst = self.sc.opts.get((exp, strike, opt))
        if not inst:
            tg(f"⚠️ STS2P : {exp} {strike} {opt} scripmaster मध्ये नाही — entry skip")
            return False
        bid, ask, ltp = self.q(inst["token"])
        fill, note = bid, ""
        if bid <= 0:
            fill, note = ltp, "·NOBID(ltp)"
        if fill <= 0:
            tg(f"⚠️ STS2P : {inst['tsym']} चा भाव मिळाला नाही — entry skip")
            return False
        slip = (ltp - fill) if ltp > 0 else 0.0                     # SELL : ltp − bid
        p = {"side": side, "dir": d, "strike": strike, "expiry": str(exp), "tsym": inst["tsym"], "token": inst["token"],
             "entry": fill, "entry_time": ts(), "entry_spot": sp, "chg": leg_charges(fill, C.QTY, "S"), "entry_slip": slip}
        self.s["position"] = p
        save_state(self.s)
        self.line("ENTRY", p, bid, ask, ltp, sp, reason + note, slip=slip)
        return True

    def exit(self, reason):
        p = self.s.get("position")
        if not p:
            return True
        bid, ask, ltp = self.q(p["token"])
        fill, note = ask, ""
        if ask <= 0:
            fill, note = ltp, "·NOASK(ltp)"
        if fill <= 0:
            tg(f"⚠️ STS2P : {p['tsym']} चा exit भाव मिळाला नाही — पुढच्या तपासणीला प्रयत्न")
            return False
        sp = self.spot()
        pts = p["entry"] - fill
        chg = p["chg"] + leg_charges(fill, C.QTY, "B")
        rs = pts * C.QTY
        net = rs - chg
        xslip = (fill - ltp) if ltp > 0 else 0.0                   # BUY : ask − ltp
        self.line("EXIT", p, bid, ask, ltp, sp, reason + note, f"{pts:+.2f}", f"{rs:.0f}", f"{chg:.0f}", slip=xslip)
        row = {"entry_time": p["entry_time"], "exit_time": ts(), "side": p["side"], "strike": p["strike"], "expiry": p["expiry"],
               "tsym": p["tsym"], "entry": round(p["entry"], 2), "exit": round(fill, 2), "entry_spot": p["entry_spot"],
               "exit_spot": sp, "reason": reason, "pnl_pts": round(pts, 2), "pnl_rs": round(rs, 2), "charges": round(chg, 2),
               "net": round(net, 2), "entry_slip": round(p.get("entry_slip", 0.0), 2), "exit_slip": round(xslip, 2)}
        new = not os.path.exists(TRADES_CSV)
        with open(TRADES_CSV, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(row))
            if new:
                w.writeheader()
            w.writerow(row)
        dk = now_ist().strftime("%Y-%m-%d")
        dd = self.s.setdefault("day", {}).get(dk, {"trades": 0, "net": 0.0})
        self.s["day"] = {dk: {"trades": dd["trades"] + 1, "net": dd["net"] + net}}
        self.s["position"] = None
        save_state(self.s)
        return True

    def evaluate(self, kind):
        bars = self.candles(include_forming=(kind == "last"))
        today = now_ist().date()
        if not bars or bars[-1]["t"].date() != today:
            if now_ist().time() >= datetime.strptime("09:40", "%H:%M").time():
                self.s["holiday"] = str(today)
                save_state(self.s)
                log.info("आज candles नाहीत — सुट्टी")
            return
        dirs, lines = supertrend(bars)
        d = dirs[-1]
        log.info(f"[{kind}] {bars[-1]['t']:%H:%M} C {bars[-1]['c']:.2f} ST {lines[-1] or 0:.2f} dir {d} | pos {self.s.get('position', {}) and self.s['position'].get('side')}")
        p = self.s.get("position")
        n = now_ist()
        # (2) expiry दिवशी 15:15 → बंद + त्याच दिशेने पुढची expiry
        if p and p["expiry"] == str(today) and (n.hour, n.minute) >= C.EXP_EXIT:
            if not self.exit("EXPIRY1515"):
                return
            self.enter(d, "EXPIRY_ROLL" if d == p["dir"] else "EXPIRY_ROLL+FLIP")
            return
        # (1) flip → बंद + उलट बाजू
        if p and p["dir"] != d:
            if not self.exit("FLIP"):
                return
            self.enter(d, "FLIP")
            return
        if not p:
            self.enter(d, "START" if not self.s.get("started") else "REENTRY")
            self.s["started"] = True
            save_state(self.s)

    def day_summary(self):
        dk = now_ist().strftime("%Y-%m-%d")
        dd = self.s.get("day", {}).get(dk, {"trades": 0, "net": 0.0})
        p = self.s.get("position")
        pos = "FLAT"
        if p:
            try:
                bid, ask, ltp = self.q(p["token"])
                mtm = (p["entry"] - (ask or ltp)) * C.QTY
                pos = f"{p['side']} {p['strike']} {p['expiry']} @{p['entry']:.2f} MTM ₹{mtm:,.0f}"
            except Exception:
                pos = f"{p['side']} {p['strike']} {p['expiry']} @{p['entry']:.2f}"
        rows = []
        try:
            with open(TRADES_CSV, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except Exception:
            pass
        tot = sum(fnum(r.get("net")) for r in rows)
        sl = [fnum(r.get("entry_slip")) + fnum(r.get("exit_slip")) for r in rows]
        avg = (sum(sl) / len(sl)) if sl else 0.0
        tg(f"STS2P_DAY|{dk}|{dd['trades']}|{dd['net']:.0f}|{tot:.0f}|{len(rows)}|{avg:.2f}|{pos}")

    # ---------- schedule ----------
    def is_trading_day(self, d):
        if d.weekday() >= 5 or self.s.get("holiday") == str(d):
            return False
        try:
            with open(LIVE_HOLIDAYS, encoding="utf-8") as f:
                hol = {l.strip()[:10] for l in f if l.strip() and not l.startswith("#")}
            return str(d) not in hol
        except Exception:
            return True

    def schedule(self, d):
        base = datetime(d.year, d.month, d.day, tzinfo=IST)
        ev, t = [], base.replace(hour=9, minute=30)
        while t <= base.replace(hour=15, minute=15):
            ev.append((t + timedelta(seconds=C.EVAL_DELAY), "bar"))
            t += timedelta(minutes=15)
        ev.append((base.replace(hour=15, minute=28, second=20), "last"))
        ev.append((base.replace(hour=15, minute=30, second=30), "day"))
        return ev

    def run(self):
        log.info(f"===== ST-S2 PAPER {VERSION} start =====")
        tg(f"🧪 ST-S2 PAPER {VERSION} चालू — खरे order नाहीत · ST 14/3 hlc3 दिशा · GREEN→OTM2 PUT sell · RED→OTM2 CALL sell · "
           f"weekly · 1 lot · SL/target नाही")
        done = set()
        while True:
            try:
                now = now_ist()
                d = now.date()
                if not self.is_trading_day(d):
                    time.sleep(1800)
                    continue
                pending = [(t, k) for t, k in self.schedule(d) if (str(d), k, t.strftime("%H:%M")) not in done]
                due = [(t, k) for t, k in pending if t <= now]
                if due:
                    for t, k in due:
                        done.add((str(d), k, t.strftime("%H:%M")))
                    kinds = [k for _, k in due]
                    evs = [k for k in kinds if k in ("bar", "last")]
                    if evs and (now.hour, now.minute) <= (15, 29):
                        try:
                            self.evaluate(evs[-1])
                        except Exception as ex:
                            log.error("evaluate: " + traceback.format_exc())
                            if now.strftime("%Y-%m-%d") != self.feed.warned_day:
                                self.feed.warned_day = now.strftime("%Y-%m-%d")
                                tg(f"⚠️ STS2P : {str(ex)[:200]} (पुढच्या 15 मिनिटांनी पुन्हा प्रयत्न)")
                    if "day" in kinds:
                        self.day_summary()
                    continue
                if not pending:
                    done = {x for x in done if x[0] == str(d)}
                    time.sleep(600)
                    continue
                time.sleep(max(1, min((pending[0][0] - now).total_seconds(), 30)))
            except KeyboardInterrupt:
                break
            except Exception as ex:
                log.error("LOOP: " + traceback.format_exc())
                time.sleep(30)


def cmd_check():
    """order नाही, Telegram नाही — फक्त तपासणी"""
    pp = Paper()
    tok = pp.feed.token()
    print(f"ST-SF2 token आजचा : {'✅ आहे' if tok else '❌ नाही (8:50 नंतर पुन्हा तपासा)'}")
    if not tok:
        return
    pp.sc.load()
    bars = pp.candles()
    dirs, lines = supertrend(bars)
    sp = pp.spot()
    atm = int(round(sp / C.STEP) * C.STEP)
    d = dirs[-1]
    side, strike, opt = ("PUT", atm - C.OTM, "PE") if d == 1 else ("CALL", atm + C.OTM, "CE")
    exp = pp.sc.weekly(now_ist())
    inst = pp.sc.opts.get((exp, strike, opt))
    print(f"Supertrend 14,3 hlc3 : {'GREEN 🟢' if d == 1 else 'RED 🔴'} | line {lines[-1] or 0:.2f} | शेवटची candle {bars[-1]['t']:%d-%b %H:%M} close {bars[-1]['c']:.2f}")
    print(f"Spot {sp:.2f} | ATM {atm} → {side} SELL {strike} | weekly expiry {exp}")
    if inst:
        bid, ask, ltp = pp.q(inst["token"])
        print(f"{inst['tsym']} : bid {bid} | ask {ask} | ltp {ltp}")
    print(f"State : {json.dumps(pp.s, ensure_ascii=False, default=str)[:300]}")


if __name__ == "__main__":
    import sys
    if "--check" in sys.argv:
        cmd_check()
    else:
        Paper().run()
