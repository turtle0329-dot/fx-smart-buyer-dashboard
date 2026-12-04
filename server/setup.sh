#!/usr/bin/env bash
# 오라클·구글 클라우드 등 우분투 서버에 실시간 환율 서비스 설치 (한 번 실행, 다시 실행해도 안전)
#   curl -fsSL https://raw.githubusercontent.com/turtle0329-dot/fx-smart-buyer-dashboard/main/server/setup.sh | bash
set -euo pipefail

REPO=https://github.com/turtle0329-dot/fx-smart-buyer-dashboard
APP=/opt/fx-dashboard
ENVF=/etc/fx-live.env

echo "==> 메모리 보강 (1GB 서버용 스왑 2GB)"
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 2000000 ] && ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> 패키지 설치"
export DEBIAN_FRONTEND=noninteractive
echo iptables-persistent iptables-persistent/autosave_v4 boolean true | sudo debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean true | sudo debconf-set-selections
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git python3-venv curl debian-keyring debian-archive-keyring apt-transport-https iptables-persistent >/dev/null
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy >/dev/null
fi

echo "==> 코드 받기"
if [ -d "$APP/.git" ]; then sudo git -C "$APP" pull -q; else sudo git clone -q --depth 1 "$REPO" "$APP"; fi
sudo python3 -m venv "$APP/.venv"
sudo "$APP/.venv/bin/pip" install -q requests pyyaml feedparser anthropic
sudo mkdir -p /var/lib/fx-live
# 오늘 기록을 이어받기 (GitHub에 쌓인 10분 기록으로 시작)
[ -f /var/lib/fx-live/fx.json ] || sudo cp "$APP/docs/data/fx.json" /var/lib/fx-live/fx.json
# 환전 계획 예산 설정 (원금·출발일). 이미 있으면 그대로 둠
[ -f /var/lib/fx-live/config.yaml ] || sudo cp "$APP/config.example.yaml" /var/lib/fx-live/config.yaml

echo "==> 설정 파일 ($ENVF)"
if [ ! -f "$ENVF" ]; then
  sudo tee "$ENVF" >/dev/null <<'CONF'
# 텔레그램 최저가 알림 (비워두면 알림 없이 동작). 수정 후: sudo systemctl restart fx-live
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
# 뉴스 분석용 Claude API 키 (비워두면 과거 환율 위치만으로 판단)
ANTHROPIC_API_KEY=
FX_POLL_SEC=15
FX_DATA=/var/lib/fx-live/fx.json
CONF
  sudo chmod 600 "$ENVF"
fi
# 환전 계획 기능 설정 (예전 설치에도 없는 항목만 추가)
grep -q '^FX_CONFIG=' "$ENVF" || echo 'FX_CONFIG=/var/lib/fx-live/config.yaml' | sudo tee -a "$ENVF" >/dev/null
grep -q '^FX_STATE_DIR=' "$ENVF" || echo 'FX_STATE_DIR=/var/lib/fx-live' | sudo tee -a "$ENVF" >/dev/null
grep -q '^ANTHROPIC_API_KEY=' "$ENVF" || echo 'ANTHROPIC_API_KEY=' | sudo tee -a "$ENVF" >/dev/null
# 오늘의 브리핑용 구글 Gemini 무료 API 키 (비워두면 자동 문장)
grep -q '^GEMINI_API_KEY=' "$ENVF" || echo 'GEMINI_API_KEY=' | sudo tee -a "$ENVF" >/dev/null
grep -q '^FX_PASSWORD=' "$ENVF" || echo "FX_PASSWORD=$(openssl rand -base64 12 | tr -d '/+=' | cut -c1-12)" | sudo tee -a "$ENVF" >/dev/null

echo "==> 서비스 등록"
sudo tee /etc/systemd/system/fx-live.service >/dev/null <<UNIT
[Unit]
Description=fx-live realtime FX relay
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$APP
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/python -m server.live_server
Restart=always
RestartSec=5
User=nobody
Group=nogroup
StateDirectory=fx-live

[Install]
WantedBy=multi-user.target
UNIT
sudo chown -R nobody:nogroup /var/lib/fx-live
sudo chmod 700 /var/lib/fx-live   # 원금·기록 파일은 서비스 계정만 읽기
sudo systemctl daemon-reload
sudo systemctl enable --now fx-live
sudo systemctl restart fx-live

echo "==> HTTPS (Caddy + sslip.io 무료 주소)"
IP=$(curl -fsS https://api.ipify.org || curl -fsS https://ifconfig.me)
HOST="${IP//./-}.sslip.io"
# 텔레그램 '토스 열기' 버튼용 공개 주소
grep -q '^FX_PUBLIC_URL=' "$ENVF" || echo "FX_PUBLIC_URL=https://$HOST" | sudo tee -a "$ENVF" >/dev/null
sudo tee /etc/caddy/Caddyfile >/dev/null <<CADDY
$HOST {
    encode gzip
    header Strict-Transport-Security "max-age=31536000"
    reverse_proxy 127.0.0.1:8787
}
CADDY
sudo systemctl restart caddy

echo "==> 방화벽 80/443 열기 (오라클 우분투 이미지 기본 차단 대응, 구글은 VM 생성 때 HTTP/HTTPS 허용 체크)"
for p in 80 443; do
  sudo iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp --dport $p -j ACCEPT
done
sudo netfilter-persistent save >/dev/null 2>&1 || true

sleep 20
echo
echo "================================================"
curl -fsS "http://127.0.0.1:8787/health" && echo
echo "웹페이지:    https://$HOST"
echo "내 환전 계획: https://$HOST/plan   (로그인 비밀번호: $(sudo grep '^FX_PASSWORD=' "$ENVF" | cut -d= -f2))"
echo "데이터 확인: https://$HOST/rates"
echo "이 주소를 Claude에게 알려주세요. (인증서 발급에 1~2분 걸릴 수 있음)"
echo "텔레그램·Gemini 키: sudo nano $ENVF  →  sudo systemctl restart fx-live"
echo "원금·출발일:      sudo nano /var/lib/fx-live/config.yaml  →  sudo systemctl restart fx-live"
echo "================================================"
