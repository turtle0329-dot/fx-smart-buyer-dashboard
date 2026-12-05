# fx-smart-buyer-dashboard

오늘 하루(한국시간)의 달러·엔화 **매매기준율**(하나은행 고시, 토스뱅크 외화통장 적용 기준) 흐름을 보여주고, **오늘 최저가를 새로 찍으면 텔레그램으로 알림**을 보내는 GitHub Pages 페이지입니다.
매수 판단과 매수 기록은 private 저장소 `fx-smart-buyer`에서 관리합니다. 이 저장소에는 공개 환율 데이터만 있습니다.

## 토스와 겹치는 기능은 뺐어요 (2026-12-05)
토스 외화통장에 이미 있는 기능은 이 앱에서 지웠습니다: 목표 환율 알림, 급변 알림, 오늘 최저가 '지금 환전' 알림, 실시간 환율 화면.
대신 매주 월요일 09:30에 **토스 '원하는 환율에 환전하기'에 걸어 둘 목표 환율과 금액**을 알려줍니다 (계획 탭 맨 위에도 표시, 채팅 '토스').
목표 환율 = 지금 환율 − 최근 60거래일 기준 '한 주 보통 변동폭' × (쌀수록 0.25 ~ 비쌀수록 1.0배). 출발 7일 전엔 지금 환율.
GitHub Pages 주소와 서버 첫 화면은 이제 서버 앱(/plan)으로 이동합니다. 환율 기록 수집(fx.json)은 리포트·계산용으로 그대로 둡니다.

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

## 반자동 환전 계획 (서버 모드 B에서 동작)
과거 환율 + 뉴스 + 내 원금으로 **이번 주 얼마를 환전할지** 계산하고, **오늘 최저가일 때** 알려줍니다. 환전 버튼은 토스에서 직접 누릅니다(토스는 자동 환전 API가 없음).

1. 판단 점수 = 0.65 × 과거 120일 중 지금 위치(쌀수록 +) + 0.35 × 뉴스 점수 × 확신도 (Claude가 최근 48시간 헤드라인 분석)
2. 점수로 기본 금액의 0.3~2배를 정함
   - 미국주식(invest): 월 원금 ÷ 주 수가 기본. 비쌀 때 아낀 돈은 최대 3개월 이월해 쌀 때 사용
   - 일본여행(travel): 남은 원금 ÷ 남은 주 수가 기본. 출발 7일 전엔 남은 금액 전부
3. 월요일 09:30: 이번 주 토스 자동 환전에 걸어 둘 목표 환율·금액 (위 설명). 환전되면 캡처나 '30000엔 샀어'로 기록
4. 평일 09:30 계획 요약 (한눈에: 통화별 판단 한 줄 + 토스에 걸 환율)
5. `https://<서버>/plan` (비밀번호): 목표별 원금 사용률·이번 주 권장 금액·뉴스 판단·기록 입력/목록
6. 생활 기능 (텔레그램)
   - 환율 계산기: `3500엔`, `$25`, `5만원`처럼 보내면 지금 환율·내 평균 매입가로 환산
   - 월간 절약 리포트: 매달 1일 09시 지난달 결과 (1일 일괄 매수·월평균 대비 절약액), `/report [YYYY-MM]`
   - 남은 엔화: 여행 후 `/leftover 30000` → 보관/되팔기 판단, 엔화가 비쌀 때(120일 상위 20%) 주 1회 알림

**🌏 국제 정세 (무료, 기본값)**: Claude 키 없이 4가지로 판단 → 반자동 페이지 '정세' 탭, 텔레그램 `/news`, 아침 요약
- 시장 지표(야후): 달러인덱스·미 10년 국채금리·엔/달러·VIX의 5일 변화
- 뉴스 키워드(구글 뉴스): 금리 인상/인하, 개입, 환율 최저/최고 등 강세·약세 단어 집계 + 헤드라인 링크
- 금리 결정 일정: `/var/lib/fx-live/cb_calendar.yaml` (형식은 `fxbuyer/cb_calendar.yaml`) → 2주 안 일정 표시, 전날 18시 알림
- 유료 Claude 분석을 쓰려면 config.yaml에 `news_mode: claude` + `ANTHROPIC_API_KEY`
- 🤖 오늘의 브리핑: `/etc/fx-live.env`에 `GEMINI_API_KEY`(구글 Gemini 무료 API)를 넣으면 AI가 3~4줄로 정리. 없으면 자동 문장. 점수·금액 계산에는 쓰지 않고, 내 예산·기록은 보내지 않음

**📲 앱처럼 쓰기**: 폰에서 `https://<서버>/plan` 접속 → 비밀번호 로그인(90일 유지)
- 아이폰: Safari 아래 공유 버튼 → **홈 화면에 추가** / 안드로이드: Chrome에 뜨는 **[설치]** 버튼
- 홈 화면 아이콘으로 열면 주소창 없이 전체 화면, 아래 탭(계획·계산기·알림·리포트·기록)으로 이동

개인 데이터(원금 설정·환전 기록)는 서버의 `/var/lib/fx-live/`에만 저장되고 이 공개 저장소에는 올라가지 않습니다.
- 원금·출발일: `sudo nano /var/lib/fx-live/config.yaml` (형식: `config.example.yaml`)
- Claude 키·텔레그램·비밀번호: `sudo nano /etc/fx-live.env`
- 수정 후 `sudo systemctl restart fx-live`

## 설정
1. Settings → General → 맨 아래 Danger Zone → **Change visibility → Public** (GitHub Pages 무료 사용 조건)
2. Settings → Pages → Source: `Deploy from a branch`, Branch: `main`, 폴더 `/docs` → Save
3. Settings → Secrets and variables → Actions: `CLOUDFLARE_API_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 등록
4. Actions 탭 → fx-intraday → **Run workflow**로 첫 수집 (이후 평일 08시~다음날 02시, 10분마다 자동)

페이지 주소: https://turtle0329-dot.github.io/fx-smart-buyer-dashboard/
