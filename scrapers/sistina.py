#!/usr/bin/env python3
"""시스티나(SISTINA) — IDFmall 공식몰 본선 카테고리(cate_no=219) + 패밀리세일(family.idfmall.co.kr).

[일반몰]
- 목록: https://www.idfmall.co.kr/product/list.html?cate_no=219&page={n}  (20개/페이지)
- 상세: https://www.idfmall.co.kr/product/detail.html?product_no={pn}
        JSON-LD ProductGroup.hasVariant[] 의 size + offers.availability
- Cafe24 봇확인(veritas-hub) 통과를 위해 curl_cffi impersonate="safari17_0" 사용
- 사이즈: 55(=85), 66(=90)  /  업로드 월(썸네일 경로 YYYYMM) 2026-08 이후만

[패밀리세일 — 폐쇄형 초대몰, 2026-12-18~12-27]
- 게이트: https://family.idfmall.co.kr/gate.html → 입장코드 IDF를
        POST https://idfmall.addpulse.co.kr/familysale/verify {"code":"IDF"} 로 검증하고
        familysale_verified=true 쿠키를 붙여 접속 (일반몰 계정과 연동 없음 · 신규 가입 필요)
- 목록: https://family.idfmall.co.kr/product/list.html?cate_no=4016 (시스티나 특가·아카이브)
        + cate_no=219 (SISTINA 신상품)  — 업로드 월(MIN_YM) 제한 없음
- 상세: https://family.idfmall.co.kr/product/detail.html?product_no={pn} (JSON-LD 동일)
- 같은 품번이 일반몰에도 있어도 id가 sistina_fs_{pn}로 따로 들어간다
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional

from curl_cffi import requests as cffi_requests

from . import common

BRAND_KEY = "sistina"
BRAND_NAME = "시스티나"
IMPERSONATE = "safari17_0"

LIST_URL = "https://www.idfmall.co.kr/product/list.html?cate_no=219&page={page}"
DETAIL_URL = "https://www.idfmall.co.kr/product/detail.html?product_no={pn}"
MIN_YM = "202608"  # 2026-08 이후 업로드분만
PAGE_SIZE = 20

# ---- 패밀리세일 (family.idfmall.co.kr) ----
FAMILY_SALE_LABEL = "패밀리세일"
FAMILY_SALE_CODE = "IDF"
FAMILY_SALE_END = "2026-12-27"  # Winter ARCHIVE SALE 마감일 (이 날짜가 지나면 수집 중단)
FAMILY_GATE_URL = "https://family.idfmall.co.kr/gate.html"
FAMILY_VERIFY_URL = "https://idfmall.addpulse.co.kr/familysale/verify"
FAMILY_LIST_URL = "https://family.idfmall.co.kr/product/list.html?cate_no={cate}&page={page}"
FAMILY_DETAIL_URL = "https://family.idfmall.co.kr/product/detail.html?product_no={pn}"
FAMILY_CATEGORIES = ("4016", "219")  # 4016=시스티나 특가(아카이브), 219=SISTINA 신상품
FAMILY_MAX_PAGES = 60

_BLOCK_RE = re.compile(r'<li[^>]*id="anchorBoxId_(\d+)"[^>]*>')


def _parse_list(html: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    parts = _BLOCK_RE.split(html or "")
    for i in range(1, len(parts) - 1, 2):
        pn, block = parts[i], parts[i + 1]
        m = re.search(r'<div class="product-card__title">(.*?)</div>', block, re.S)
        name = common.strip_tags(m.group(1)) if m else ""
        if not name:
            continue
        m = re.search(r'<img[^>]*class="product-card__image[^"]*"[^>]*src="([^"]+)"', block)
        img = m.group(1).strip() if m else ""
        if img.startswith("//"):
            img = "https:" + img
        m = re.search(r'<li[^>]*class="[^"]*prd_brand[^"]*"[^>]*>(.*?)</li>', block, re.S)
        brand = common.strip_tags(m.group(1)) if m else ""
        m = re.search(r'<li[^>]*class="[^"]*product_custom[^"]*"[^>]*>(.*?)</li>', block, re.S)
        custom = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        m = re.search(r'<li[^>]*class="[^"]*product_price[^"]*"[^>]*>(.*?)</li>', block, re.S)
        price = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        rows.append({
            "pn": pn,
            "name": name,
            "brand": brand,
            "custom": custom,
            "price": price,
            "img": img,
            "ym": common.ym_from_url(img),
        })
    return rows


def _family(label: str) -> str:
    """시스티나(이동에프엔 IDFmall) 사이즈 → 85/90/F 계열. 55=85, 66=90, FREE=프리(F)."""
    if common.is_free_size(label):
        return "F"
    t = re.sub(r"\s+", "", str(label or "")).upper()
    nums = re.findall(r"\d{2,3}", t)
    if any(n in ("85", "085", "55") for n in nums):
        return "85"
    if any(n in ("90", "090", "66") for n in nums):
        return "90"
    return ""


_TAG_ORDER = {"85": 0, "90": 1, "F": 2}


def _detail_in_stock(pn: str):
    """상세 HTML → (InStock 사이즈 라벨 목록, 최적할인가 or None)."""
    html = common.http_get(DETAIL_URL.format(pn=pn), impersonate=IMPERSONATE)
    if not html:
        return [], None
    return common.cafe24_in_stock_sizes(html), common.cafe24_optimum_price(html)


def _to_product(it: Dict[str, Any], *, pid: str, url: str) -> Optional[Dict[str, Any]]:
    """목록 항목 + 상세(in_stock·optimum) → 85·90·F 재고 상품 1개."""
    in_stock = it.get("in_stock") or []
    picked = []
    seen = set()
    for s in in_stock:
        b = _family(s)
        if not b:
            continue
        disp = "F" if b == "F" else s   # 프리사이즈 라벨은 모두 F로 표기
        if disp.upper() in seen:
            continue
        seen.add(disp.upper())
        picked.append((disp, b))
    if not picked:
        return None
    picked.sort(key=lambda x: (_TAG_ORDER.get(x[1], 9), x[0].upper()))
    sizes = [s for s, _ in picked]
    tags = sorted({b for _, b in picked}, key=lambda x: (_TAG_ORDER.get(x, 9), x))
    old, price = int(it["custom"]), int(it["price"])
    opt = it.get("optimum")
    final_price = int(opt) if (opt and int(opt) < price) else None
    date = common.ym_to_date(it["ym"]) if it["ym"] else None
    return {
        "id": pid,
        "brand": BRAND_KEY,
        "brand_name": BRAND_NAME,
        "name": it["name"],
        "price": price,
        "old": old,
        "discount": common.pct(old, price),
        "final_price": final_price,
        "final_discount": common.pct(old, final_price) if final_price else None,
        "sizes": sizes,
        "size_tags": tags,
        "url": url,
        "img": it["img"],
        "date": date or "",
        "date_precision": "month" if date else "",
    }


def _scrape_regular() -> List[Dict[str, Any]]:
    """일반몰 www.idfmall.co.kr 본선(2026-08 이후 업로드만)."""
    items: List[Dict[str, Any]] = []
    for page in range(1, 30):
        html = common.http_get(LIST_URL.format(page=page), impersonate=IMPERSONATE)
        if not html:
            break
        rows = _parse_list(html)
        if not rows:
            break
        items.extend(rows)
        if len(rows) < PAGE_SIZE:
            break
    common.log(f"  [시스티나] 목록 {len(items)}개")

    cands = []
    for it in items:
        price, custom = it["price"], it["custom"]
        if not price or not custom or price >= custom:
            continue
        if it["ym"] and it["ym"] < MIN_YM:
            continue
        cands.append(it)
    common.log(f"  [시스티나] 할인+최신 후보 {len(cands)}개 → 상세 확인")

    def work(it: Dict[str, Any]) -> None:
        it["in_stock"], it["optimum"] = _detail_in_stock(it["pn"])

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, cands))

    products: List[Dict[str, Any]] = []
    for it in cands:
        p = _to_product(
            it,
            pid=f"sistina_{it['pn']}",
            url=f"https://www.idfmall.co.kr/product/detail.html?product_no={it['pn']}",
        )
        if p:
            products.append(p)
    common.log(f"  [시스티나] 최종 {len(products)}개 (85·90·F 재고)")
    return products


# ---------------------------------------------------------------------------
# 패밀리세일 (family.idfmall.co.kr, 입장코드 IDF)
# ---------------------------------------------------------------------------
def _family_gate_headers() -> Optional[Dict[str, str]]:
    """게이트 접속 → 입장코드 IDF 검증 → familysale_verified 쿠키 헤더. 실패 시 None."""
    try:
        s = cffi_requests.Session(impersonate=IMPERSONATE)
        s.get(FAMILY_GATE_URL, timeout=20.0)
        r = s.post(FAMILY_VERIFY_URL, json={"code": FAMILY_SALE_CODE}, timeout=20.0)
        data = r.json() if r.status_code == 200 else {}
        if not (isinstance(data, dict) and data.get("success")):
            common.log(f"  [시스티나 패밀리세일] 입장코드 검증 실패: HTTP {r.status_code} {str(data)[:120]}")
            return None
        return {"Cookie": "familysale_verified=true"}
    except Exception as e:  # noqa: BLE001
        common.log(f"  [시스티나 패밀리세일] 게이트 접속 오류: {repr(e)[:120]}")
        return None


def _scrape_family_sale() -> List[Dict[str, Any]]:
    """패밀리세일 SISTINA 특가(4016)+신상품(219). MIN_YM 컷 없음 · 할인 중 + 85/90/F 재고만."""
    today = datetime.now(common.KST).strftime("%Y-%m-%d")
    if today > FAMILY_SALE_END:
        common.log(f"  [시스티나 패밀리세일] 행사 종료({FAMILY_SALE_END}) — 수집 건너뜀")
        return []

    headers = _family_gate_headers()
    if not headers:
        return []

    rows_by_pn: Dict[str, Dict[str, Any]] = {}
    for cate in FAMILY_CATEGORIES:
        for page in range(1, FAMILY_MAX_PAGES):
            html = common.http_get(
                FAMILY_LIST_URL.format(cate=cate, page=page),
                impersonate=IMPERSONATE, headers=headers,
            )
            if not html:
                break
            rows = _parse_list(html)
            if not rows:
                break
            for r in rows:
                rows_by_pn.setdefault(r["pn"], r)
            if len(rows) < PAGE_SIZE:
                break
    common.log(f"  [시스티나 패밀리세일] 목록 {len(rows_by_pn)}개")

    cands = []
    for it in rows_by_pn.values():
        price, custom = it["price"], it["custom"]
        if not price or not custom or price >= custom:
            continue
        if (it.get("brand") or "").upper() not in ("", "SISTINA"):
            continue
        cands.append(it)
    common.log(f"  [시스티나 패밀리세일] 할인 후보 {len(cands)}개 → 상세 확인")

    def work(it: Dict[str, Any]) -> None:
        html = common.http_get(
            FAMILY_DETAIL_URL.format(pn=it["pn"]),
            impersonate=IMPERSONATE, headers=headers,
        )
        it["in_stock"] = common.cafe24_in_stock_sizes(html or "")
        it["optimum"] = common.cafe24_optimum_price(html or "")

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, cands))

    products: List[Dict[str, Any]] = []
    for it in cands:
        p = _to_product(
            it,
            pid=f"sistina_fs_{it['pn']}",
            url=FAMILY_DETAIL_URL.format(pn=it["pn"]),
        )
        if not p:
            continue
        p["family_sale"] = True
        p["sale_label"] = FAMILY_SALE_LABEL
        p["sale_code"] = FAMILY_SALE_CODE
        p["sale_end"] = FAMILY_SALE_END
        products.append(p)
    common.log(f"  [시스티나 패밀리세일] 최종 {len(products)}개 (85·90·F 재고)")
    return products


def scrape() -> List[Dict[str, Any]]:
    products = _scrape_regular()
    try:
        family = _scrape_family_sale()
    except Exception as e:  # noqa: BLE001
        common.log(f"  [시스티나 패밀리세일] 수집 실패 — 일반몰만 계속: {repr(e)[:140]}")
        family = []
    if family:
        common.log(f"  [시스티나] 패밀리세일 {len(family)}개 추가")
    return products + family
