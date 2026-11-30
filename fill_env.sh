#!/bin/bash
cd "$(dirname "$0")"
ask() {
  local v
  read -r -p "$2 : " v
  v="$(printf '%s' "$v" | tr -d '\r' | sed 's/^ *//;s/ *$//')"
  if [ -n "$v" ]; then
    KEY="$1" VAL="$v" ./venv/bin/python - <<'PY'
import os
k, v = os.environ["KEY"], os.environ["VAL"]
if "'" not in v:
    v = "'" + v + "'"
p = ".env"
L = open(p, encoding="utf-8").read().splitlines()
hit = False
for i, l in enumerate(L):
    if l.startswith(k + "="):
        L[i] = k + "=" + v
        hit = True
if not hit:
    L.append(k + "=" + v)
open(p, "w", encoding="utf-8").write("\n".join(L) + "\n")
PY
    echo "   ✅ $1 भरले"
  else
    echo "   ⏭  $1 रिकामे ठेवले"
  fi
}
echo ""
echo "===== .env भरणे : प्रत्येक प्रश्नाला value paste करा (Right click -> Paste) आणि Enter ====="
ask FT_USER_ID       "1) Flattrade Client ID"
ask FT_PASSWORD      "2) Flattrade Password"
ask FT_TOTP_SECRET   "3) TOTP ची लांब Key (6 आकडी code नाही)"
ask FT_API_KEY       "4) Flattrade API Key"
ask FT_API_SECRET    "5) Flattrade API Secret"
ask SHEET_WEBAPP_URL "6) Sheet Web App URL (शेवटी /exec)"
ask SHEET_SECRET_KEY "7) Sheet SECRET_KEY (SS-...)"
ask TG_BOT_TOKEN     "8) Telegram Bot Token (नसेल तर फक्त Enter)"
ask TG_CHAT_ID       "9) Telegram Chat ID (नसेल तर फक्त Enter)"
chmod 600 .env
echo ""
echo "===== तपासणी (गुप्त भाग लपवलेला) ====="
./venv/bin/python - <<'PY'
from dotenv import dotenv_values
d = dotenv_values(".env")
for k in ["FT_USER_ID","FT_PASSWORD","FT_TOTP_SECRET","FT_API_KEY","FT_API_SECRET","SHEET_WEBAPP_URL","SHEET_SECRET_KEY","TG_BOT_TOKEN","TG_CHAT_ID","MODE","LOTS","CAP_ON"]:
    v = (d.get(k) or "").strip()
    bad = (not v) or any(x in v for x in ["XXXX","तुमचा","मधली","मधला","FT000000"])
    if k in ("MODE","LOTS","CAP_ON"):
        show = v
    elif k == "SHEET_WEBAPP_URL":
        show = (v[:30] + "..." + v[-6:]) if v else ""
    else:
        show = (v[:2] + "*" * max(0, len(v) - 2)) if v else ""
    mark = "⚠️ रिकामे/चुकीचे" if bad and not k.startswith("TG_") else ("— (रिकामे, ठीक)" if not v else "✅")
    print(f"{k:18} {show:40} {mark}  (लांबी {len(v)})")
PY
