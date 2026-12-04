#!/usr/bin/env bash
# 서버를 최신 코드로 업데이트 (설정·기록은 그대로)
#   curl -fsSL https://raw.githubusercontent.com/turtle0329-dot/fx-smart-buyer-dashboard/main/server/update.sh | bash
set -euo pipefail
APP=/opt/fx-dashboard
sudo git -C "$APP" pull -q
sudo "$APP/.venv/bin/pip" install -q requests pyyaml feedparser anthropic cryptography
# 예전 설치에 없는 설정 추가 (토스 열기 버튼용 공개 주소)
if ! sudo grep -q '^FX_PUBLIC_URL=' /etc/fx-live.env; then
  IP=$(curl -fsS https://api.ipify.org || curl -fsS https://ifconfig.me)
  echo "FX_PUBLIC_URL=https://${IP//./-}.sslip.io" | sudo tee -a /etc/fx-live.env >/dev/null
fi
sudo systemctl restart fx-live
sleep 5
if systemctl is-active --quiet fx-live; then
  echo "✅ 업데이트 완료: $(sudo git -C "$APP" log -1 --format="%h %s" 2>/dev/null)"
else
  echo "❌ 서비스가 시작되지 않았어요. 아래 내용을 Claude에게 보내주세요:"
  sudo journalctl -u fx-live -n 30 --no-pager
fi
