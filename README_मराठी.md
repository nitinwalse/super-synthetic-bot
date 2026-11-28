# 🤖 SUPER SYNTHETIC BOT SS1.0 — Setup मार्गदर्शक (मराठी)

15 Min Supertrend Synthetic (Stop & Reverse) · Flattrade LIVE · AWS EC2 · Google Sheet journal · Telegram

---

## 🔐 0. आधी सुरक्षितता

- **Password, TOTP secret, API secret कधीही chat मध्ये, GitHub मध्ये किंवा कोणालाही पाठवू नका.** ते फक्त EC2 वरच्या `.env` file मध्ये तुम्ही स्वतः टाकायचे.
- `.env` file `.gitignore` मध्ये आहे, त्यामुळे ती GitHub वर जात नाही.
- Flattrade API v2 मध्ये orders फक्त तुमच्या **registered Static IP** वरूनच जातात. त्यामुळे key कुणाला मिळाली तरी दुसऱ्या IP वरून order जाणार नाही.

---

## 🧱 1. AWS EC2 + Static IP (Elastic IP)

तुमचा Dhan-Algo-Bot चा EC2 server आधीपासून आहे. हा bot **त्याच server वर** चालू शकतो (दोन्ही वेगळ्या folder मध्ये, वेगळ्या service ने चालतात).

1. AWS Console → **EC2 → Elastic IPs** → *Allocate Elastic IP address* → Allocate.
2. तो IP निवडा → *Actions → Associate Elastic IP address* → तुमचा instance निवडा → Associate.
3. हा IP (उदा. `13.233.xx.xx`) लिहून ठेवा — हाच Flattrade मध्ये Static IP म्हणून द्यायचा.
4. Instance आधीच Elastic IP वर असेल तर काही करायचे नाही.

> 💡 Elastic IP running instance ला जोडलेला असतो तोपर्यंतच free tier मध्ये येतो. Instance stop केलात तर IP चे थोडे पैसे लागतात — instance चालूच ठेवा.

---

## 🏦 2. Flattrade API key (v2) + TOTP

1. **https://pi.flattrade.in** → login → *Create API key* (Version 2).
   - **Redirect URL** : `https://127.0.0.1/` (काहीही चालेल — bot तो वापरत नाही)
   - **Static IP** : वरचा Elastic IP
   - Save → **API Key** आणि **API Secret** copy करा.
2. **TOTP** : Flattrade web → Profile / Security → TOTP enable करा. QR code खाली एक **32 अक्षरी KEY** दिसते — तीच `FT_TOTP_SECRET`. (Google Authenticator मध्ये पण तोच QR scan करा, म्हणजे तुम्हालाही code दिसेल.)

---

## 📒 3. Google Sheet (Journal)

1. नवीन Google Sheet बनवा → नाव : `Super Synthetic Journal`.
2. **Extensions → Apps Script** → `Code.gs` मधला सगळा code काढा → `apps_script/SS_Code.gs` पूर्ण paste करा → 💾 Save.
3. वरच्या dropdown मध्ये `ssSetup` निवडा → ▶ Run → Permission द्या (Advanced → Go to … → Allow).
4. Sheet मध्ये popup येईल : **SECRET_KEY** दिसेल — copy करा (⚙️ SETTINGS tab मध्ये पण आहे).
5. Apps Script → **Deploy → New deployment** → ⚙️ *Web app*
   - Execute as : **Me**
   - Who has access : **Anyone**
   - Deploy → **Web app URL** (शेवटी `/exec`) copy करा.
6. तपासणी : तो URL browser मध्ये उघडा → `{"ok":true,...}` दिसले पाहिजे.
7. पाहायचे असेल तर : 🏠 DASHBOARD वरच्या 📱 Panel मध्ये **🧪 Demo data टाका** ✓ करा → MONTHLY / YEARLY / HEATMAP / EQUITY कसे दिसतात ते पहा → नंतर **🧹 Demo data काढा** ✓ करा.

> Code बदलला तर : Deploy → **Manage deployments → ✏️ Edit → Version: New version** → Deploy. ("New deployment" नको — URL बदलतो.)

---

## 🐙 4. Code GitHub वर (तुमच्या ic-bot सारखे)

1. GitHub → New repository → नाव `super-synthetic-bot` → Create.
2. *Add file → Upload files* → zip मधल्या सगळ्या files (bot.py, env.example, requirements.txt, setup_ec2.sh, supersynth.service, holidays.txt, .gitignore, apps_script folder, हा README) upload → Commit.
   - `.env` कधीच upload करू नका (ती zip मध्ये नाहीच).

---

## 🖥️ 5. EC2 वर install

EC2 Instance Connect (browser terminal) उघडा आणि एक-एक command चालवा :

```bash
cd /home/ubuntu
git clone https://github.com/nitinwalse/super-synthetic-bot.git
cd super-synthetic-bot
chmod +x setup_ec2.sh
./setup_ec2.sh
nano .env
```

`nano` मध्ये सगळे details भरा (FT_USER_ID, FT_PASSWORD, FT_TOTP_SECRET, FT_API_KEY, FT_API_SECRET, SHEET_WEBAPP_URL, SHEET_SECRET_KEY, Telegram). Save : **Ctrl+O → Enter → Ctrl+X**.

