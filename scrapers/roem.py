#!/usr/bin/env python3
"""로엠(ROEM) — 공식몰 roem.com 세일 카테고리(/category/sale/4683/).

- 목록: https://www.roem.com/category/sale/4683/?page={n}  (32개/페이지)
- 상세: https://www.roem.com/product/detail.html?product_no={pn}
        JSON-LD ProductGroup.hasVariant[] 의 size + offers.availability
- Cafe24 봇확인 통과: curl_cffi impersonate="safari17_0"
- 사이즈: 085/088/090 표기 → 085=85, 088·090=90  (85·90 리터럴 아님)
- 최신 필터: 썸네일 경로 YYYYMM >= 202608
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

from . import common

BRAND_KEY = "roem"
BRAND_NAME = "로엠"
IMPERSONATE = "safari17_0"

LIST_URL = "https://www.roem.com/category/sale/4683/?page={page}"
DETAIL_URL = "https://www.roem.com/product/detail.html?product_no={pn}"
MIN_YM = "202608"
PAGE_SIZE = 32

_BLOCK_RE = re.compile(r'<li[^>]*id="anchorBoxId_(\d+)"[^>]*>')


def _parse_list(html: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    parts = _BLOCK_RE.split(html or "")
    for i in range(1, len(parts) - 1, 2):
        pn, block = parts[i], parts[i + 1]
        m = re.search(r'<div class="name">(.*?)</div>', block, re.S)
        name = common.strip_tags(m.group(1)) if m else ""
        name = re.sub(r"^상품명\s*:\s*", "", name).strip()
        if not name:
            continue
        m = re.search(r'<div class="prdImg">.*?<img[^>]+src="([^"]+)"', block, re.S)
        img = m.group(1).strip() if m else ""
        if img.startswith("//"):
            img = "https:" + img
        m = re.search(r'<li[^>]*rel="판매가"[^>]*>(.*?)</li>', block, re.S)
        price = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        m = re.search(r'<li[^>]*rel="소비자가"[^>]*>(.*?)</li>', block, re.S)
        custom = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        rows.append({
            "pn": pn,
            "name": name,
            "price": price,
            "custom": custom,
            "img": img,
            "ym": common.ym_from_url(img),
        })
    return rows


def _family(label: str) -> str:
    """로엠 사이즈 → 85/90/F 계열. 085=85, 088=90(M), 090=90, FREE=프리(F)."""
    if common.is_free_size(label):
        return "F"
    t = re.sub(r"\s+", "", str(label or "")).upper()
    if "085" in t:
        return "85"
    if "088" in t or "090" in t:
        return "90"
    if re.search(r"(?<!\d)85(?!\d)", t):
        return "85"
    if re.search(r"(?<!\d)90(?!\d)", t):
        return "90"
    if re.search(r"(?<!\d)55(?!\d)", t):
        return "85"
    if re.search(r"(?<!\d)66(?!\d)", t):
        return "90"
    return ""


_TAG_ORDER = {"85": 0, "90": 1, "F": 2}


def _detail_in_stock(pn: str):
    """상세 HTML → (InStock 사이즈 라벨 목록, 최적할인가 or None)."""
    html = common.http_get(DETAIL_URL.format(pn=pn), impersonate=IMPERSONATE)
    if not html:
        return [], None
    return common.cafe24_in_stock_sizes(html), common.cafe24_optimum_price(html)


def scrape() -> List[Dict[str, Any]]:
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
    common.log(f"  [로엠] 목록 {len(items)}개")

    cands = []
    for it in items:
        price, custom = it["price"], it["custom"]
        if not price or not custom or price >= custom:
            continue
        if it["ym"] and it["ym"] < MIN_YM:
            continue
        cands.append(it)
    common.log(f"  [로엠] 할인+2026-08↑ 후보 {len(cands)}개 → 상세 확인")

    def work(it: Dict[str, Any]) -> None:
        it["in_stock"], it["optimum"] = _detail_in_stock(it["pn"])

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, cands))

    products: List[Dict[str, Any]] = []
    for it in cands:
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
            continue
        picked.sort(key=lambda x: (_TAG_ORDER.get(x[1], 9), x[0].upper()))
        sizes = [s for s, _ in picked]
        tags = sorted({b for _, b in picked}, key=lambda x: (_TAG_ORDER.get(x, 9), x))
        old, price = int(it["custom"]), int(it["price"])
        opt = it.get("optimum")
        final_price = int(opt) if (opt and int(opt) < price) else None
        date = common.ym_to_date(it["ym"]) if it["ym"] else None
        products.append({
            "id": f"roem_{it['pn']}",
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
            "url": f"https://www.roem.com/product/detail.html?product_no={it['pn']}",
            "img": it["img"],
            "date": date or "",
            "date_precision": "month" if date else "",
        })
    common.log(f"  [로엠] 최종 {len(products)}개 (85·90·F 재고)")
    return products
