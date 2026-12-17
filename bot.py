#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=====================================================================================
 SUPER SYNTHETIC BOT  ST-SF2.1  —  15 Min Supertrend Synthetic + EMA100 filter
 Flattrade (Noren / Pi API v2) LIVE  ·  AWS EC2  ·  Google Sheet journal  ·  Telegram
=====================================================================================
 🆕 SS2.0 नियम (नितीन, 16-Dec-2026 · backtest NB-STX4 स्तर A पास) — सगळे levels NIFTY spot points :
   1) Signal : NIFTY spot 15m Supertrend ATR 14 · factor 3 · hlc3. Candle close ला flip → पुढच्या candle सुरुवातीला entry
   2) Filter : BUY फक्त कालचा daily close > daily EMA100 (कालपर्यंतचे closes) · SELL फक्त कालचा close < EMA100
               जुळत नसेल तर entry नाही — flat, पुढच्या flip ची वाट
   3) Synthetic future (BUY = ATM CE buy + ATM PE sell · SELL = उलट) · MONTHLY expiry · expiry दिवशी 15:15 ला पुढच्या महिन्यात roll
   4) Exits (जे आधी) : a) उलटा flip (filter जुळला तरच उलटी entry)  b) आपत्कालीन SL 200 pts (लगेच)
                       c) नफा +100 pts झाला की SL = entry (Breakeven)  d) 15:15 ला नफा ≥ 100 pts → book  e) Target नाही
   5) Exit नंतर (flip सोडून) त्याच दिशेने परत entry नाही — पुढच्या flip ची वाट
   6) Lots : LOT_MODE=FIXED → LOTS (पहिला महिना 1–2) · AUTO → भांडवल ÷ (NIFTY × lot × 0.22), खाली round, कमाल 200, प्रत्येक entry ला
   7) 🆕 ST-SF2.0 Telegram नोंदी (जानेवारीत backtest शी तुलना) :
      SFL|तारीख|वेळ|ENTRY|BUY/SELL|spot|ST|EMA100|prev close|expiry|CE strike B/S@fill|PE strike B/S@fill|lots
      SFL|तारीख|वेळ|EXIT|SL/BE/BOOK1515/FLIP/ROLL|entry spot|exit spot|points|gross ₹|charges ₹|net ₹
      SFL|तारीख|वेळ|BLOCK|BUY/SELL flip|prev close|EMA100      ·      SFL|तारीख|EOD|position|open pts|महिन्याचा नफा ₹
   🆕 ST-SF2.1 (trading नियम बदल नाही) : खर्चाचा अभ्यास —
      ENTRY : SFL_SLIP (signal spot · CE/PE LTP → fill slip) · EXIT : SFL_COST (spot vs synthetic vs charges = cost_pts)
      प्रत्येक exit + EOD : SFL_STUDY|n/20|सरासरी|median|सर्वात वाईट|pnl|निर्णय (फक्त माहिती, काहीही बंद करत नाही)
      Commands : /sflcost (शेवटचे 20 trades) · /sts2p (ST-S2 paper bot चा हिशोब — paper bot स्वतः Telegram ऐकत नाही)
   8) Dry run : python bot.py --dryrun → ST(14,3,hlc3) रंग + prev close vs EMA100 Telegram वर (order नाही)
   (roll झाला तरी SL / Breakeven मूळ entry spot वरूनच)
 Flattrade API v2 : orders फक्त registered Static IP वरून, फक्त LIMIT orders -> bot LIMIT + chase वापरतो.
 सगळ्या settings .env मध्ये. Code मध्ये password / TOTP / key कधीही लिहू नका.
