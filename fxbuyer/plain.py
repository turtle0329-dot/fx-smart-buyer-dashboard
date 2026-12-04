"""보내는 글에서 이모지를 뺀다 (알림·채팅·텔레그램 공통). 안쪽 코드는 이모지를 표시로 쓰기도 해서 내보낼 때만 뺌."""
from __future__ import annotations

import re

_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿]️?|️")


def plain(text: str) -> str:
    out = []
    for line in (text or "").split("\n"):
        if not _EMOJI.search(line):
            out.append(line)
            continue
        indent = line[:len(line) - len(line.lstrip())]
        body = _EMOJI.sub("", line[len(indent):])
        body = re.sub(r"(?<=\S) {2,}", " ", body).replace("[ ", "[").replace("( ", "(").strip()
        out.append(indent + body if body else "")
    return "\n".join(out)
