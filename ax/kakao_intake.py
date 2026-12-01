"""[kakao] 업무 카톡 대화 '내보내기' 파일 → 노션 '카톡 대화 보관함' (대화방·날짜별 요약).

개인 카카오톡 대화는 공식 API로 가져올 수 없다. 그래서 사람이 하루 한 번 '내보내기'를 한다:
  카톡 대화방 › ≡ › ⚙️ › 대화 내용 내보내기 › 텍스트만 보내기 › 정해 둔 폴더
자동화는 그 폴더의 새 파일을 읽어 최근 며칠치만 날짜별로 요약해 저장한다.
같은 방을 여러 번 올려도 이미 정리한 날짜는 다시 쓰지 않는다(SeenSet).

원본은 구글드라이브 API로 폴더를 읽는다. 샘플은 단순하게 로컬 폴더(KAKAO_EXPORT_DIR)를 읽는다
— 구글드라이브 데스크톱 앱으로 동기화한 폴더를 가리키면 그대로 쓸 수 있다.
"""
import glob
import os
import re
import sys
from collections import defaultdict
from datetime import date

from lib import llm, notion as N
from lib.env import CONFIG, is_dry_run, log, sample, today_kst
from lib.state import SeenSet

KC = CONFIG["kakao_logs"]
# PC 내보내기: '--------------- 2026년 12월 1일 월요일 ---------------' + '[이름] [오후 3:15] 내용'
PC_DAY = re.compile(r"^-+\s*(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일.*-+$")
PC_MSG = re.compile(r"^\[(.+?)\]\s\[(오전|오후)\s(\d{1,2}):(\d{2})\]\s(.*)$")


def parse(text):
    """[(날짜, 'HH:MM', 이름, 내용)]. 여러 줄 메시지는 앞 메시지에 이어 붙인다."""
    out, day = [], None
    for line in text.splitlines():
        m = PC_DAY.match(line)
        if m:
            day = date(*map(int, m.groups()))
            continue
        m = PC_MSG.match(line)
        if m and day:
            h = int(m.group(3)) % 12 + (12 if m.group(2) == "오후" else 0)
            out.append((day, "%02d:%s" % (h, m.group(4)), m.group(1), m.group(5)))
        elif out and line.strip():
            d, t, who, msg = out[-1]
            out[-1] = (d, t, who, msg + "\n" + line)
    return out


def room_name(text, path):
    first = text.splitlines()[0] if text else ""
    return first.replace("님과 카카오톡 대화", "").strip() or os.path.basename(path)


def exports():
    if is_dry_run():
        return [("samples/kakao_export.txt", sample("kakao_export.txt"))]
    folder = os.environ.get("KAKAO_EXPORT_DIR", "")
    out = []
    for p in sorted(glob.glob(os.path.join(folder, "*.txt"))) if folder else []:
        with open(p, encoding="utf-8-sig") as f:
            out.append((p, f.read()))
    return out


def main():
    seen = SeenSet("kakao_seen")
    today = today_kst()
    saved = 0
    for path, text in exports():
        room = room_name(text, path)
        by_day = defaultdict(list)
        for d, t, who, msg in parse(text):
            if (today - d).days <= KC["days"] or is_dry_run():
                by_day[d].append("%s %s: %s" % (t, who, msg))
        for d, lines in sorted(by_day.items()):
            key = "%s|%s|%d" % (room, d, len(lines))  # 대화가 늘었으면 다시 요약
            if key in seen:
                continue
            body = "\n".join(lines)
            summary = llm.ask("카톡 업무 대화를 결정·할 일·이슈 중심으로 3줄 요약해.\n\n" + body[:8000]) \
                or " / ".join(l.split(": ", 1)[-1] for l in lines[-3:])[:200]
            N.create_page(CONFIG["notion"]["kakao_db"], {
                "제목": N.title("%s · %s" % (room, d)), "날짜": N.date(d.isoformat()),
                "요약": N.text(summary), "메시지수": N.number(len(lines)),
            })
            seen.add(key)
            saved += 1
    seen.save()
    log("카톡 대화 %d개(대화방·날짜) 정리" % saved)
    return 0


if __name__ == "__main__":
    sys.exit(main())