### ✅ तपासणी (order जात नाही)

```bash
./venv/bin/python bot.py --check
```
हे दिसले पाहिजे :
- `✅ Login OK` + Cash / Margin
- शेवटच्या 14 candles चे Close, Supertrend line, UP 🟢 / DOWN 🔴 (FLIP असेल तर `<-- FLIP`)
- Expiry, ATM strike, CE / PE symbol, lot size, LTP

👉 हे आकडे **TradingView 15m chart वरच्या तुमच्या Pine strategy (Supertrend 10, 3, hlc3)** शी जुळवून पहा. Trend आणि flip candles एकच हव्यात.

```bash
./venv/bin/python bot.py --sheet-test
```
Sheet च्या 📋 LOG मध्ये TEST ओळ आणि Telegram वर संदेश आला पाहिजे.

### ▶️ Bot चालू करा (कायमचा, 24×7)

```bash
sudo systemctl start supersynth
tail -f logs/bot.log
```
(`tail` मधून बाहेर : Ctrl+C — bot चालूच राहतो.) Server restart झाला तरी bot आपोआप सुरू होतो.

---

## ⏰ 6. Bot रोज काय करतो (सगळे automatic)

| वेळ | काम |
|---|---|
| 08:50 | TOTP ने Flattrade login, scripmaster download, broker positions reconcile |
| 09:30:12 ते 15:15:12 (दर 15 मि.) | नुकतीच बंद झालेली 15m candle → Supertrend → flip असेल तर exit + उलट entry |
| 15:15 (expiry दिवशी) | चालू trade पुढच्या expiry मध्ये ROLL |
| 15:28 | शेवटच्या (15:15–15:30) candle चा flip तपासतो (चालू candle वर) |
| 15:35 | EOD : आजचा P&L + Open MTM → Sheet 📅 DAILY + Telegram |
| शनिवार / रविवार / सुट्टी | काही नाही (सुट्टी आपोआप ओळखतो) |

**Entry** : आधी BUY leg, मग SELL leg (margin कमी). **Exit** : आधी sold leg buy-back, मग bought leg sell.
**Orders** : Flattrade v2 मध्ये Market order चालत नाही → LIMIT = LTP ± 1%, 6 सेकंदात fill नाही झाला तर price सुधारून पुन्हा (6 वेळा).

---

## 🛟 7. रोजच्या उपयोगाच्या commands

```bash
cd /home/ubuntu/super-synthetic-bot
sudo systemctl status supersynth        # चालू आहे का
tail -n 50 logs/bot.log                  # शेवटचे log
./venv/bin/python bot.py --status        # state (position, महिन्याचा नफा, HALT)
sudo systemctl restart supersynth        # .env बदलल्यावर
sudo systemctl stop supersynth           # bot थांबवा
./venv/bin/python bot.py --exit-now      # 🚨 चालू position लगेच बंद (YES टाइप करावे लागते)
./venv/bin/python bot.py --clear-halt    # HALT दुरुस्त केल्यानंतर
./venv/bin/python bot.py --manual-login  # auto login बंद पडले तर browser login
./venv/bin/python bot.py --resync-sheet  # Sheet मध्ये trades राहिले असतील तर पुन्हा पाठवा
```

Code update (GitHub वर नवीन bot.py टाकल्यावर) :
```bash
cd /home/ubuntu/super-synthetic-bot && git pull && sudo systemctl restart supersynth
```

---

## 🛑 8. HALT म्हणजे काय

एखादा leg fill झाला आणि दुसरा नाही, किंवा exit अर्धवट झाला तर bot **स्वतः थांबतो (HALT)** आणि Telegram वर सांगतो. तेव्हा :
1. Flattrade app मध्ये positions पहा, अर्धवट leg manually बंद करा / पूर्ण करा.
2. `./venv/bin/python bot.py --clear-halt` → `sudo systemctl restart supersynth`.

---

## ⚖️ 9. Pine backtest आणि Live bot मधले फरक (माहितीसाठी)

1. **15:15 ची शेवटची candle** : Pine तिच्या close (15:30) ला trade घेतो, live मध्ये 15:30 ला market बंद असते → bot 15:28 ला चालू candle वर ठरवतो. दुसऱ्या दिवशी ती candle वेगळी बंद झाली तर 9:30 ला bot ती स्थिती दुरुस्त करतो.
2. **Cap** : Pine मध्ये cap गाठणाऱ्या trade नंतर उलट trade 1 candle साठी उघडतो आणि पुढच्या candle ला बंद होतो. Bot ती 1-candle ची trade घेतच नाही (charges वाचतात).
3. **P&L** : Pine spot points × qty मोजतो. Bot खऱ्या CE / PE fill prices वरून मोजतो (synthetic ≈ futures, पण थोडा फरक येतो).
4. **Charges** : Pine 30 / order मानतो. Bot STT 0.15% (sell), exchange, SEBI, stamp, GST अशा खऱ्या दरांनी मोजतो (Flattrade brokerage 0).
5. **Expiry roll** : Pine मध्ये expiry नाही. Bot expiry दिवशी 15:15 ला trade पुढच्या expiry मध्ये हलवतो (Sheet मध्ये `ROLL (expiry)` म्हणून दोन trades दिसतात).
