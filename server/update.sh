#!/usr/bin/env bash
# 서버를 최신 코드로 업데이트 (설정·기록은 그대로)
#   curl -fsSL https://raw.githubusercontent.com/turtle0329-dot/fx-smart-buyer-dashboard/main/server/update.sh | bash
set -euo pipefail
APP=/opt/fx-dashboard
sudo git -C "$APP" pull -q
sudo "$APP/.venv/bin/pip" install -q requests pyyaml feedparser anthropic
sudo systemctl restart fx-live
sleep 5
if systemctl is-active --quiet fx-live; then
  echo "✅ 업데이트 완료: $(git -C "$APP" log -1 --format='%h %s')"
else
  echo "❌ 서비스가 시작되지 않았어요. 아래 내용을 Claude에게 보내주세요:"
  sudo journalctl -u fx-live -n 30 --no-pager
fi
