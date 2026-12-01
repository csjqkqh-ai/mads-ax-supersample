"""[taxmail] 국세청 전자세금계산서 발급 메일 → 노션 '거래 장부'에 한 줄씩.

대표 요청: "세금계산서 메일 오면 1시간 안에 장부에 넣어줘."
  → 매시간 실행에 붙어 있어서, 메일이 온 뒤 늦어도 다음 실행(약 1시간) 안에 장부에 들어간다.

흐름
  1. 최근 lookback_hours 동안 국세청 발신 메일만 읽는다.
  2. 첨부 '보안메일 HTML'을 열어 표준 전자세금계산서 XML을 꺼낸다.
  3. 승인번호·작성일·거래처·품목·공급가·세액을 뽑아, 승인번호로 중복을 거르고 장부에 넣는다.
  4. 우리가 공급자면 '매출', 공급받는자면 '매입'.

⚠️ 샘플에서 뺀 것: 보안메일 복호화(원본은 국세청 페이지 스크립트와 같은 방식으로 풀고, 비밀번호는 HOMETAX_MAIL_PW 비밀값).
   샘플의 open_secure_mail()은 자리만 잡아 둔 것이다 — 직접 구현하거나 세금계산서 발행 대행 API를 쓰면 된다.
"""
import re
import sys
import xml.etree.ElementTree as ET

from lib import kakao, mailer, notion as N
from lib.env import CONFIG, log, secret
from lib.state import SeenSet

TC = CONFIG["tax_mail"]


def open_secure_mail(html_bytes):
    """보안메일 HTML → 세금계산서 XML 바이트. (샘플에서는 구현 생략)"""
    raise NotImplementedError("보안메일 복호화는 각 회사 환경에 맞게 구현하세요(README 참고).")


def _t(root, path):
    """네임스페이스 상관없이 경로로 글자 찾기."""
    e = root.find("./" + "/".join("{*}" + x for x in path.split("/")))
    return (e.text or "").strip() if e is not None and e.text else ""


def invoice_from_xml(xml_bytes):
    """국세청 표준 전자세금계산서 XML → 장부 한 줄에 필요한 칸."""
    root = ET.fromstring(xml_bytes)
    own = re.sub(r"\D", "", secret("OWN_CORP_NUM"))  # 우리 사업자번호(비밀값) — 공급자가 우리면 매출
    seller = re.sub(r"\D", "", _t(root, "TaxInvoiceTradeSettlement/InvoicerParty/ID"))
    direction = "매출" if own and seller == own else "매입"
    other = "InvoiceeParty" if direction == "매출" else "InvoicerParty"
    items = root.findall("./{*}TaxInvoiceTradeLineItem")
    money = "TaxInvoiceTradeSettlement/SpecifiedMonetarySummation/"
    d = re.sub(r"\D", "", _t(root, "TaxInvoiceDocument/IssueDateTime"))
    return {
        "approval_no": re.sub(r"\D", "", _t(root, "TaxInvoiceDocument/IssueID")),
        "issue_date": "%s-%s-%s" % (d[:4], d[4:6], d[6:8]) if len(d) >= 8 else None,
        "direction": direction,
        "partner": _t(root, "TaxInvoiceTradeSettlement/%s/NameText" % other),
        "item": _t(items[0], "NameText") + (" 외 %d건" % (len(items) - 1) if len(items) > 1 else "") if items else "",
        "supply": int(float(_t(root, money + "ChargeTotalAmount") or 0)),
        "tax": int(float(_t(root, money + "TaxTotalAmount") or 0)),
    }


def main():
    seen = SeenSet("tax_seen")
    mails = mailer.fetch_recent(TC["lookback_hours"], sender=TC["sender"], dry_sample="tax_mail.json")
    added = []
    for m in mails:
        try:
            inv = m.get("invoice")  # 드라이런 샘플에는 이미 풀린 값이 들어 있다
            if inv is None:
                html = next((data for name, data in m["attachments"] if (name or "").endswith(".html")), None)
                if html is None:
                    continue
                inv = invoice_from_xml(open_secure_mail(html))
        except NotImplementedError as e:
            log("세금계산서 메일 건너뜀: %s" % e)
            break
        except Exception as e:  # 한 통이 깨져도 나머지는 계속
            log("세금계산서 해석 실패(%s): %s" % (m["subject"][:30], e))
            continue
        if inv["approval_no"] in seen:
            continue
        N.create_page(CONFIG["notion"]["ledger_db"], {
            "건명": N.title("%s · %s" % (inv["partner"], inv["item"])), "구분": N.select(inv["direction"]),
            "작성일": N.date(inv["issue_date"]), "거래처": N.text(inv["partner"]),
            "공급가": N.number(inv["supply"]), "세액": N.number(inv["tax"]), "승인번호": N.text(inv["approval_no"]),
        })
        seen.add(inv["approval_no"])
        added.append(inv)
    seen.save()
    log("세금계산서 메일 %d통 확인, 장부에 새로 %d건" % (len(mails), len(added)))
    if added:
        kakao.notify("🧾 세금계산서 %d건 장부 입력\n" % len(added) +
                     "\n".join("• %s %s" % (i["direction"], i["partner"]) for i in added[:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
