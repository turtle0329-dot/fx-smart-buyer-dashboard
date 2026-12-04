#!/usr/bin/env bash
# 중앙은행 공식 홈페이지에서 금리 결정 일정 부분만 글자로 뽑아 보여준다 (읽기만 함, 아무것도 바꾸지 않음).
#   curl -fsSL https://raw.githubusercontent.com/turtle0329-dot/fx-smart-buyer-dashboard/main/server/cal_text.sh | bash
# 출력된 글자를 Claude에게 붙여넣으면 cb_calendar.yaml로 정리해 준다.
set -u
YEAR="${1:-2027}"

show() {  # $1 이름, $2 주소, $3 찾을 글자
  echo "===== $1 ($2)"
  curl -fsSL --max-time 30 -A "Mozilla/5.0" "$2" 2>/dev/null | python3 -c '
import html, re, sys
key, year = sys.argv[1], sys.argv[2]
t = html.unescape(re.sub(r"<[^>]+>", " ", sys.stdin.read()))
t = re.sub(r"\s+", " ", t)
hits = [m.start() for m in re.finditer(re.escape(key), t)]
if not hits:
    print("(찾지 못함: 페이지 형식이 다르거나 아직 발표 전)")
for h in hits[:2]:
    print(t[max(0, h - 80):h + 900])
    print("...")
' "$3" "$YEAR" || echo "(접속 실패)"
  echo
}

if [ "$YEAR" = "bok" ]; then  # 한국은행 2027 결정회의 공식 보도자료(영문) — 날짜는 첨부 PDF 안에 있음
  PAGE="https://www.bok.or.kr/eng/bbs/E0000634/view.do?nttId=11066076&menuNo=400423&relate=Y&depth=400423&programType=newsDataEng"
  echo "===== 한국은행 2027 (첨부 PDF)"
  PDF_URL=$(curl -fsSL --max-time 30 -A "Mozilla/5.0" "$PAGE" | grep -o "https://file-cdn.bok.or.kr/[^'\"]*\.pdf?token=[^'\"]*" | head -1)
  [ -n "$PDF_URL" ] || { echo "(PDF 주소를 찾지 못함)"; exit 0; }
  command -v pdftotext >/dev/null || { echo "(PDF 글자 변환 도구 설치: poppler-utils)"; sudo apt-get install -y -qq poppler-utils </dev/null >/dev/null; }
  TMP=$(mktemp -d)
  curl -fsSL --max-time 60 -A "Mozilla/5.0" -o "$TMP/bok.pdf" "$PDF_URL" </dev/null && pdftotext -layout "$TMP/bok.pdf" - | sed '/^[[:space:]]*$/d' | head -60
  [ -s "$TMP/bok.pdf" ] || echo "(PDF 내려받기 실패)"
  rm -rf "$TMP"
  exit 0
fi

if [ "$YEAR" = "missing" ]; then  # 빠진 날짜만: 2026년 12월 FOMC, 2027년 12월 일본은행
  near() {  # $1 이름, $2 주소, $3 기준 글자, $4 그 뒤에서 찾을 글자
    echo "===== $1"
    curl -fsSL --max-time 30 -A "Mozilla/5.0" "$2" 2>/dev/null | python3 -c '
import html, re, sys
t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", sys.stdin.read())))
a = t.find(sys.argv[1])
b = t.find(sys.argv[2], a) if a >= 0 else -1
print(t[b:b + 160] if b >= 0 else "(찾지 못함)")
' "$3" "$4" || echo "(접속 실패)"
  }
  near "FOMC 2026년 12월" "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm" "2026 FOMC Meetings" "December"
  near "일본은행 2027년 12월" "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm" "Table : 2027" "Dec."
  exit 0
fi

show "미국 FOMC" "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm" "$YEAR FOMC Meetings"
show "일본은행" "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm" "$YEAR"
show "한국은행" "https://www.bok.or.kr/eng/main/contents.do?menuNo=400069" "$YEAR"
