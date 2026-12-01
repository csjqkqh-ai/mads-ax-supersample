"""[bids] 나라장터 입찰공고를 확인해 키워드에 맞는 공고를 노션 '입찰 공고'에 올리고 카톡으로 알린다.

데이터: 공공데이터포털 '조달청_나라장터 입찰공고정보서비스' (활용신청 → 인증키를 G2B_SERVICE_KEY 비밀값으로)
  - 최근 lookback_hours 동안 게시된 물품·용역·공사 공고를 받아 공고명에서 키워드를 찾는다.
  - 이미 마감된 공고, 이미 올린 공고번호는 건너뛴다.
  - 노션에서 직원이 '검토'를 참여/불참으로 바꾸면 그게 곧 입찰 의사결정 기록이 된다.

원본에는 국방전자조달·한국가스공사·사전규격·낙찰자 조회까지 있다(각각 별도 API).
샘플에는 구조를 보여 주는 나라장터 하나만 남겼다 — 같은 모양으로 collect_xxx()를 늘리면 된다.
"""
import sys
from datetime import datetime, timedelta

from lib import http, kakao, notion as N
from lib.env import CONFIG, KST, is_dry_run, log, now_kst, sample, secret
from lib.state import SeenSet

G = CONFIG["g2b"]
# '최소화'의 '소화', '문화재'의 '화재'처럼 키워드가 엉뚱하게 걸리는 단어는 먼저 지운다(실제로 겪은 오탐)
FALSE_HITS = ("최소화", "문화재")


def match(name):
    if any(x in name for x in G["exclude_keywords"]):
        return []
    for w in FALSE_HITS:
        name = name.replace(w, " ")
    compact = "".join(name.split())
    return [k for k in G["keywords"] if k.replace(" ", "") in compact]


def _dt(s):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y%m%d%H%M"):
        try:
            return datetime.strptime(str(s).strip(), fmt).replace(tzinfo=KST).isoformat(timespec="minutes")
        except (TypeError, ValueError):
            continue
    return None


def fetch(kind, op, start, end):
    if is_dry_run():
        return [it for it in sample("bids.json") if it["_kind"] == kind]
    data = http.request("GET", "%s/%s" % (G["base_url"], op), params={
        "serviceKey": secret("G2B_SERVICE_KEY", required=True), "type": "json", "inqryDiv": "1",
        "inqryBgnDt": start.strftime("%Y%m%d%H%M"), "inqryEndDt": end.strftime("%Y%m%d%H%M"),
        "numOfRows": "999", "pageNo": "1"})
    items = (((data.get("response") or {}).get("body") or {}).get("items")) or []
    for it in items:
        it["_kind"] = kind
    return items


def main():
    end = now_kst()
    start = end - timedelta(hours=G["lookback_hours"])
    now_iso = end.isoformat(timespec="minutes")
    seen = SeenSet("g2b_seen")
    found = []
    for kind, op in G["operations"].items():
        try:
            items = fetch(kind, op, start, end)
        except Exception as e:  # 조달청 API가 느리거나 죽어도 다른 종류는 계속
            log("%s 조회 실패: %s" % (kind, e))
            continue
        for it in items:
            no = "%s-%s" % (it.get("bidNtceNo"), it.get("bidNtceOrd", "000"))
            name = it.get("bidNtceNm", "")
            kws = match(name)
            close = _dt(it.get("bidClseDt"))
            if not kws or no in seen or (close and close < now_iso):
                continue
            N.create_page(CONFIG["notion"]["bid_db"], {
                "공고명": N.title(name), "공고번호": N.text(no), "업무구분": N.select(kind),
                "수요기관": N.text(it.get("dminsttNm") or it.get("ntceInsttNm")),
                "게시일시": N.date(_dt(it.get("bidNtceDt"))), "마감일시": N.date(close),
                "매칭키워드": N.multi(kws), "링크": N.url(it.get("bidNtceDtlUrl")), "검토": N.select("신규"),
            })
            seen.add(no)
            found.append((kind, name, (close or "").replace("T", " ")[:16]))
        log("%s 공고 %d건 확인" % (kind, len(items)))
    seen.save()
    if found:
        lines = ["🏛️ 입찰 신규 공고 %d건" % len(found)]
        lines += ["• [%s] %s / 마감 %s" % f for f in found[:8]]
        kakao.notify("\n".join(lines), button="공고 보기")
    log("키워드 매칭 공고 %d건" % len(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
