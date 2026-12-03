# fx-smart-buyer-dashboard

오늘 하루(한국시간)의 달러·엔화 **매매기준율**(하나은행 고시, 토스뱅크 외화통장 적용 기준) 흐름을 보여주고, **오늘 최저가를 새로 찍으면 텔레그램으로 알림**을 보내는 GitHub Pages 페이지입니다.
매수 판단과 매수 기록은 private 저장소 `fx-smart-buyer`에서 관리합니다. 이 저장소에는 공개 환율 데이터만 있습니다.

## 페이지에 보이는 것
- 지금 환율과 전일 대비 변동 (엔화는 100엔 기준)
- 오늘 최저가·최고가와 그 시각, 오늘 범위에서 현재 위치
- 약 10분 간격 그래프 (최저점·알림 시점 표시)
- 최근 120일 기준 하위 몇 % 위치
- 오늘의 최저가 알림 기록, 최근 7일 일별 기록

## 알림 규칙
마지막 가격이 오늘 최저가를 새로 찍으면 알립니다. 단, 오늘 첫 고시 1시간 후부터, 직전 알림보다 0.1% 이상 더 내려갔을 때만, 최소 1시간 간격으로 보냅니다.
"오늘 최저"는 그 시점까지의 최저라서 알림 뒤에 더 내려갈 수 있습니다.
페이지의 "🔔 최저가 알림 켜기"를 누르면, 페이지를 열어둔 동안 브라우저 알림도 받습니다.

## 실시간 모드 A: Cloudflare Worker (무료)
`worker/`의 작은 코드가 Cloudflare에서 돌며 두 가지를 합니다.
- **실시간 중계**: 페이지가 15초마다 이 주소에서 최신 고시 환율을 받아 화면과 그래프를 바로 갱신합니다.
- **1분 알림**: 평일 08시~다음날 02시에 1분마다 확인해, 오늘 최저가를 새로 찍으면 텔레그램으로 보냅니다(페이지를 닫아도 동작).

배포는 GitHub Actions(`deploy-worker`)가 합니다. Secrets에 `CLOUDFLARE_API_TOKEN`을 등록하고 Actions → deploy-worker → Run workflow를 누르면 됩니다.
텔레그램 secret을 나중에 추가했다면 deploy-worker를 한 번 더 실행하세요.

## 실시간 모드 B: 내 서버 (오라클 클라우드 무료 / AWS)
`server/`의 서비스가 리눅스 서버에서 상시 실행됩니다.
- 15초마다 하나은행 고시를 확인해 **오늘 전체 기록**을 서버에 쌓고, 페이지가 15초마다 그 기록을 그대로 그립니다 (GitHub 10분 기록보다 촘촘함).
- 오늘 최저가를 새로 찍으면 텔레그램으로 보냅니다 (페이지를 닫아도 동작).
- HTTPS는 Caddy가 `<IP>.sslip.io` 무료 주소로 자동 발급합니다 (도메인 불필요).
- 서버 주소(`https://<IP>.sslip.io`)로 바로 들어가면 같은 웹페이지가 서버 모드로 열립니다. GitHub Pages는 백업용으로 그대로 둡니다.

설치 (우분투 22.04/24.04 서버에서 한 줄):
```bash
curl -fsSL https://raw.githubusercontent.com/turtle0329-dot/fx-smart-buyer-dashboard/main/server/setup.sh | bash
```
끝에 나오는 `https://...sslip.io` 주소를 `docs/data/live.json`에 `{"url": "<주소>", "server": true}`로 넣으면 페이지가 서버 모드로 바뀝니다.
텔레그램: `sudo nano /etc/fx-live.env` 수정 후 `sudo systemctl restart fx-live`. 상태 확인: `systemctl status fx-live`, 로그: `journalctl -u fx-live -f`.

## 설정
1. Settings → General → 맨 아래 Danger Zone → **Change visibility → Public** (GitHub Pages 무료 사용 조건)
2. Settings → Pages → Source: `Deploy from a branch`, Branch: `main`, 폴더 `/docs` → Save
3. Settings → Secrets and variables → Actions: `CLOUDFLARE_API_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 등록
4. Actions 탭 → fx-intraday → **Run workflow**로 첫 수집 (이후 평일 08시~다음날 02시, 10분마다 자동)

페이지 주소: https://turtle0329-dot.github.io/fx-smart-buyer-dashboard/
