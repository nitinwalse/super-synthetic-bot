#!/bin/bash
# Super Synthetic bot — EC2 (Ubuntu) एकदाच setup
set -e
cd /home/ubuntu/super-synthetic-bot
echo "▶ 1/5 packages..."
sudo apt-get update -y >/dev/null
sudo apt-get install -y python3-venv python3-pip >/dev/null
echo "▶ 2/5 वेळ : server ची वेळ बदलत नाही (Dhan bot सुरक्षित). हा bot स्वतः IST वापरतो."
echo "▶ 3/5 Python venv + libraries..."
python3 -m venv venv
./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt
echo "▶ 4/5 .env..."
if [ ! -f .env ]; then cp env.example .env; echo "   .env बनवली — आता  nano .env  ने भरा"; fi
chmod 600 .env
mkdir -p data logs
echo "▶ 5/5 service..."
sudo cp supersynth.service /etc/systemd/system/supersynth.service
sudo systemctl daemon-reload
sudo systemctl enable supersynth >/dev/null
echo ""
echo "✅ Setup पूर्ण. पुढे :"
echo "   1) nano .env          (सगळे details भरा, Ctrl+O Enter, Ctrl+X)"
echo "   2) ./venv/bin/python bot.py --check"
echo "   3) ./venv/bin/python bot.py --sheet-test"
echo "   4) sudo systemctl start supersynth   आणि   tail -f logs/bot.log"