=====================================================================================
"""
import os
import sys
import json
import time
import math
import csv
import re
import queue
import hashlib
import logging
import argparse
import threading
import traceback
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlparse, parse_qs

import requests
import pyotp
from dotenv import load_dotenv

BOT_VERSION = "ST-SF2.1"
IST = ZoneInfo("Asia/Kolkata")
BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
LOGS = os.path.join(BASE, "logs")
os.makedirs(DATA, exist_ok=True)
os.makedirs(LOGS, exist_ok=True)
load_dotenv(os.path.join(BASE, ".env"))

STATE_FILE = os.path.join(DATA, "state.json")
TOKEN_FILE = os.path.join(DATA, "token.json")
HALT_FILE = os.path.join(DATA, "HALT")
PAUSE_FILE = os.path.join(DATA, "PAUSE")          # 🆕 SS1.3 — /pause : नवीन entry बंद
TRADES_CSV = os.path.join(DATA, "trades.csv")
ORDERS_CSV = os.path.join(DATA, "orders.csv")
PENDING_SHEET = os.path.join(DATA, "pending_sheet.jsonl")
COST_FROM = "2026-12-16"                          # 🆕 ST-SF2.1 — खर्च अभ्यास या दिवसापासूनच्या trades वर
PAPER_DATA = os.path.expanduser("~/sts2p_data")    # 🆕 ST-SF2.1 — ST-S2 paper bot चा data (फक्त वाचणे)
SCRIP_FILE = os.path.join(DATA, "nfo_index.csv")
HOLIDAY_FILE = os.path.join(BASE, "holidays.txt")


# ================================================================= CONFIG (.env)
def _e(k, d=""):
    v = os.getenv(k)
    return d if v is None or str(v).strip() == "" else str(v).strip()


def _f(k, d):
    try:
        return float(_e(k, d))
    except Exception:
        return float(d)


def _i(k, d):
    try:
        return int(float(_e(k, d)))
    except Exception:
        return int(d)


def _b(k, d):
    return _e(k, "1" if d else "0").lower() in ("1", "true", "yes", "y", "on")


def _hm(s, d):
    try:
        h, m = str(s).split(":")
        return int(h), int(m)
    except Exception:
        return d


class Cfg:
    # --- Flattrade login ---
    USER = _e("FT_USER_ID")
    PASSWORD = _e("FT_PASSWORD")
    TOTP_SECRET = _e("FT_TOTP_SECRET").replace(" ", "")
    API_KEY = _e("FT_API_KEY")
    API_SECRET = _e("FT_API_SECRET")
    HOSTS = [h.strip().rstrip("/") + "/" for h in _e(
        "FT_HOSTS", "https://piconnect.flattrade.in/PiConnectTP/,https://piconnect.flattrade.in/PiConnectAPI/").split(",") if h.strip()]
    SCRIP_URL = _e("FT_SCRIP_URL", "https://flattrade.s3.ap-south-1.amazonaws.com/scripmaster/Nfo_Index_Derivatives.csv")
    # --- Mode ---
    MODE = _e("MODE", "LIVE").upper()             # LIVE / PAPER
    # --- Instrument ---
    INDEX_EXCH = _e("INDEX_EXCH", "NSE")
    INDEX_TOKEN = _e("INDEX_TOKEN", "26000")       # NIFTY 50 index
    UNDERLYING = _e("UNDERLYING", "NIFTY")
    LOTS = _i("LOTS", 1)
    LOT_SIZE = _i("LOT_SIZE", 0)                   # 0 = scripmaster मधून auto
    STRIKE_STEP = _i("STRIKE_STEP", 50)
    FREEZE_QTY = _i("FREEZE_QTY", 1800)
    PRODUCT = _e("PRODUCT", "M")                   # M = NRML (positional)
    EXPIRY_PICK = "MONTHLY"                        # 🆕 SS2.0 — नितीन : monthly expiry (आधीचा NEXT weekly नियम बदलला)
    SKIP_EXPIRY_DAY = _b("SKIP_EXPIRY_DAY", True)        # expiry च्या दिवशी नवी entry पुढच्या expiry मध्ये
    ROLL_ON_EXPIRY = _b("ROLL_ON_EXPIRY", True)          # चालू trade expiry दिवशी ROLL_TIME ला पुढच्या expiry मध्ये
    ROLL_TIME = _hm(_e("ROLL_TIME", "15:15"), (15, 15))
    # --- Supertrend ---
    ST_METHOD = _e("ST_METHOD", "CUSTOM").upper()  # CUSTOM (Pine custom) / BUILTIN (ta.supertrend hl2)
    ST_PERIOD = _i("SS2_ST_ATR", 14)               # 🆕 SS2.0 — ATR 14 (जुना .env ST_PERIOD=10 आता वापरत नाही)
    ST_MULT = _f("SS2_ST_FACTOR", 3.0)
    ST_SOURCE = _e("SS2_ST_SOURCE", "hlc3").lower()  # hlc3 / hl2 / close / ohlc4
    ST_ATR_RMA = _b("ST_ATR_RMA", True)            # Pine "Change ATR Calculation Method" ON
    HISTORY_DAYS = _i("HISTORY_DAYS", 30)
    # --- Entry / exit ---
    TRADE_SIDE = _e("TRADE_SIDE", "BOTH").upper()  # BOTH / BUY / SELL
    EVAL_DELAY_SEC = _i("EVAL_DELAY_SEC", 12)      # candle close नंतर किती सेकंदांनी तपासायचे
    LAST_CHECK = _hm(_e("LAST_CHECK", "15:28"), (15, 28))  # 15:15 च्या शेवटच्या candle चा flip
    LOGIN_TIME = _hm(_e("LOGIN_TIME", "08:50"), (8, 50))
    EOD_TIME = _hm(_e("EOD_TIME", "15:35"), (15, 35))
    # --- Monthly cap ---
    CAP_ON = _b("CAP_ON", False)            # 🆕 SS1.1 — नितीन : cap नको (default OFF)
    CAP_AMT = _f("CAP_AMT", 40000)
    CAP_MTM = _b("CAP_MTM", False)
    # --- 🆕 SS2.0 नियम (NIFTY spot points) : आपत्कालीन SL 200 · Breakeven +100 · 15:15 book ≥100 · Target नाही ---
    SL_PTS = _f("SL_EMERG_PTS", 200)
    BE_ON = _b("BE_ON", True)
    BE_PTS = _f("BE_TRIGGER_PTS", 100)
    BOOK_ON = _b("BOOK_ON", True)
    BOOK_TIME = _hm(_e("BOOK_TIME", "15:15"), (15, 15))
    BOOK_PTS = _f("BOOK_PTS", 100)
    RISK_POLL_SEC = _i("RISK_POLL_SEC", 10)        # SL / Breakeven तपासणी किती सेकंदांनी
    # --- 🆕 SS2.0 EMA100 daily filter ---
    FILTER_ON = _b("EMA_FILTER_ON", True)
    FILTER_LEN = _i("EMA_FILTER_LEN", 100)
    # --- 🆕 SS2.0 Lots ---
    LOT_MODE = _e("LOT_MODE", "FIXED").upper()     # FIXED = LOTS · AUTO = भांडवल ÷ (NIFTY × lot × 0.22)
    CAPITAL_RS = _f("CAPITAL_RS", 0)               # AUTO : 0 = Flattrade मधले funds
    LOT_MARGIN_PCT = _f("LOT_MARGIN_PCT", 0.22)
    LOTS_MAX = _i("LOTS_MAX", 200)
    # --- Orders (LIMIT + chase) ---
    BUF_PCT = _f("ORDER_BUFFER_PCT", 1.0)
    CHASE_WAIT = _i("CHASE_WAIT_SEC", 6)
    CHASE_TRIES = _i("CHASE_TRIES", 6)
    TICK = _f("TICK", 0.05)
    # --- Charges (प्रति order) ---
    BROKERAGE = _f("BROKERAGE_PER_ORDER", 0)
    STT_SELL_PCT = _f("STT_SELL_PCT", 0.15)
    EXCH_PCT = _f("EXCH_TXN_PCT", 0.03503)
    SEBI_PER_CR = _f("SEBI_PER_CRORE", 10)
    STAMP_BUY_PCT = _f("STAMP_BUY_PCT", 0.003)
    GST_PCT = _f("GST_PCT", 18)
    # --- Google Sheet + Telegram ---
    SHEET_URL = _e("SHEET_WEBAPP_URL")
    SHEET_KEY = _e("SHEET_SECRET_KEY")
    TG_TOKEN = _e("TG_BOT_TOKEN")
    TG_CHAT = _e("TG_CHAT_ID")
    STRATEGY_NAME = _e("STRATEGY_NAME", "SUPER SYNTHETIC 15m")


C = Cfg

# ================================================================= LOGGING
log = logging.getLogger("ss")
log.setLevel(logging.INFO)
_fh = TimedRotatingFileHandler(os.path.join(LOGS, "bot.log"), when="midnight", backupCount=60, encoding="utf-8")
_fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
_fmt.converter = lambda *a: datetime.now(IST).timetuple()
_fh.setFormatter(_fmt)
log.addHandler(_fh)
_sh = logging.StreamHandler(sys.stdout)
_sh.setFormatter(_fmt)
log.addHandler(_sh)


def now_ist():
    return datetime.now(IST)


def ts(dt=None):
    return (dt or now_ist()).strftime("%Y-%m-%d %H:%M:%S")


def r2(x):
    return None if x is None else round(float(x), 2)


# ================================================================= TELEGRAM + SHEET
class Notifier:
    """Telegram + Google Sheet (Apps Script Web App). Background thread — bot कधी अडकत नाही."""

    def __init__(self):
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def tg(self, text):
        log.info("TG: " + text.replace("\n", " | "))
        if C.TG_TOKEN and C.TG_CHAT:
            self.q.put(("tg", text))

    def sheet(self, typ, data):
        if C.SHEET_URL:
            self.q.put(("sheet", {"key": C.SHEET_KEY, "type": typ, "data": data, "ver": BOT_VERSION}))

    def _send_tg(self, text):
        url = f"https://api.telegram.org/bot{C.TG_TOKEN}/sendMessage"
        requests.post(url, data={"chat_id": C.TG_CHAT, "text": text[:4000]}, timeout=15)

    def _send_sheet(self, payload):
        r = requests.post(C.SHEET_URL, data=json.dumps(payload), headers={"Content-Type": "text/plain"}, timeout=40)
        if r.status_code >= 400:
            raise RuntimeError(f"sheet HTTP {r.status_code}")
        try:
            j = r.json()
            if not j.get("ok", True):
                raise RuntimeError("sheet: " + str(j.get("err")))
        except ValueError:
            pass

    def _worker(self):
        while True:
            kind, item = self.q.get()
            for attempt in range(5):
                try:
                    if kind == "tg":
                        self._send_tg(item)
                    else:
                        self._send_sheet(item)
                    break
                except Exception as ex:
                    log.warning(f"{kind} send fail ({attempt + 1}/5): {ex}")
                    time.sleep(3 * (attempt + 1))
            else:
                if kind == "sheet":
                    with open(PENDING_SHEET, "a", encoding="utf-8") as f:
                        f.write(json.dumps(item, ensure_ascii=False) + "\n")

    def flush_pending(self):
        if not os.path.exists(PENDING_SHEET) or not C.SHEET_URL:
            return
        try:
            with open(PENDING_SHEET, encoding="utf-8") as f:
                lines = [l for l in f.read().splitlines() if l.strip()]
            os.remove(PENDING_SHEET)
            for l in lines:
                self.q.put(("sheet", json.loads(l)))
            if lines:
                log.info(f"pending sheet rows पुन्हा पाठवले: {len(lines)}")
        except Exception as ex:
            log.warning(f"flush_pending: {ex}")


NT = Notifier()


def append_csv(path, row: dict):
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


# ================================================================= FLATTRADE LOGIN (TOTP)
def _sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def ft_auto_login():
    """User ID + Password + TOTP -> request code -> apitoken.  (Flattrade web login सारखाच flow)"""
    if not all([C.USER, C.PASSWORD, C.TOTP_SECRET, C.API_KEY, C.API_SECRET]):
        raise RuntimeError(".env मध्ये FT_USER_ID / FT_PASSWORD / FT_TOTP_SECRET / FT_API_KEY / FT_API_SECRET भरा")
    try:
        import httpx
        cli = httpx.Client(http2=True, timeout=30)
    except Exception:
        cli = requests.Session()
    hdr = {"Accept": "application/json", "Accept-Language": "en-US,en;q=0.5",
           "Origin": "https://auth.flattrade.in", "Referer": "https://auth.flattrade.in/",
           "User-Agent": "Mozilla/5.0"}
    r = cli.post("https://authapi.flattrade.in/auth/session", headers=hdr)
    sid = r.text.strip().strip('"')
    if not sid or r.status_code != 200:
        raise RuntimeError(f"session fail HTTP {r.status_code}: {r.text[:200]}")
    # TOTP window संपत आली असेल तर नवीन code ची वाट
    if int(time.time()) % 30 > 26:
        time.sleep(5)
    body = {"UserName": C.USER, "Password": _sha(C.PASSWORD), "App": "", "ClientID": "", "Key": "",
            "APIKey": C.API_KEY, "PAN_DOB": pyotp.TOTP(C.TOTP_SECRET).now(), "Sid": sid, "Override": ""}
    r = cli.post("https://authapi.flattrade.in/ftauth", json=body, headers=hdr)
    j = r.json()
    if str(j.get("emsg", "")).upper() == "DUPLICATE":
        body["Override"] = "Y"
        r = cli.post("https://authapi.flattrade.in/ftauth", json=body, headers=hdr)
        j = r.json()
    red = j.get("RedirectURL") or j.get("redirectURL") or ""
    code = (parse_qs(urlparse(red).query).get("code") or [None])[0]
    if not code:
        raise RuntimeError(f"ftauth fail: {str(j)[:300]}")
    r = requests.post("https://authapi.flattrade.in/trade/apitoken", timeout=30,
                      json={"api_key": C.API_KEY, "request_code": code, "api_secret": _sha(C.API_KEY + code + C.API_SECRET)})
    j = r.json()
    tok = j.get("token")
    if not tok:
        raise RuntimeError(f"apitoken fail: {str(j)[:300]}")
    return tok


def manual_login():
    """Auto-login बंद पडले तर : browser मध्ये login करून redirect URL मधला code paste करा."""
    print("\nहा link browser मध्ये उघडा, login करा :")
    print(f"https://auth.flattrade.in/?app_key={C.API_KEY}\n")
    red = input("Login नंतर उघडलेला पूर्ण URL (किंवा फक्त code) इथे paste करा : ").strip()
    code = (parse_qs(urlparse(red).query).get("code") or [red])[0]
    r = requests.post("https://authapi.flattrade.in/trade/apitoken", timeout=30,
                      json={"api_key": C.API_KEY, "request_code": code, "api_secret": _sha(C.API_KEY + code + C.API_SECRET)})
    tok = r.json().get("token")
    if not tok:
        raise RuntimeError(f"apitoken fail: {r.text[:300]}")
    save_token(tok)
    print("✅ Token saved. आता bot restart करा : sudo systemctl restart supersynth")


def save_token(tok):
    with open(TOKEN_FILE, "w") as f:
        json.dump({"date": now_ist().strftime("%Y-%m-%d"), "token": tok}, f)


def load_token():
    try:
        with open(TOKEN_FILE) as f:
            j = json.load(f)
        if j.get("date") == now_ist().strftime("%Y-%m-%d"):
            return j.get("token")
    except Exception:
        pass
    return None


# ================================================================= NOREN REST CLIENT
class SessionExpired(Exception):
    pass


class Noren:
    def __init__(self):
        self.host = None
        self.token = None
        self.uid = C.USER

    def _raw(self, host, route, payload, token):
        data = "jData=" + json.dumps(payload) + "&jKey=" + token
        r = requests.post(host + route, data=data, timeout=20)
        try:
            return r.json()
        except ValueError:
            raise RuntimeError(f"{route} HTTP {r.status_code}: {r.text[:200]}")

    def call(self, route, payload, _retry=True):
        payload = dict(payload)
        payload.setdefault("uid", self.uid)
        try:
            j = self._raw(self.host, route, payload, self.token)
        except (requests.ConnectionError, requests.Timeout) as ex:
            if not _retry:
                raise
            log.warning(f"{route} network: {ex} — पुन्हा")
            time.sleep(2)
            return self.call(route, payload, False)
        if isinstance(j, dict) and j.get("stat") == "Not_Ok" and "session" in str(j.get("emsg", "")).lower():
            if not _retry:
                raise SessionExpired(j.get("emsg"))
            log.warning("Session expired — पुन्हा login")
            self.login(force=True)
            return self.call(route, payload, False)
        return j

    def login(self, force=False):
        tok = None if force else load_token()
        if not tok:
            last = None
            for i in range(6):
                try:
                    tok = ft_auto_login()
                    break
                except Exception as ex:
                    last = ex
                    log.error(f"Login प्रयत्न {i + 1}/6 fail: {ex}")
                    time.sleep(20)
            if not tok:
                NT.tg(f"❌ {C.STRATEGY_NAME}: Flattrade login fail — {last}\nManual: python3 bot.py --manual-login")
                raise RuntimeError(f"login fail: {last}")
            save_token(tok)
        # host probe : जो host Limits ला Ok देतो तो वापरा
        for h in C.HOSTS:
            try:
                j = self._raw(h, "Limits", {"uid": self.uid, "actid": self.uid}, tok)
                if isinstance(j, dict) and j.get("stat") == "Ok":
                    self.host, self.token = h, tok
                    log.info(f"✅ Flattrade login OK | host {h}")
                    return j
                log.warning(f"host {h}: {str(j)[:150]}")
            except Exception as ex:
                log.warning(f"host {h}: {ex}")
        if not force:
            return self.login(force=True)
        raise RuntimeError("कोणताही Flattrade host Ok देत नाही (token / host तपासा)")

    # ---- wrappers ----
    def limits(self):
        return self.call("Limits", {"actid": self.uid})

    def tpseries(self, exch, token, st, et, intrv="15"):
        return self.call("TPSeries", {"exch": exch, "token": str(token), "st": str(int(st)), "et": str(int(et)), "intrv": str(intrv)})

    def quote(self, exch, token):
        return self.call("GetQuotes", {"exch": exch, "token": str(token)})

    def place(self, bs, tsym, qty, price, remarks=""):
        return self.call("PlaceOrder", {"ordersource": "API", "actid": self.uid, "trantype": bs, "prd": C.PRODUCT,
                                        "exch": "NFO", "tsym": tsym, "qty": str(int(qty)), "dscqty": "0",
                                        "prctyp": "LMT", "prc": f"{price:.2f}", "ret": "DAY", "remarks": remarks[:40]})

    def modify(self, ordno, tsym, qty, price):
        return self.call("ModifyOrder", {"ordersource": "API", "actid": self.uid, "norenordno": str(ordno), "exch": "NFO",
                                         "tsym": tsym, "qty": str(int(qty)), "prctyp": "LMT", "prc": f"{price:.2f}"})

    def cancel(self, ordno):
        return self.call("CancelOrder", {"ordersource": "API", "norenordno": str(ordno)})

    def history(self, ordno):
        j = self.call("SingleOrdHist", {"norenordno": str(ordno)})
        return j if isinstance(j, list) else []

    def positions(self):
        j = self.call("PositionBook", {"actid": self.uid})
        return j if isinstance(j, list) else []


# ================================================================= SCRIP MASTER (NIFTY options)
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
        self.opts = {}       # (expiry, strike, 'CE'/'PE') -> {tsym, token, lot}
        self.expiries = []
        self.loaded_on = None

    def load(self, force=False):
        today = now_ist().date()
        if self.loaded_on == today and not force:
            return
        fresh = os.path.exists(SCRIP_FILE) and datetime.fromtimestamp(os.path.getmtime(SCRIP_FILE), IST).date() == today
        if not fresh or force:
            try:
                r = requests.get(C.SCRIP_URL, timeout=60)
                r.raise_for_status()
                with open(SCRIP_FILE, "wb") as f:
                    f.write(r.content)
                log.info(f"scripmaster download OK ({len(r.content) // 1024} KB)")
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
        ix = {"token": find(["token", "exchangetoken", "instrumenttoken"]),
              "lot": find(["lotsize", "lot", "ls"], "lot"),
              "symbol": find(["symbol", "underlying", "name"]),
              "tsym": find(["tradingsymbol", "tsym"], "trading"),
              "expiry": find(["expiry", "expirydate", "expdate"], "exp"),
              "strike": find(["strike", "strikeprice", "strprc"], "strike"),
              "opt": find(["optiontype", "opttype", "optt"], "option")}
        if ix["token"] is None or ix["tsym"] is None:
            raise RuntimeError(f"scripmaster columns ओळखता आले नाहीत: {rows[0]}")
        opts, exps = self._parse(rows, ix, use_symcol=ix["symbol"] is not None)
        if not opts and ix["symbol"] is not None:
            opts, exps = self._parse(rows, ix, use_symcol=False)      # Symbol column वेगळा निघाला तर tsym वरून
        if not opts:
            raise RuntimeError("scripmaster मध्ये NIFTY options सापडले नाहीत")
        self.opts, self.expiries, self.loaded_on = opts, sorted(e for e in exps if e >= today), today
        log.info(f"NIFTY options: {len(opts)} | expiries: {[str(e) for e in self.expiries[:4]]}")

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
                    if m:
                        opt = "CE" if m.group(5) == "C" else "PE"
                    else:
                        continue
                exp = _pdate(row[ix["expiry"]]) if ix["expiry"] is not None else None
                if exp is None and m:
                    exp = date(2000 + int(m.group(4)), _MON[m.group(3)], int(m.group(2)))
                stk = float(row[ix["strike"]]) if ix["strike"] is not None and row[ix["strike"]].strip() else (float(m.group(6)) if m else None)
                if exp is None or stk is None:
                    continue
                lot = int(float(row[ix["lot"]])) if ix["lot"] is not None and row[ix["lot"]].strip() else 0
                opts[(exp, int(round(stk)), opt)] = {"tsym": tsym, "token": row[ix["token"]].strip(), "lot": lot}
                exps.add(exp)
            except Exception:
                continue
        return opts, exps

    def pick_expiry(self, today, after_today=False):
        # 🆕 SS2.0 — MONTHLY : प्रत्येक महिन्याची शेवटची expiry. आज monthly expiry असेल तर पुढचा महिना.
        last = {}
        for e in self.expiries:
            k = (e.year, e.month)
            if k not in last or e > last[k]:
                last[k] = e
        mons = sorted(v for v in last.values() if v >= today)
        if after_today or C.SKIP_EXPIRY_DAY:
            mons = [m for m in mons if m > today]
        if not mons:
            raise RuntimeError("MONTHLY expiry सापडली नाही (scripmaster तपासा)")
        return mons[0]

    def get(self, exp, strike, opt):
        return self.opts.get((exp, int(strike), opt))


# ================================================================= SUPERTREND (Pine सारखाच)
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


def _sma(vals, n):
    return [None if i + 1 < n else sum(vals[i + 1 - n:i + 1]) / n for i in range(len(vals))]


def supertrend(bars):
    """bars = [{o,h,l,c}] जुने -> नवीन. परत: (dirs, lines) — dir 1 = UP (हिरवा), -1 = DOWN (लाल)"""
    o = [b["o"] for b in bars]
    h = [b["h"] for b in bars]
    l = [b["l"] for b in bars]
    c = [b["c"] for b in bars]
    n = len(bars)
    tr = [h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(n)]
    atr_rma = _rma(tr, C.ST_PERIOD)
    dirs, lines = [], []
    if C.ST_METHOD == "BUILTIN":
        src = [(h[i] + l[i]) / 2 for i in range(n)]
        pl = pu = None
        pst = None
        for i in range(n):
            a = atr_rma[i]
            if a is None:
                dirs.append(1)
                lines.append(None)
                continue
            ub, lb = src[i] + C.ST_MULT * a, src[i] - C.ST_MULT * a
            ppl, ppu = (pl or 0.0), (pu or 0.0)
            lb = lb if (lb > ppl or c[i - 1] < ppl) else ppl
            ub = ub if (ub < ppu or c[i - 1] > ppu) else ppu
            if i == 0 or atr_rma[i - 1] is None:
                d = 1
            elif pst is not None and pst == ppu:
                d = -1 if c[i] > ub else 1
            else:
                d = 1 if c[i] < lb else -1
            st = lb if d == -1 else ub
            pl, pu, pst = lb, ub, st
            dirs.append(1 if d == -1 else -1)   # TV: -1 = up
            lines.append(st)
        return dirs, lines
    # CUSTOM (Pine v4 custom code)
    if C.ST_SOURCE == "hl2":
        src = [(h[i] + l[i]) / 2 for i in range(n)]
    elif C.ST_SOURCE == "close":
        src = c[:]
    elif C.ST_SOURCE == "ohlc4":
        src = [(o[i] + h[i] + l[i] + c[i]) / 4 for i in range(n)]
    else:
        src = [(h[i] + l[i] + c[i]) / 3 for i in range(n)]
    atr = atr_rma if C.ST_ATR_RMA else _sma(tr, C.ST_PERIOD)
    cUp = cDn = None
    cDir = 1
    for i in range(n):
        a = atr[i]
        bUp = None if a is None else src[i] - C.ST_MULT * a
        bDn = None if a is None else src[i] + C.ST_MULT * a
        pUp = cUp if cUp is not None else bUp
        pDn = cDn if cDn is not None else bDn
        prevc = c[i - 1] if i > 0 else None
        if prevc is not None and pUp is not None and prevc > pUp:
            cUp = None if bUp is None else max(bUp, pUp)
        else:
            cUp = bUp
        if prevc is not None and pDn is not None and prevc < pDn:
            cDn = None if bDn is None else min(bDn, pDn)
        else:
            cDn = bDn
        prev = cDir
        if prev == -1 and pDn is not None and c[i] > pDn:
            cDir = 1
        elif prev == 1 and pUp is not None and c[i] < pUp:
            cDir = -1
        dirs.append(cDir)
        lines.append(cUp if cDir == 1 else cDn)
    return dirs, lines


# ================================================================= STATE
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"last_dir": None, "position": None, "trade_seq": 0, "month_key": 0, "month_real": 0.0,
                "cap_hit": False, "cap_count": 0, "day_real": {}, "holiday": None}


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


# ================================================================= 🆕 ST-SF2.1 खर्चाचा अभ्यास
def _fl(x):
    try:
        return float(x)
    except Exception:
        return None


def cost_calc(r):
    """trade_record / trades.csv ची ओळ → spot vs synthetic vs charges. cost_pts = spot_pts − syn_pts + charges_pts"""
    sg = 1 if str(r.get("side", "")).upper().startswith("BUY") else -1
    k, si, so = _fl(r.get("strike")), _fl(r.get("spot_entry")), _fl(r.get("spot_exit"))
    ci, co, pi, po = _fl(r.get("ce_entry")), _fl(r.get("ce_exit")), _fl(r.get("pe_entry")), _fl(r.get("pe_exit"))
    qty, chg, net = _fl(r.get("qty")) or 65.0, _fl(r.get("charges")) or 0.0, _fl(r.get("net")) or 0.0
    if None in (k, si, so, ci, co, pi, po):
        return None
    syn_in, syn_out = k + ci - pi, k + co - po
    spot_pts, syn_pts = (so - si) * sg, (syn_out - syn_in) * sg
    cp = chg / qty
    return {"n": r.get("trade_no"), "date": str(r.get("exit_time", ""))[:10], "side": "BUY" if sg == 1 else "SELL",
            "spot_in": si, "spot_out": so, "spot_pts": spot_pts, "syn_in": syn_in, "syn_out": syn_out, "syn_pts": syn_pts,
            "basis_in": syn_in - si, "basis_out": syn_out - so, "charges": chg, "charges_pts": cp,
            "cost_pts": spot_pts - syn_pts + cp, "pnl": net}


def cost_rows():
    try:
        with open(TRADES_CSV, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if str(r.get("entry_time", ""))[:10] >= COST_FROM]
    except Exception:
        return []
    out = []
    for r in rows:
        c = cost_calc(r)
        if c:
            out.append(c)
    return out


def study_verdict(n, avg):
    if n < 20:
        return "मोजणी चालू"
    if avg <= 12:
        return "✅ चालू ठेवा"
    if avg <= 20:
        return "🟡 काठावर"
    return "🔴 ST-SF2 बंद करून ST-S2 विचार करा"


def study_line():
    cs = cost_rows()
    n = len(cs)
    if not n:
        return f"SFL_STUDY|0/20|-|-|-|0|मोजणी चालू ({COST_FROM} पासून अजून trade नाही)"
    v = sorted(c["cost_pts"] for c in cs)
    avg = sum(v) / n
    med = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    return (f"SFL_STUDY|{n}/20|{avg:+.2f}|{med:+.2f}|{v[-1]:+.2f}|{sum(c['pnl'] for c in cs):.0f}|{study_verdict(n, avg)}")


def sts2p_text(bot):
    try:
        with open(os.path.join(PAPER_DATA, "state.json"), encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        return "ST-S2 PAPER चा data सापडला नाही (sts2p service चालू आहे का?)"
    rows = []
    try:
        with open(os.path.join(PAPER_DATA, "trades.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except Exception:
        pass
    net = sum(_fl(r.get("net")) or 0 for r in rows)
    slips = [(_fl(r.get("entry_slip")) or 0) + (_fl(r.get("exit_slip")) or 0) for r in rows]
    p = st.get("position")
    pos = "FLAT"
    if p:
        pos = f"{p['side']} SELL {p['strike']} {p['expiry']} @ {p['entry']:.2f} (entry {p['entry_time'][5:16]})"
        try:
            j = bot.api.quote("NFO", p["token"])
            ask = float(j.get("sp1") or 0) or float(j.get("lp") or 0)
            pos += f"\nआत्ता ask {ask:.2f} → MTM ₹{(p['entry'] - ask) * 65:,.0f}"
        except Exception:
            pass
    return (f"🧪 ST-S2 PAPER\n📌 {pos}\n"
            f"✅ बंद trades {len(rows)} | एकूण net ₹{net:,.0f}" +
            (f" | सरासरी slip {sum(slips) / len(slips):.2f} pts/trade" if slips else ""))


# ================================================================= THE BOT
class Bot:
    def __init__(self):
        self.api = Noren()
        self.sc = Scrips()
        self.s = load_state()
        self.last_spot = None
        self.last_line = None
        self.lock = threading.RLock()        # 🆕 SS1.3 — Telegram commands आणि 15m तपासणी एकाच वेळी orders टाकू नयेत
        self.last_eval = None                # 🆕 SS1.3 — /status साठी शेवटची तपासणी
        self.next_event = None
        self.exit_confirm_until = 0.0
        self.last_tick = None                # 🆕 SS1.6 — SL पहाऱ्याचा शेवटचा spot
        self.flt = None                      # 🆕 SS2.0 — आजचा EMA100 filter {day, close, ema, cdate, src}

    # ---------- helpers ----------
    def halted(self):
        return os.path.exists(HALT_FILE)

    def halt(self, why):
        with open(HALT_FILE, "w", encoding="utf-8") as f:
            f.write(ts() + " " + why)
        NT.tg(f"🛑 HALT — {C.STRATEGY_NAME}\n{why}\nBroker app मध्ये positions तपासा. दुरुस्त झाल्यावर : python3 bot.py --clear-halt")
        NT.sheet("log", {"time": ts(), "level": "HALT", "msg": why})

    def ltp(self, token):
        j = self.api.quote("NFO", token)
        try:
            return float(j.get("lp")), j
        except Exception:
            raise RuntimeError(f"quote fail {token}: {str(j)[:150]}")

    def _round(self, p, bs):
        t = C.TICK
        q = math.ceil(p / t - 1e-9) if bs == "B" else math.floor(p / t + 1e-9)
        return max(t, round(q * t, 2))

    def _px(self, ltp, bs, mult, q):
        p = ltp * (1 + mult * C.BUF_PCT / 100) if bs == "B" else ltp * (1 - mult * C.BUF_PCT / 100)
        p = self._round(p, bs)
        try:
            uc, lc = float(q.get("uc", 0) or 0), float(q.get("lc", 0) or 0)
            if bs == "B" and uc > 0:
                p = min(p, uc)
            if bs == "S" and lc > 0:
                p = max(p, lc)
        except Exception:
            pass
        return p

    def order_log(self, row):
        append_csv(ORDERS_CSV, row)
        NT.sheet("order", row)

    # ---------- one leg order (LIMIT + chase) ----------
    def exec_leg(self, inst, bs, qty, trade_no, action):
        """परत : सरासरी fill price, किंवा None (fail)."""
        tsym, token = inst["tsym"], inst["token"]
        self.leg_ltp0 = None                         # 🆕 ST-SF2.1 — order आधीचा LTP (slip मोजण्यासाठी)
        if C.MODE != "LIVE":
            px, _ = self.ltp(token)
            self.leg_ltp0 = px
            self.order_log({"time": ts(), "trade_no": trade_no, "action": action, "tsym": tsym, "bs": bs, "qty": qty,
                            "limit": px, "avg": px, "order_no": "PAPER", "status": "COMPLETE", "tries": 0, "mode": "PAPER", "remark": ""})
            return px
        remain, value, filled_total = qty, 0.0, 0
        while remain > 0:
            chunk = min(remain, C.FREEZE_QTY)
            ltp, q = self.ltp(token)
            if self.leg_ltp0 is None:
                self.leg_ltp0 = ltp
            price = self._px(ltp, bs, 1, q)
            r = self.api.place(bs, tsym, chunk, price, f"SS{trade_no}{action[:2]}")
            ordno = r.get("norenordno") if isinstance(r, dict) else None
            if not ordno:
                self.order_log({"time": ts(), "trade_no": trade_no, "action": action, "tsym": tsym, "bs": bs, "qty": chunk,
                                "limit": price, "avg": "", "order_no": "", "status": "REJECTED", "tries": 0, "mode": "LIVE",
                                "remark": str(r.get("emsg") if isinstance(r, dict) else r)[:120]})
                return None
            status, avg, fill, rej, tries = "OPEN", 0.0, 0, "", 0
            for tries in range(C.CHASE_TRIES + 1):
                t_end = time.time() + C.CHASE_WAIT
                while time.time() < t_end:
                    time.sleep(1)
                    hist = self.api.history(ordno)
                    if hist:
                        hh = hist[0]
                        status = str(hh.get("status", "")).upper()
                        avg = float(hh.get("avgprc", 0) or 0)
                        fill = int(float(hh.get("fillshares", 0) or 0))
                        rej = hh.get("rejreason", "")
                        if status in ("COMPLETE", "REJECTED", "CANCELED", "CANCELLED"):
                            break
                if status in ("COMPLETE", "REJECTED", "CANCELED", "CANCELLED"):
                    break
                if tries < C.CHASE_TRIES:
                    ltp, q = self.ltp(token)
                    price = self._px(ltp, bs, tries + 2, q)       # प्रत्येक प्रयत्नाला buffer वाढतो
                    self.api.modify(ordno, tsym, chunk, price)
                    log.info(f"chase {tsym} {bs} try {tries + 1} -> {price}")
            if status != "COMPLETE":
                if status not in ("REJECTED", "CANCELED", "CANCELLED"):
                    self.api.cancel(ordno)
                    time.sleep(1)
                    hist = self.api.history(ordno)
                    if hist:
                        fill = int(float(hist[0].get("fillshares", 0) or 0))
                        avg = float(hist[0].get("avgprc", 0) or 0)
                self.order_log({"time": ts(), "trade_no": trade_no, "action": action, "tsym": tsym, "bs": bs, "qty": chunk,
                                "limit": price, "avg": avg, "order_no": ordno, "status": status + (f" fill {fill}" if fill else ""),
                                "tries": tries, "mode": "LIVE", "remark": str(rej)[:120]})
                if fill > 0:
                    self.halt(f"{tsym} {bs} partial fill {fill}/{chunk} (order {ordno}) — बाकी qty manually करा")
                return None
            self.order_log({"time": ts(), "trade_no": trade_no, "action": action, "tsym": tsym, "bs": bs, "qty": chunk,
                            "limit": price, "avg": avg, "order_no": ordno, "status": "COMPLETE", "tries": tries, "mode": "LIVE", "remark": ""})
            value += avg * chunk
            filled_total += chunk
            remain -= chunk
        return value / filled_total

    # ---------- open synthetic ----------
    def open_position(self, side, spot, reason, bar_time, roll=False, ref=None, lots=None, carry=None):
        """परत : True = entry झाली · False = fail (पुढच्या candle ला पुन्हा) · None = मुद्दाम skip (lots 0)"""
        today = now_ist().date()
        self.sc.load()
        exp = self.sc.pick_expiry(today, after_today=roll)
        atm = int(round(spot / C.STRIKE_STEP) * C.STRIKE_STEP)
        ce, pe = self.sc.get(exp, atm, "CE"), self.sc.get(exp, atm, "PE")
        if not ce or not pe:
            NT.tg(f"⚠️ {exp} {atm} CE/PE scripmaster मध्ये नाही — entry skip")
            return False
        lot = C.LOT_SIZE or ce["lot"] or 65
        if lots is None:                                      # 🆕 SS2.0 — प्रत्येक entry ला lots पुन्हा मोजा
            lots, why = self.calc_lots(spot, lot)
            if lots < 1:
                NT.tg(f"⚠️ {side} entry skip — lots 0 ({why}). Flat, पुढच्या flip ची वाट.")
                return None
        qty = lots * lot
        self.s["trade_seq"] += 1
        tn = self.s["trade_seq"]
        legs_plan = [("B", "CE", ce), ("S", "PE", pe)] if side == "LONG" else [("B", "PE", pe), ("S", "CE", ce)]
        legs = []
        for bs, opt, inst in legs_plan:
            px = self.exec_leg(inst, bs, qty, tn, "ENTRY")
            if px is None:
                # पहिला leg झाला असेल तर तो उलटा करा
                for lg in legs:
                    back = "S" if lg["bs"] == "B" else "B"
                    bpx = self.exec_leg({"tsym": lg["tsym"], "token": lg["token"]}, back, lg["qty"], tn, "UNDO")
                    if bpx is None:
                        self.s["position"] = {"side": side, "trade_no": tn, "broken": True, "legs": legs, "expiry": str(exp),
                                              "strike": atm, "entry_time": ts(), "spot_entry": spot, "entry_reason": reason}
                        save_state(self.s)
                        self.halt(f"Trade {tn}: {opt} leg fail आणि पहिला leg उलटता आला नाही — HALF POSITION!")
                        return False
                self.s["trade_seq"] -= 1
                save_state(self.s)
                NT.tg(f"⚠️ Trade {tn} entry fail ({inst['tsym']}) — position flat, पुढच्या candle ला पुन्हा प्रयत्न")
                return False
            legs.append({"bs": bs, "opt": opt, "tsym": inst["tsym"], "token": inst["token"], "qty": qty, "entry": px,
                         "exit": None, "chg": leg_charges(px, qty, bs), "ltp0": self.leg_ltp0})
        pos = {"side": side, "trade_no": tn, "legs": legs, "expiry": str(exp), "strike": atm, "lot": lot, "qty": qty,
               "entry_time": ts(), "bar_time": str(bar_time), "spot_entry": spot, "entry_reason": reason,
               "ref_spot": float(ref) if ref else float(spot),          # 🆕 SS1.6 — SL चा आधार (roll नंतरही मूळ)
               "lots": lots, "be_armed": bool((carry or {}).get("be_armed")), "peak_pts": float((carry or {}).get("peak_pts", 0.0))}
        self.s["position"] = pos
        save_state(self.s)
        rec = self.trade_record(pos, status="OPEN")
        NT.sheet("trade_open", rec)
        NT.tg(f"🟢 ENTRY T-{tn} {'BUY (Long Syn)' if side == 'LONG' else 'SELL (Short Syn)'}\n"
              f"Spot {spot:.2f} | {exp} {atm}\n" +
              "\n".join(f"{l['bs']} {l['tsym']} x{l['qty']} @ {l['entry']:.2f}" for l in legs) +
              f"\nकारण: {reason} | Lots {lots} ({C.LOT_MODE}) | {C.MODE}" + self.levels_text(pos))
        lg = {l["opt"]: l for l in legs}                                     # 🆕 ST-SF2.0 — SFL ENTRY नोंद
        f, le, nw = self.flt or {}, self.last_eval or {}, now_ist()
        NT.tg(f"SFL|{nw:%Y-%m-%d}|{nw:%H:%M}|ENTRY|{'BUY' if side == 'LONG' else 'SELL'}|{spot:.2f}|"
              f"{(le.get('line') or 0):.2f}|{(f.get('ema') or 0):.2f}|{(f.get('close') or 0):.2f}|{exp}|"
              f"CE {atm} {lg['CE']['bs']}@{lg['CE']['entry']:.2f}|PE {atm} {lg['PE']['bs']}@{lg['PE']['entry']:.2f}|{lots}")
        try:                                                                  # 🆕 ST-SF2.1 — SFL_SLIP
            def sl(l):
                l0 = l.get("ltp0") or l["entry"]
                return (l["entry"] - l0) if l["bs"] == "B" else (l0 - l["entry"])
            ce, pe = lg["CE"], lg["PE"]
            NT.tg(f"SFL_SLIP|{nw:%Y-%m-%d}|{nw:%H:%M}|#{tn}|signal spot {spot:.2f}|"
                  f"CE {ce['bs']} ltp {(ce.get('ltp0') or 0):.2f}→fill {ce['entry']:.2f} ({sl(ce):+.2f})|"
                  f"PE {pe['bs']} ltp {(pe.get('ltp0') or 0):.2f}→fill {pe['entry']:.2f} ({sl(pe):+.2f})|"
                  f"slip {sl(ce) + sl(pe):+.2f} pts|basis_in {atm + ce['entry'] - pe['entry'] - spot:+.2f}")
        except Exception as ex:
            log.warning(f"SFL_SLIP: {ex}")
        return True

    # ---------- 🆕 SS1.6 ⭐ नियम helpers ----------
    def ref_spot(self, pos):
        return float(pos.get("ref_spot") or pos["spot_entry"])

    def open_pts(self, pos, spot):
        return (float(spot) - self.ref_spot(pos)) * (1 if pos["side"] == "LONG" else -1)

    def levels_text(self, pos):
        if not pos or pos.get("broken"):
            return ""
        sg, ref, out = (1 if pos["side"] == "LONG" else -1), self.ref_spot(pos), []
        if pos.get("be_armed"):
            out.append(f"🔒 SL = entry {ref:.2f} (Breakeven चालू)")
        else:
            out.append(f"SL {ref - sg * C.SL_PTS:.2f} ({C.SL_PTS:g} pts)")
            if C.BE_ON:
                out.append(f"{ref + sg * C.BE_PTS:.2f} गाठला की SL = entry")
        if C.BOOK_ON:
            out.append(f"{C.BOOK_TIME[0]}:{C.BOOK_TIME[1]:02d} ला ≥{C.BOOK_PTS:g} pts म्हणजे {ref + sg * C.BOOK_PTS:.2f} पार असेल तर book")
        return ("\n🎯 " + " | ".join(out)) if out else ""

    # ---------- 🆕 SS2.0 lots ----------
    def broker_capital(self):
        lim = self.api.limits()
        g = lambda k: float(lim.get(k, 0) or 0)
        return g("cash") + g("payin") + g("brkcollamt") - g("payout")

    def calc_lots(self, spot, lot):
        per = spot * lot * C.LOT_MARGIN_PCT
        if C.LOT_MODE == "AUTO":
            cap = C.CAPITAL_RS if C.CAPITAL_RS > 0 else self.broker_capital()
            n = int(cap // per) if per > 0 else 0
            return min(n, C.LOTS_MAX), f"AUTO भांडवल ₹{cap:,.0f} ÷ ₹{per:,.0f}"
        return min(C.LOTS, C.LOTS_MAX), "FIXED"

    # ---------- 🆕 SS2.0 EMA100 daily filter ----------
    def daily_closes(self):
        """[(date, close)] जुने -> नवीन, आजचा दिवस वगळून. आधी Flattrade EODChartData, नाहीतर Yahoo ^NSEI."""
        today = now_ist().date()
        et = now_ist()
        st = et - timedelta(days=800)
        for sym in ("NSE:Nifty 50", "NSE:NIFTY", "NSE:NIFTY INDEX", "NSE:NIFTY 50"):
            try:
                j = self.api.call("EODChartData", {"sym": sym, "from": str(int(st.timestamp())), "to": str(int(et.timestamp()))})
                if not isinstance(j, list) or not j:
                    continue
                out = {}
                for r in j:
                    if isinstance(r, str):
                        r = json.loads(r)
                    t = r.get("time") or r.get("ssboe")
                    d = None
                    if str(t).isdigit():
                        d = datetime.fromtimestamp(int(t), IST).date()
                    else:
                        d = _pdate(str(t).split(" ")[0])
                    cl = float(r.get("intc") or 0)
                    if d and cl > 0 and d < today:
                        out[d] = cl
                if len(out) >= C.FILTER_LEN + 20:
                    return sorted(out.items()), "Flattrade " + sym
            except Exception as ex:
                log.warning(f"EODChartData {sym}: {ex}")
        try:
            r = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI", params={"range": "3y", "interval": "1d"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()["chart"]["result"][0]
            out = {}
            for t, cl in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
                d = datetime.fromtimestamp(int(t), IST).date()
                if cl and d < today:
                    out[d] = float(cl)
            if len(out) >= C.FILTER_LEN + 20:
                return sorted(out.items()), "Yahoo ^NSEI"
        except Exception as ex:
            log.warning(f"Yahoo daily: {ex}")
        return [], "कोणताही source नाही"

    def filter_info(self, force=False):
        today = str(now_ist().date())
        if self.flt and self.flt.get("day") == today and not force:
            return self.flt
        rows, src = self.daily_closes()
        if len(rows) < C.FILTER_LEN + 20:
            self.flt = {"day": today, "ok": False, "src": src}
            NT.tg(f"⚠️ EMA{C.FILTER_LEN} filter : daily data मिळाला नाही ({src}) — आज नवीन entry बंद (चालू trade चे exits चालू).")
            return self.flt
        k = 2.0 / (C.FILTER_LEN + 1)
        ema = rows[0][1]
        for _, c in rows[1:]:
            ema = c * k + ema * (1 - k)
        cdate, close = rows[-1]
        self.flt = {"day": today, "ok": True, "close": close, "ema": ema, "cdate": str(cdate), "src": src,
                    "allow": "BUY" if close > ema else ("SELL" if close < ema else "NONE")}
        log.info(f"EMA filter : {self.flt}")
        NT.tg(f"📏 EMA{C.FILTER_LEN} filter ({cdate} चा close) : {close:,.2f} vs EMA {ema:,.2f} → आज फक्त "
              f"{'BUY 🟢' if close > ema else 'SELL 🔴'} entries | data : {src}")
        return self.flt

    def filter_allows(self, want):
        if not C.FILTER_ON:
            return True, "filter OFF"
        f = self.filter_info()
        if not f.get("ok"):
            return False, "daily data नाही"
        need = "BUY" if want == "LONG" else "SELL"
        if f["allow"] == need:
            return True, f"close {f['close']:,.2f} {'>' if need == 'BUY' else '<'} EMA {f['ema']:,.2f}"
        return False, f"कालचा close {f['close']:,.2f} {'<' if need == 'BUY' else '>'} EMA{C.FILTER_LEN} {f['ema']:,.2f}"

    # ---------- close synthetic ----------
    def close_position(self, reason, spot, code="FLIP"):
        pos = self.s["position"]
        if not pos:
            return True
        tn = pos["trade_no"]
        order = sorted(pos["legs"], key=lambda x: 0 if x["bs"] == "S" else 1)   # आधी sold leg buy-back (margin सुरक्षित)
        for lg in order:
            if lg.get("exit") is not None:
                continue
            back = "B" if lg["bs"] == "S" else "S"
            px = None
            for _ in range(3):
                px = self.exec_leg({"tsym": lg["tsym"], "token": lg["token"]}, back, lg["qty"], tn, "EXIT")
                if px is not None:
                    break
                time.sleep(3)
            if px is None:
                save_state(self.s)
                self.halt(f"Trade {tn}: {lg['tsym']} exit fail — position अर्धवट उघडी!")
                return False
            lg["exit"] = px
            lg["chg"] += leg_charges(px, lg["qty"], back)
            save_state(self.s)
        gross = sum(((l["exit"] - l["entry"]) if l["bs"] == "B" else (l["entry"] - l["exit"])) * l["qty"] for l in pos["legs"])
        chg = sum(l["chg"] for l in pos["legs"])
        net = gross - chg
        pos.update({"exit_time": ts(), "spot_exit": spot, "exit_reason": reason, "gross": gross, "charges": chg, "net": net})
        rec = self.trade_record(pos, status="CLOSED")
        append_csv(TRADES_CSV, rec)
        try:                                                                  # 🆕 ST-SF2.1 — SFL_COST + SFL_STUDY
            c, nw2 = cost_calc(rec), now_ist()
            NT.tg(f"SFL_COST|{nw2:%Y-%m-%d}|{nw2:%H:%M}|#{tn}|{'BUY' if pos['side'] == 'LONG' else 'SELL'}|"
                  f"{c['spot_in']:.2f}|{c['spot_out']:.2f}|{c['spot_pts']:+.2f}|{c['syn_in']:.2f}|{c['syn_out']:.2f}|"
                  f"{c['syn_pts']:+.2f}|{c['basis_in']:+.2f}|{c['basis_out']:+.2f}|{c['charges']:.0f}|{c['charges_pts']:.2f}|"
                  f"{c['cost_pts']:+.2f}|{c['pnl']:.0f}")
            NT.tg(study_line())
        except Exception as ex:
            log.warning(f"SFL_COST: {ex}")
        NT.sheet("trade_close", rec)
        # month + day realized
        self.s["month_real"] = float(self.s.get("month_real", 0)) + net
        dk = now_ist().strftime("%Y-%m-%d")
        self.s.setdefault("day_real", {})
        self.s["day_real"] = {dk: float(self.s["day_real"].get(dk, 0)) + net}
        self.s["position"] = None
        save_state(self.s)
        pts = (spot - pos["spot_entry"]) * (1 if pos["side"] == "LONG" else -1)
        nw = now_ist()
        NT.tg(f"{'✅' if net >= 0 else '🔻'} EXIT T-{tn} {pos['side']}\nकारण: {reason} | Spot {pos['spot_entry']:.2f} → {spot:.2f}\n"
              f"Gross ₹{gross:,.0f} | Charges ₹{chg:,.0f} | Net ₹{net:,.0f}\nया महिन्याचा नफा ₹{self.s['month_real']:,.0f}")
        NT.tg(f"SFL|{nw:%Y-%m-%d}|{nw:%H:%M}|EXIT|{code}|{pos['spot_entry']:.2f}|{spot:.2f}|{pts:+.2f}|"
              f"{gross:.0f}|{chg:.0f}|{net:.0f}")                            # 🆕 ST-SF2.0 — SFL EXIT नोंद
        return True

    def trade_record(self, pos, status):
        leg = {l["opt"]: l for l in pos["legs"]}
        ce, pe = leg.get("CE", {}), leg.get("PE", {})
        sp_pts = None
        if pos.get("spot_exit") is not None:
            sp_pts = (pos["spot_exit"] - pos["spot_entry"]) * (1 if pos["side"] == "LONG" else -1)
        return {"trade_no": pos["trade_no"], "status": status, "side": "BUY (Long Syn)" if pos["side"] == "LONG" else "SELL (Short Syn)",
                "entry_time": pos.get("entry_time"), "exit_time": pos.get("exit_time", ""), "entry_reason": pos.get("entry_reason", ""),
                "exit_reason": pos.get("exit_reason", ""), "expiry": pos.get("expiry"), "strike": pos.get("strike"),
                "spot_entry": r2(pos.get("spot_entry")), "spot_exit": r2(pos.get("spot_exit")), "spot_points": r2(sp_pts),
                "ce_tsym": ce.get("tsym", ""), "ce_side": ce.get("bs", ""), "ce_entry": r2(ce.get("entry")), "ce_exit": r2(ce.get("exit")),
                "pe_tsym": pe.get("tsym", ""), "pe_side": pe.get("bs", ""), "pe_entry": r2(pe.get("entry")), "pe_exit": r2(pe.get("exit")),
                "lots": pos.get("lots", C.LOTS), "qty": pos.get("qty"), "gross": r2(pos.get("gross")), "charges": r2(pos.get("charges")),
                "net": r2(pos.get("net")), "mode": C.MODE}

    def mtm(self):
        pos = self.s.get("position")
        if not pos:
            return 0.0, {}
        tot, l2 = 0.0, {}
        for l in pos["legs"]:
            if l.get("exit") is not None:
                px = l["exit"]
            else:
                px, _ = self.ltp(l["token"])
            l2[l["tsym"]] = px
            tot += ((px - l["entry"]) if l["bs"] == "B" else (l["entry"] - px)) * l["qty"]
        return tot, l2

    # ---------- candles ----------
    def candles(self, include_forming=False):
        now = now_ist()
        st = now - timedelta(days=C.HISTORY_DAYS)
        boundary = now.replace(second=0, microsecond=0, minute=(now.minute // 15) * 15)
        out = {}
        for _ in range(3):
            j = self.api.tpseries(C.INDEX_EXCH, C.INDEX_TOKEN, st.timestamp(), now.timestamp(), "15")
            if isinstance(j, list) and j:
                break
            log.warning(f"TPSeries रिकामे: {str(j)[:150]}")
            time.sleep(3)
        if not isinstance(j, list):
            raise RuntimeError(f"TPSeries fail: {str(j)[:200]}")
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
            if t is None:
                continue
            if not ((t.hour, t.minute) >= (9, 15) and (t.hour, t.minute) <= (15, 15)):
                continue
            if t >= boundary and not include_forming:
                continue
            out[t] = {"t": t, "o": float(r["into"]), "h": float(r["inth"]), "l": float(r["intl"]), "c": float(r["intc"])}
        return [out[k] for k in sorted(out)]

    # ---------- month cap ----------
    def month_roll(self):
        key = now_ist().year * 100 + now_ist().month
        if key != self.s.get("month_key"):
            if self.s.get("month_key"):
                NT.tg(f"📅 नवीन महिना — मागच्या महिन्याचा नफा ₹{self.s.get('month_real', 0):,.0f}. Cap reset, trading सुरू (flip ची वाट).")
            self.s.update({"month_key": key, "month_real": 0.0, "cap_hit": False})
            save_state(self.s)

    def check_cap(self, mtm=0.0):
        if not C.CAP_ON or self.s.get("cap_hit"):
            return
        run = float(self.s.get("month_real", 0)) + (mtm if C.CAP_MTM else 0.0)
        if run >= C.CAP_AMT:
            self.s["cap_hit"] = True
            self.s["cap_count"] = int(self.s.get("cap_count", 0)) + 1
            save_state(self.s)
            NT.tg(f"🏁 Monthly cap ₹{C.CAP_AMT:,.0f} गाठला (₹{run:,.0f}) — उरलेल्या महिन्यात trading बंद.")

    # ---------- main evaluation (प्रत्येक 15m candle close) ----------
    def evaluate(self, kind):
        with self.lock:
            return self._evaluate(kind)

    def paused(self):
        return os.path.exists(PAUSE_FILE)

    def _evaluate(self, kind):
        if self.halted():
            log.warning("HALT file आहे — evaluation skip")
            return
        self.month_roll()
        bars = self.candles(include_forming=(kind == "last"))
        today = now_ist().date()
        if not bars or bars[-1]["t"].date() != today:
            if now_ist().time() >= datetime.strptime("09:40", "%H:%M").time() or kind != "bar":
                self.s["holiday"] = str(today)
                save_state(self.s)
                NT.tg(f"🏖 आज ({today}) NIFTY candles नाहीत — सुट्टी समजून आजचे काम बंद.")
            return
        dirs, lines = supertrend(bars)
        d, line, bar = dirs[-1], lines[-1], bars[-1]
        spot = bar["c"]
        self.last_spot, self.last_line = spot, line
        self.last_eval = {"time": ts(), "kind": kind, "bar": bar["t"].strftime("%d-%b %H:%M"), "spot": spot, "line": line, "dir": d}
        log.info(f"[{kind}] bar {bar['t']:%d-%b %H:%M} C {spot:.2f} ST {line if line is None else round(line, 2)} dir {d} | last_dir {self.s.get('last_dir')}")

        pos = self.s.get("position")
        if pos and pos.get("broken"):
            self.halt("broken position state")
            return

        # 0) 🆕 SS2.0 — Supertrend settings बदलले (ATR 10 → 14) : जुना last_dir नव्या trend शी जुळवा
        sig = f"{C.ST_METHOD}-{C.ST_PERIOD}-{C.ST_MULT:g}-{C.ST_SOURCE}"
        if self.s.get("st_sig") != sig:
            self.s["st_sig"] = sig
            self.s["last_dir"] = (1 if pos["side"] == "LONG" else -1) if pos else None
            save_state(self.s)
            NT.tg(f"🔧 Supertrend आता {sig}. " + (f"चालू {pos['side']} trade नव्या trend शी तपासतो — उलटा असेल तर flip नियम लागेल."
                                                    if pos else "पुढच्या flip ची वाट."))

        # 0b) 🆕 SS2.0 — Breakeven : शेवटच्या 15m candle चा high/low पण तपासा (10 सेकंदाचा पहारा चुकला तरी)
        if pos and C.BE_ON and not pos.get("be_armed"):
            try:
                if bar["t"] > datetime.fromisoformat(str(pos.get("bar_time"))):
                    sg, ref = (1 if pos["side"] == "LONG" else -1), self.ref_spot(pos)
                    fav = (bar["h"] - ref) if sg == 1 else (ref - bar["l"])
                    if fav >= C.BE_PTS:
                        self.arm_be(pos, fav)
            except Exception as ex:
                log.warning(f"BE bar check: {ex}")

        # 1) पहिल्यांदा चालू — 🆕 SS1.4 दुरुस्ती : last_dir = मागच्या candle चा trend (Pine prevDir सारखे).
        #    त्यामुळे पहिल्याच candle वर flip झाला असेल (उदा. 9:15 gap-up) तर तो चुकत नाही.
        if self.s.get("last_dir") is None:
            prev = dirs[-2] if len(dirs) > 1 else d
            self.s["last_dir"] = prev
            save_state(self.s)
            if prev == d:
                NT.tg(f"🚀 {C.STRATEGY_NAME} सुरू | Supertrend {'UP 🟢' if d == 1 else 'DOWN 🔴'} — पुढच्या flip ची वाट.")
                self.push_status(d, line, spot)
                return
            NT.tg(f"🚀 {C.STRATEGY_NAME} सुरू | या candle वर FLIP {'UP 🟢' if d == 1 else 'DOWN 🔴'} — entry घेतो.")

        flip = d != self.s["last_dir"]
        sig_buy, sig_sell = flip and d == 1, flip and d == -1

        # 2) cap MTM तपासणी (ON असेल तर)
        if pos and C.CAP_ON and C.CAP_MTM and not self.s.get("cap_hit"):
            m, _ = self.mtm()
            self.check_cap(m)
            if self.s.get("cap_hit"):
                self.close_position(f"Month cap {C.CAP_AMT:,.0f}", spot, "CAP")
                pos = None

        # 2b) 🆕 SS1.6 — 3:15 book : 15:15 candle close ला नफा ≥ BOOK_PTS असेल तर exit (flip नसताना)
        hm = (now_ist().hour, now_ist().minute)
        if pos and C.BOOK_ON and kind in ("bar", "last") and hm >= C.BOOK_TIME and not flip:
            pts = self.open_pts(pos, spot)
            log.info(f"3:15 book तपासणी : open {pts:+.2f} pts (हवे ≥ {C.BOOK_PTS:g})")
            if pts >= C.BOOK_PTS:
                if not self.close_position(f"{C.BOOK_TIME[0]}:{C.BOOK_TIME[1]:02d} Book ≥{C.BOOK_PTS:g} pts", spot, "BOOK1515"):
                    return
                self.check_cap()
                NT.tg(f"📘 {C.BOOK_TIME[0]}:{C.BOOK_TIME[1]:02d} book : नफा {pts:+.1f} pts घेतला — आता पुढच्या Supertrend flip ची वाट.")
                pos = None

        # 3) expiry दिवशी roll
        if pos and C.ROLL_ON_EXPIRY and kind == "bar" and pos["expiry"] == str(today) and \
                (now_ist().hour, now_ist().minute) >= C.ROLL_TIME and not flip:
            side, ref, lots = pos["side"], self.ref_spot(pos), pos.get("lots")
            carry = {"be_armed": pos.get("be_armed"), "peak_pts": pos.get("peak_pts", 0.0)}
            if self.close_position("ROLL (expiry)", spot, "ROLL"):
                self.check_cap()
                if not self.s.get("cap_hit"):
                    self.open_position(side, spot, "ROLL (पुढचा महिना)", bar["t"], roll=True, ref=ref, lots=lots, carry=carry)
            pos = self.s.get("position")

        # 4) flip -> exit
        ok = True
        if pos and ((pos["side"] == "LONG" and sig_sell) or (pos["side"] == "SHORT" and sig_buy)):
            ok = self.close_position("ST Flip DOWN" if sig_sell else "ST Flip UP", spot, "FLIP")
            if ok:
                self.check_cap()
        if not ok:
            return

        # 5) flip -> नवीन entry
        pos = self.s.get("position")
        entered_ok = True
        if not pos and flip and self.paused():
            NT.tg(f"⏸ Flip {'UP 🟢' if sig_buy else 'DOWN 🔴'} आला, पण bot PAUSE आहे — नवीन entry घेतली नाही. (/resume ने पुन्हा सुरू)")
        elif not pos and flip and not (C.CAP_ON and self.s.get("cap_hit")):
            want = "LONG" if sig_buy else "SHORT"
            allowed = C.TRADE_SIDE == "BOTH" or (C.TRADE_SIDE == "BUY" and want == "LONG") or (C.TRADE_SIDE == "SELL" and want == "SHORT")
            if allowed:
                fok, fwhy = self.filter_allows(want)                     # 🆕 SS2.0 — EMA100 filter
                if fok:
                    entered_ok = self.open_position(want, spot, ("ST Flip UP" if sig_buy else "ST Flip DOWN") + f" · {fwhy}", bar["t"]) is not False
                else:
                    NT.tg(f"🚫 Flip {'UP 🟢' if sig_buy else 'DOWN 🔴'} आला, पण filter : {fwhy} → {'BUY' if sig_buy else 'SELL'} नाही.\n"
                          f"Position FLAT — पुढच्या flip ची वाट.")
                    f, nw = self.flt or {}, now_ist()                    # 🆕 ST-SF2.0 — SFL BLOCK नोंद
                    NT.tg(f"SFL|{nw:%Y-%m-%d}|{nw:%H:%M}|BLOCK|{'BUY' if sig_buy else 'SELL'} flip|"
                          f"{(f.get('close') or 0):.2f}|{(f.get('ema') or 0):.2f}")
        # entry fail झाली तर last_dir बदलू नका -> पुढच्या candle ला पुन्हा प्रयत्न
        if entered_ok:
            self.s["last_dir"] = d
            save_state(self.s)
        self.push_status(d, line, spot)

    def push_status(self, d, line, spot):
        pos = self.s.get("position")
        try:
            m, l2 = self.mtm()
        except Exception:
            m, l2 = None, {}
        NT.sheet("status", {"time": ts(), "spot": r2(spot), "st_line": r2(line), "trend": "UP 🟢" if d == 1 else "DOWN 🔴",
                            "position": "FLAT" if not pos else f"{pos['side']} T-{pos['trade_no']} {pos['expiry']} {pos['strike']}",
                            "entry_spot": r2(pos["spot_entry"]) if pos else "", "mtm": r2(m),
                            "legs": ", ".join(f"{k} {v:.2f}" for k, v in l2.items()),
                            "month_real": r2(self.s.get("month_real", 0)),
                            "cap": ("OFF" if not C.CAP_ON else ("STOP (cap गाठला)" if self.s.get("cap_hit") else f"चालू {self.s.get('month_real', 0):,.0f} / {C.CAP_AMT:,.0f}")),
                            "mode": C.MODE, "version": BOT_VERSION, "halt": "YES" if self.halted() else "NO"})

    def eod(self):
        dk = now_ist().strftime("%Y-%m-%d")
        try:
            m, _ = self.mtm()
        except Exception:
            m = None
        day_real = float(self.s.get("day_real", {}).get(dk, 0))
        NT.sheet("daily", {"date": dk, "realized": r2(day_real), "open_mtm": r2(m), "month_real": r2(self.s.get("month_real", 0)),
                           "position": "FLAT" if not self.s.get("position") else self.s["position"]["side"], "cap_hit": bool(self.s.get("cap_hit"))})
        NT.tg(f"📊 EOD {dk} | आजचा realized ₹{day_real:,.0f} | Open MTM ₹{(m or 0):,.0f} | महिना ₹{self.s.get('month_real', 0):,.0f}")
        pos, opts = self.s.get("position"), ""                               # 🆕 ST-SF2.0 — SFL EOD नोंद
        if pos:
            sp = (self.last_tick or (None, None))[1] or (self.last_eval or {}).get("spot")
            opts = f"{self.open_pts(pos, sp):+.2f}" if sp else ""
        NT.tg(study_line())                                                  # 🆕 ST-SF2.1
        NT.tg(f"SFL|{dk}|EOD|{'FLAT' if not pos else ('BUY' if pos['side'] == 'LONG' else 'SELL') + ' T-' + str(pos['trade_no'])}|"
              f"{opts}|{float(self.s.get('month_real', 0)):.0f}")

    def reconcile(self):
        if C.MODE != "LIVE":
            return
        try:
            book = {p.get("tsym"): int(float(p.get("netqty", 0) or 0)) for p in self.api.positions() if p.get("exch") == "NFO"}
        except Exception as ex:
            log.warning(f"reconcile: {ex}")
            return
        pos = self.s.get("position")
        msgs = []
        if pos:
            for l in pos["legs"]:
                if l.get("exit") is not None:
                    continue
                want = l["qty"] if l["bs"] == "B" else -l["qty"]
                have = book.get(l["tsym"], 0)
                if have != want:
                    msgs.append(f"{l['tsym']}: bot {want}, broker {have}")
        nifty_other = {k: v for k, v in book.items() if v != 0 and k and k.startswith(C.UNDERLYING) and
                       (not pos or k not in [l["tsym"] for l in pos["legs"]])}
        if nifty_other:
            msgs.append(f"इतर NIFTY positions (manual?): {nifty_other}")
        if msgs:
            NT.tg("⚠️ Reconcile फरक:\n" + "\n".join(msgs))
        else:
            log.info("reconcile OK")


    # ================================================================= 🆕 SS2.0 आपत्कालीन SL 200 + Breakeven (दर RISK_POLL_SEC सेकंदांनी)
    def arm_be(self, pos, fav):
        pos["be_armed"] = True
        pos["peak_pts"] = max(float(pos.get("peak_pts", 0.0)), float(fav))
        save_state(self.s)
        NT.tg(f"🔒 Breakeven चालू — T-{pos['trade_no']} नफा +{fav:.1f} pts झाला. आता SL = entry {self.ref_spot(pos):.2f}")

    def risk_loop(self):
        log.info(f"SL पहारा सुरू : आपत्कालीन SL {C.SL_PTS:g} pts | Breakeven {'ON +' + format(C.BE_PTS, 'g') if C.BE_ON else 'OFF'} | दर {C.RISK_POLL_SEC} सेकंद")
        while True:
            try:
                time.sleep(max(3, C.RISK_POLL_SEC))
                pos = self.s.get("position")
                if not pos or pos.get("broken") or self.halted() or not self.api.token or not self._market_open_now():
                    continue
                spot = float(self.api.quote(C.INDEX_EXCH, C.INDEX_TOKEN).get("lp"))
                if not spot or abs(spot - self.ref_spot(pos)) > 3000:        # चुकीचा tick नको
                    continue
                self.last_tick = (ts(), spot)
                with self.lock:
                    pos = self.s.get("position")                           # lock नंतर पुन्हा वाचा (मध्ये flip झाला असेल)
                    if not pos or pos.get("broken") or self.halted():
                        continue
                    pts = self.open_pts(pos, spot)
                    if pts > float(pos.get("peak_pts", 0.0)) + 5:
                        pos["peak_pts"] = pts
                        save_state(self.s)
                    if C.BE_ON and not pos.get("be_armed") and pts >= C.BE_PTS:
                        self.arm_be(pos, pts)
                    reason = code = None
                    if pts <= -C.SL_PTS:
                        reason, code = f"आपत्कालीन SL {C.SL_PTS:g} pts", "SL"
                    elif pos.get("be_armed") and pts <= 0:
                        reason, code = "Breakeven (SL = entry)", "BE"
                    if not reason:
                        continue
                    log.info(f"{reason} लागला : spot {spot:.2f} | ref {self.ref_spot(pos):.2f} | {pts:+.2f} pts")
                    if self.close_position(reason, spot, code):
                        self.check_cap()
                        NT.tg(f"{'🛑' if code == 'SL' else '🔒'} {reason} लागला ({pts:+.1f} pts, spot {spot:.2f})\n"
                              f"आता position FLAT — त्याच दिशेने परत entry नाही, पुढच्या Supertrend flip ची वाट.")
                        le = self.last_eval
                        if le:
                            self.push_status(le["dir"], le["line"], spot)
            except Exception as ex:
                log.warning(f"risk_loop: {ex}")
                time.sleep(15)

    # ================================================================= 🆕 SS1.3 TELEGRAM COMMANDS
    HELP_TEXT = ("🤖 Super Synthetic bot — commands\n"
                 "/status — आत्ताची स्थिती (trend, position, MTM, पुढची तपासणी)\n"
                 "/pnl — आजचा, या महिन्याचा आणि एकूण नफा\n"
                 "/trades — शेवटचे 5 trades\n"
                 "/log — bot चे शेवटचे 8 संदेश\n"
                 "/pause — नवीन entry बंद (चालू trade चा exit flip / SL / Breakeven / book वर होत राहील)\n"
                 "/resume — नवीन entry पुन्हा सुरू\n"
                 "/exit — चालू position आत्ता बंद (नंतर /exit YES ने खात्री)\n"
                 "/enter — flat असताना चालू trend नुसार आत्ता entry (नंतर /enter YES)\n"
                 "/sflcost — शेवटच्या 20 trades चा खर्च (cost pts) + निर्णय\n"
                 "/sts2p — ST-S2 PAPER bot ची चालू position + एकूण हिशोब\n"
                 "/help — ही यादी")

    def tg_reply(self, text):
        try:
            requests.post(f"https://api.telegram.org/bot{C.TG_TOKEN}/sendMessage",
                          data={"chat_id": C.TG_CHAT, "text": text[:4000]}, timeout=15)
        except Exception as ex:
            log.warning(f"tg_reply: {ex}")

    def tg_poll_loop(self):
        url = f"https://api.telegram.org/bot{C.TG_TOKEN}/getUpdates"
        offset = None
        try:   # restart आधीचे जुने संदेश वगळा
            j = requests.get(url, params={"offset": -1, "timeout": 0}, timeout=20).json()
            if j.get("result"):
                offset = j["result"][-1]["update_id"] + 1
        except Exception:
            pass
        log.info("Telegram commands ऐकणे सुरू")
        while True:
            try:
                params = {"timeout": 25}
                if offset is not None:
                    params["offset"] = offset
                j = requests.get(url, params=params, timeout=40).json()
                for u in j.get("result", []):
                    offset = u["update_id"] + 1
                    m = u.get("message") or u.get("edited_message") or {}
                    if str(m.get("chat", {}).get("id")) != str(C.TG_CHAT):
                        continue                                   # फक्त नितीनचे संदेश
                    if time.time() - int(m.get("date", 0)) > 300:
                        continue                                   # 5 मिनिटांपेक्षा जुने नको
                    txt = (m.get("text") or "").strip()
                    if txt.startswith("/"):
                        try:
                            self.tg_reply(self.handle_cmd(txt))
                        except Exception as ex:
                            log.error("cmd error: " + traceback.format_exc())
                            self.tg_reply(f"⚠️ command error: {str(ex)[:300]}")
            except Exception as ex:
                log.warning(f"tg poll: {ex}")
                time.sleep(10)

    def _market_open_now(self):
        n = now_ist()
        return self.is_trading_day(n.date()) and (9, 15) <= (n.hour, n.minute) < (15, 30)

    def _closed_trades(self):
        try:
            with open(TRADES_CSV, encoding="utf-8") as f:
                return list(csv.DictReader(f))
        except Exception:
            return []

    def handle_cmd(self, txt):
        parts = txt.split()
        cmd = parts[0].lower().split("@")[0]
        arg = " ".join(parts[1:]).upper()
        log.info(f"TG command: {txt}")
        if cmd in ("/help", "/start"):
            return self.HELP_TEXT
        if cmd == "/status":
            return self.status_text()
        if cmd == "/sflcost":                     # 🆕 ST-SF2.1
            cs = cost_rows()[-20:]
            if not cs:
                return f"{COST_FROM} पासून अजून बंद trade नाही."
            out = [f"🧾 खर्च अभ्यास (शेवटचे {len(cs)}, {COST_FROM} पासून) — cost = spot pts − synthetic pts + charges pts"]
            for c in cs:
                out.append(f"#{c['n']} {c['date'][5:]} {c['side']} | spot {c['spot_pts']:+.1f} syn {c['syn_pts']:+.1f} "
                           f"chg {c['charges_pts']:.1f} → cost {c['cost_pts']:+.1f} | ₹{c['pnl']:,.0f}")
            out.append(study_line())
            return "\n".join(out)
        if cmd == "/sts2p":                       # 🆕 ST-SF2.1 — paper bot चा data फक्त वाचतो
            return sts2p_text(self)
        if cmd == "/pnl":
            return self.pnl_text()
        if cmd == "/trades":
            rows = self._closed_trades()[-5:]
            if not rows:
                return "अजून एकही trade बंद झालेली नाही."
            out = ["🧾 शेवटचे trades (नवीन वर)"]
            for r in reversed(rows):
                out.append(f"T-{r['trade_no']} {r['side']}\n  {r['entry_time'][5:16]} → {r['exit_time'][5:16]} | pts {r['spot_points']} | Net ₹{float(r['net'] or 0):,.0f} | {r['exit_reason']}")
            return "\n".join(out)
        if cmd == "/log":
            try:
                with open(os.path.join(LOGS, "bot.log"), encoding="utf-8") as f:
                    lines = f.read().splitlines()[-8:]
                return "📋 शेवटचे log\n" + "\n".join(l[11:19] + " " + l.split("| ", 2)[-1][:150] for l in lines)
            except Exception as ex:
                return f"log वाचता आला नाही: {ex}"
        if cmd == "/pause":
            with open(PAUSE_FILE, "w") as f:
                f.write(ts())
            return "⏸ PAUSE : आता नवीन entry घेतली जाणार नाही.\nचालू trade असेल तर तिचा exit flip वर नेहमीसारखा होईल.\nपुन्हा सुरू करायला /resume"
        if cmd == "/resume":
            if os.path.exists(PAUSE_FILE):
                os.remove(PAUSE_FILE)
            return "▶️ RESUME : नवीन entries पुन्हा सुरू. (पुढच्या flip वर entry)"
        if cmd == "/enter":       # 🆕 SS1.4 — चुकलेला flip / चालू trend मध्ये लगेच entry
            if self.s.get("position"):
                return "आधीच position चालू आहे — /enter लागू नाही."
            if arg != "YES":
                self.enter_confirm_until = time.time() + 60
                le = self.last_eval
                tr = ("UP 🟢 → BUY (Long Syn)" if le["dir"] == 1 else "DOWN 🔴 → SELL (Short Syn)") if le else "शेवटच्या candle नुसार"
                return (f"⚠️ आत्ताच्या trend नुसार entry घ्यायची? ({tr})\n"
                        "खात्री असेल तर 60 सेकंदात पाठवा :  /enter YES")
            if time.time() > getattr(self, "enter_confirm_until", 0):
                return "वेळ संपली. आधी /enter पाठवा, मग 60 सेकंदात /enter YES."
            if not self._market_open_now():
                return "❌ आत्ता market बंद आहे — entry फक्त 9:15 ते 15:30."
            if self.paused():
                return "⏸ Bot PAUSE आहे — आधी /resume."
            self.enter_confirm_until = 0
            with self.lock:
                if not self.api.token:
                    self.api.login()
                self.sc.load()
                bars = self.candles()
                d = supertrend(bars)[0][-1]
                self.s["last_dir"] = -d            # flip असल्यासारखे -> नेहमीच्या नियमाने entry
                save_state(self.s)
                self._evaluate("bar")
            return "✅ झाले — वरचा ENTRY संदेश पहा." if self.s.get("position") else "⚠️ Entry झाली नाही — वरचे संदेश / /log पहा."
        if cmd == "/exit":
            pos = self.s.get("position")
            if not pos:
                return "चालू position नाही — काही बंद करायचे नाही."
            if arg != "YES":
                self.exit_confirm_until = time.time() + 60
                return (f"⚠️ T-{pos['trade_no']} {pos['side']} ({pos['expiry']} {pos['strike']}) आत्ता बंद करायची?\n"
                        "खात्री असेल तर 60 सेकंदात पाठवा :  /exit YES\n"
                        "(टीप : exit नंतर पुढच्या flip ला नवीन entry होईल. ती नको असेल तर आधी /pause)")
            if time.time() > self.exit_confirm_until:
                return "वेळ संपली. आधी /exit पाठवा, मग 60 सेकंदात /exit YES."
            if not self._market_open_now():
                return "❌ आत्ता market बंद आहे — exit फक्त 9:15 ते 15:30 (trading दिवशी) होऊ शकतो."
            self.exit_confirm_until = 0
            with self.lock:
                if not self.api.token:
                    self.api.login()
                self.sc.load()
                try:
                    spot = float(self.api.quote(C.INDEX_EXCH, C.INDEX_TOKEN).get("lp"))
                except Exception:
                    spot = self.last_spot or 0.0
                ok = self.close_position("MANUAL EXIT (Telegram)", spot, "MANUAL")
            return "✅ Position बंद केली (तपशील वरच्या EXIT संदेशात)." if ok else "❌ Exit पूर्ण झाला नाही — HALT संदेश पहा आणि Flattrade app मध्ये positions तपासा."
        return "हा command माहित नाही. /help पाठवा."

    def status_text(self):
        pos = self.s.get("position")
        le = self.last_eval
        if le:
            trend = f"{'UP 🟢' if le['dir'] == 1 else 'DOWN 🔴'} | ST {le['line']:.2f} | Spot {le['spot']:.2f}" if le["line"] else "-"
            last = f"{le['bar']} candle (तपासले {le['time'][11:16]})"
        else:
            ld = self.s.get("last_dir")
            trend = "-" if ld is None else ("UP 🟢" if ld == 1 else "DOWN 🔴") + " (restart आधीचा)"
            last = "restart नंतर अजून तपासणी नाही"
        if pos:
            p = f"{'BUY (Long Syn)' if pos['side'] == 'LONG' else 'SELL (Short Syn)'} T-{pos['trade_no']} | {pos['expiry']} {pos['strike']} | Entry spot {pos['spot_entry']:.2f}"
            p += self.levels_text(pos)                                        # 🆕 SS1.6
            if self.last_tick:
                p += f"\n📡 शेवटचा spot {self.last_tick[1]:.2f} ({self.last_tick[0][11:19]}) = {self.open_pts(pos, self.last_tick[1]):+.1f} pts"
            mt = "- (login नंतर / market वेळेत दिसेल)"
            if self.api.token:
                try:
                    m, l2 = self.mtm()
                    mt = f"₹{m:,.0f} | " + ", ".join(f"{k[-9:]} {v:.2f}" for k, v in l2.items())
                except Exception:
                    pass
        else:
            p, mt = "FLAT (flip ची वाट)", "-"
        dk = now_ist().strftime("%Y-%m-%d")
        nxt = "-"
        if self.next_event:
            nxt = self.next_event[0].strftime("%d-%b %H:%M:%S") + " (" + self.next_event[1] + ")"
        f = self.flt
        if not C.FILTER_ON:
            ft = "OFF"
        elif f and f.get("ok"):
            ft = f"{f['cdate']} close {f['close']:,.2f} vs EMA{C.FILTER_LEN} {f['ema']:,.2f} → फक्त {f['allow']}"
        elif f:
            ft = f"⚠️ data नाही ({f.get('src')}) — entries बंद"
        else:
            ft = "8:50 login नंतर मोजेल"
        return (f"📍 {C.STRATEGY_NAME} {BOT_VERSION} | {C.MODE} | Lots {C.LOT_MODE} {C.LOTS if C.LOT_MODE == 'FIXED' else ''} | {'⏸ PAUSE' if self.paused() else '▶️ चालू'}\n"
                f"📏 Filter : {ft}\n"
                f"🕒 शेवटची तपासणी : {last}\n"
                f"🚦 Trend : {trend}\n"
                f"📌 Position : {p}\n"
                f"💹 Open MTM : {mt}\n"
                f"📅 आजचा realized ₹{float(self.s.get('day_real', {}).get(dk, 0)):,.0f} | महिना ₹{float(self.s.get('month_real', 0)):,.0f}\n"
                f"⏭ पुढचे काम : {nxt}\n"
                f"🛑 HALT : {'होय — ' + open(HALT_FILE, encoding='utf-8').read()[:100] if self.halted() else 'नाही'}")

    def pnl_text(self):
        rows = self._closed_trades()
        n = now_ist()
        tot = sum(float(r["net"] or 0) for r in rows)
        wins = sum(1 for r in rows if float(r["net"] or 0) > 0)
        mon = [r for r in rows if r["exit_time"][:7] == n.strftime("%Y-%m")]
        day = [r for r in rows if r["exit_time"][:10] == n.strftime("%Y-%m-%d")]
        chg = sum(float(r["charges"] or 0) for r in rows)
        return (f"💰 P&L (Net = charges वजा)\n"
                f"आज : ₹{sum(float(r['net'] or 0) for r in day):,.0f} ({len(day)} trades)\n"
                f"हा महिना : ₹{sum(float(r['net'] or 0) for r in mon):,.0f} ({len(mon)} trades)\n"
                f"एकूण : ₹{tot:,.0f} ({len(rows)} trades, wins {wins}" + (f", {wins * 100 / len(rows):.0f}%" if rows else "") + ")\n"
                f"एकूण charges : ₹{chg:,.0f}\n"
                f"(चालू trade चा MTM /status मध्ये)")

    # ---------- schedule ----------
    def schedule(self, d):
        base = datetime(d.year, d.month, d.day, tzinfo=IST)
        ev = [(base.replace(hour=C.LOGIN_TIME[0], minute=C.LOGIN_TIME[1]), "login")]
        t = base.replace(hour=9, minute=30)
        while t <= base.replace(hour=15, minute=15):
            ev.append((t + timedelta(seconds=C.EVAL_DELAY_SEC), "bar"))
            t += timedelta(minutes=15)
        ev.append((base.replace(hour=C.LAST_CHECK[0], minute=C.LAST_CHECK[1]), "last"))
        ev.append((base.replace(hour=C.EOD_TIME[0], minute=C.EOD_TIME[1]), "eod"))
        return ev

    def is_trading_day(self, d):
        if d.weekday() >= 5:
            return False
        if self.s.get("holiday") == str(d):
            return False
        try:
            with open(HOLIDAY_FILE, encoding="utf-8") as f:
                hol = {l.strip()[:10] for l in f if l.strip() and not l.startswith("#")}
            return str(d) not in hol
        except Exception:
            return True

    def safe_filter(self, force=False):
        if not C.FILTER_ON:
            return
        try:
            self.filter_info(force=force)
        except Exception as ex:
            log.warning(f"filter: {ex}")

    def run(self):
        log.info(f"===== {C.STRATEGY_NAME} {BOT_VERSION} start | MODE {C.MODE} =====")
        NT.tg(f"▶️ {C.STRATEGY_NAME} {BOT_VERSION} bot चालू | MODE {C.MODE} | Lots {C.LOT_MODE} {C.LOTS if C.LOT_MODE == 'FIXED' else ''} (कमाल {C.LOTS_MAX})\n"
              f"⭐ ST {C.ST_PERIOD}/{C.ST_MULT:g}/{C.ST_SOURCE} | EMA{C.FILTER_LEN} filter {'✅' if C.FILTER_ON else '❌'} | MONTHLY expiry\n"
              f"⭐ SL {C.SL_PTS:g} pts | Breakeven +{C.BE_PTS:g} {'✅' if C.BE_ON else '❌'} | "
              f"{C.BOOK_TIME[0]}:{C.BOOK_TIME[1]:02d} book ≥{C.BOOK_PTS:g} {'✅' if C.BOOK_ON else '❌'} | Target नाही")
        if not self.s.get("sf2_announced"):                                    # 🆕 ST-SF2.0 — एकदाच
            NT.tg(f"ST-SF2.0 सुरू · ST {C.ST_PERIOD},{C.ST_MULT:g} {C.ST_SOURCE} · EMA{C.FILTER_LEN} filter · SL{C.SL_PTS:g} · "
                  f"BE{C.BE_PTS:g} · BK{C.BOOK_PTS:g} · {C.LOTS if C.LOT_MODE == 'FIXED' else 'AUTO'} lot")
            self.s["sf2_announced"] = ts()
            save_state(self.s)
        NT.flush_pending()
        if C.TG_TOKEN and C.TG_CHAT:
            threading.Thread(target=self.tg_poll_loop, daemon=True).start()   # 🆕 SS1.3 — Telegram commands
        threading.Thread(target=self.risk_loop, daemon=True).start()          # 🆕 SS1.6 — Fixed SL / Target
        done = set()
        logged_in_day = None
        while True:
            try:
                now = now_ist()
                d = now.date()
                if not self.is_trading_day(d):
                    nxt = datetime(d.year, d.month, d.day, tzinfo=IST) + timedelta(days=1, hours=C.LOGIN_TIME[0], minutes=C.LOGIN_TIME[1])
                    time.sleep(min(1800, max(30, (nxt - now).total_seconds())))
                    continue
                # mid-day start : आधी login
                if logged_in_day != d and now.time() > datetime.strptime("08:30", "%H:%M").time() and now.hour < 16:
                    self.api.login()
                    self.sc.load()
                    self.reconcile()
                    self.safe_filter()
                    logged_in_day = d
                pending = [(t, k) for t, k in self.schedule(d) if (str(d), k, t.strftime("%H:%M")) not in done]
                due = [(t, k) for t, k in pending if t <= now]
                if due:
                    kinds = [k for _, k in due]
                    for tt, kk in due:            # मागे राहिलेली events एकदाच — फक्त ताजी evaluation
                        done.add((str(d), kk, tt.strftime("%H:%M")))
                    if "login" in kinds and len(due) == 1:
                        self.api.login(force=True)
                        self.sc.load(force=True)
                        self.reconcile()
                        self.safe_filter()                 # 🆕 ST-SF2.0 — 8:30 ला मोजला असेल तर पुन्हा नाही (दुहेरी संदेश नको)
                        logged_in_day = d
                    evs = [k for k in kinds if k in ("bar", "last")]
                    if evs and (now.hour, now.minute) <= (15, 29) and self.is_trading_day(d):
                        self.evaluate(evs[-1])
                    if "eod" in kinds and self.is_trading_day(d):
                        self.eod()
                    NT.flush_pending()
                    continue
                if not pending:
                    nxt = datetime(d.year, d.month, d.day, tzinfo=IST) + timedelta(days=1, hours=C.LOGIN_TIME[0], minutes=C.LOGIN_TIME[1])
                    time.sleep(min(1800, max(30, (nxt - now).total_seconds())))
                    done = {x for x in done if x[0] == str(d)}
                    continue
                self.next_event = pending[0]
                wait = (pending[0][0] - now).total_seconds()
                time.sleep(max(1, min(wait, 60)))
            except KeyboardInterrupt:
                log.info("थांबवले (Ctrl+C)")
                break
            except Exception as ex:
                log.error("LOOP ERROR: " + str(ex) + "\n" + traceback.format_exc())
                NT.tg(f"⚠️ Bot error: {str(ex)[:300]}")
                NT.sheet("log", {"time": ts(), "level": "ERROR", "msg": str(ex)[:500]})
                time.sleep(20)


# ================================================================= CLI tools
def cmd_check():
    b = Bot()
    b.api.login()
    lim = b.api.limits()
    print(f"\n✅ Login OK | host {b.api.host}\nCash/Margin: {lim.get('cash')} | used {lim.get('marginused')}")
    b.sc.load(force=True)
    today = now_ist().date()
    exp = b.sc.pick_expiry(today)
    bars = b.candles()
    dirs, lines = supertrend(bars)
    print(f"\nSupertrend {C.ST_METHOD} {C.ST_PERIOD},{C.ST_MULT} src {C.ST_SOURCE} | {len(bars)} candles\n")
    print(" Candle (IST)          Close       ST line     Trend")
    for i in range(max(0, len(bars) - 14), len(bars)):
        mark = "  <-- FLIP" if i > 0 and dirs[i] != dirs[i - 1] else ""
        print(f" {bars[i]['t']:%d-%b %H:%M}     {bars[i]['c']:>10.2f}  {lines[i] or 0:>10.2f}   {'UP  🟢' if dirs[i] == 1 else 'DOWN 🔴'}{mark}")
    spot = bars[-1]["c"]
    atm = int(round(spot / C.STRIKE_STEP) * C.STRIKE_STEP)
    ce, pe = b.sc.get(exp, atm, "CE"), b.sc.get(exp, atm, "PE")
    print(f"\nExpiry ({C.EXPIRY_PICK}): {exp} | ATM {atm}")
    f = b.filter_info(force=True)
    print(f"EMA{C.FILTER_LEN} filter : {json.dumps(f, ensure_ascii=False, default=str)}")
    try:
        print(f"Lots ({C.LOT_MODE}) : {b.calc_lots(spot, (ce or {}).get('lot') or 65)} | broker भांडवल ₹{b.broker_capital():,.0f}")
    except Exception as ex:
        print(f"Lots : {ex}")
    for nm, inst in (("CE", ce), ("PE", pe)):
        if inst:
            lp, _ = b.ltp(inst["token"])
            print(f"  {nm}: {inst['tsym']} token {inst['token']} lot {inst['lot']} LTP {lp}")
        else:
            print(f"  {nm}: सापडला नाही!")
    print(f"\nFIXED Qty = {C.LOTS} lot x {C.LOT_SIZE or (ce or {}).get('lot')} | MODE {C.MODE} | State: {json.dumps(b.s, ensure_ascii=False, default=str)[:300]}")
    print("\n👉 वरचे Close / Trend TradingView 15m chart वरच्या Supertrend शी जुळवून पहा.\n")


def cmd_dryrun():
    """🆕 ST-SF2.0 — ST(14,3,hlc3) रंग + आदला close vs EMA100 Telegram वर (order नाही) — TradingView शी जुळवा"""
    b = Bot()
    b.api.login()
    bars = b.candles()
    dirs, lines = supertrend(bars)
    f = b.filter_info(force=True)
    bar, nw = bars[-1], now_ist()
    msg = (f"🧪 DRY RUN {BOT_VERSION} | शेवटची 15m candle {bar['t']:%d-%b %H:%M} close {bar['c']:.2f}\n"
           f"Supertrend {C.ST_PERIOD},{C.ST_MULT:g} {C.ST_SOURCE} : {'हिरवा UP 🟢' if dirs[-1] == 1 else 'लाल DOWN 🔴'} | line {(lines[-1] or 0):.2f}\n"
           f"आदला close ({f.get('cdate')}) {(f.get('close') or 0):.2f} vs EMA{C.FILTER_LEN} {(f.get('ema') or 0):.2f} → फक्त {f.get('allow')}\n"
           f"SFL|{nw:%Y-%m-%d}|{nw:%H:%M}|DRY|{'UP' if dirs[-1] == 1 else 'DOWN'}|{(lines[-1] or 0):.2f}|{(f.get('close') or 0):.2f}|{(f.get('ema') or 0):.2f}")
    print(msg)
    NT.tg(msg)
    time.sleep(6)


def cmd_sheet_test():
    NT.sheet("log", {"time": ts(), "level": "TEST", "msg": "AWS bot कडून test संदेश ✅"})
    NT.tg("✅ Telegram test — Super Synthetic bot")
    time.sleep(8)
    print("Sheet च्या 📋 LOG tab मध्ये TEST ओळ आणि Telegram संदेश आला का ते पहा.")


def cmd_resync():
    if not os.path.exists(TRADES_CSV):
        print("trades.csv नाही")
        return
    with open(TRADES_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        NT.sheet("trade_close", r)
    time.sleep(5 + len(rows))
    print(f"{len(rows)} trades पुन्हा पाठवले")


def cmd_exit_now():
    b = Bot()
    if not b.s.get("position"):
        print("चालू position नाही.")
        return
    if input("चालू position आत्ता बंद करायची? (YES टाइप करा): ").strip() != "YES":
        return
    b.api.login()
    b.sc.load()
    bars = b.candles(include_forming=True)
    b.close_position("MANUAL EXIT (--exit-now)", bars[-1]["c"] if bars else 0, "MANUAL")
    time.sleep(6)


def main():
    ap = argparse.ArgumentParser(description="Super Synthetic Flattrade bot")
    ap.add_argument("--check", action="store_true", help="login + candles + supertrend + ATM symbols (order नाही)")
    ap.add_argument("--manual-login", action="store_true")
    ap.add_argument("--sheet-test", action="store_true")
    ap.add_argument("--dryrun", action="store_true", help="ST रंग + EMA100 filter Telegram वर (order नाही)")
    ap.add_argument("--resync-sheet", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--clear-halt", action="store_true")
    ap.add_argument("--exit-now", action="store_true")
    a = ap.parse_args()
    if a.check:
        cmd_check()
    elif a.manual_login:
        manual_login()
    elif a.sheet_test:
        cmd_sheet_test()
    elif a.dryrun:
        cmd_dryrun()
    elif a.resync_sheet:
        cmd_resync()
    elif a.status:
        print(json.dumps(load_state(), indent=2, ensure_ascii=False, default=str))
        print("HALT:", open(HALT_FILE).read() if os.path.exists(HALT_FILE) else "नाही")
    elif a.clear_halt:
        if os.path.exists(HALT_FILE):
            os.remove(HALT_FILE)
        s = load_state()
        if s.get("position") and s["position"].get("broken"):
            s["position"] = None
            save_state(s)
        print("✅ HALT काढला. bot restart करा : sudo systemctl restart supersynth")
    elif a.exit_now:
        cmd_exit_now()
    else:
        Bot().run()


if __name__ == "__main__":
    main()
