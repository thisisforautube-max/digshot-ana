#!/usr/bin/env python3
"""온앤온(ON&ON) — 라운지비(lounge-b.com) 공식몰 브랜드 카테고리(cate_no=42).

- 목록: https://lounge-b.com/product/list.html?cate_no=42&page={n}  (60개/페이지)
- 상세: https://lounge-b.com/product/detail.html?product_no={pn}
        JSON-LD ProductGroup.hasVariant[] 의 size + offers.availability
- Cafe24 봇확인 통과: curl_cffi impersonate="safari17_0"
- 시즌 필터: 상품 코드의 시즌 숫자 [A-Z]{3}6 (2026)만
- 사이즈: S_01/M_02/55/66 → S_*=85, M_*=90, 55=85, 66=90
- 최적할인가(optimum_discount_price)가 판매가보다 낮으면 final_price 로 별도 보관
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from . import common

BRAND_KEY = "onon"
BRAND_NAME = "온앤온"
IMPERSONATE = "safari17_0"

LIST_URL = "https://lounge-b.com/product/list.html?cate_no=42&page={page}"
DETAIL_URL = "https://lounge-b.com/product/detail.html?product_no={pn}"
PAGE_SIZE = 60

_BLOCK_RE = re.compile(r'<li[^>]*id="anchorBoxId_(\d+)"[^>]*>')
_SEASON_2026_RE = re.compile(r"[A-Z]{3}6")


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
        m = re.search(r'<li[^>]*class="[^"]*product_custom[^"]*"[^>]*>(.*?)</li>', block, re.S)
        custom = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        m = re.search(r'<li[^>]*class="[^"]*product_price[^"]*"[^>]*>(.*?)</li>', block, re.S)
        price = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        m = re.search(r'<li[^>]*class="[^"]*optimum_discount_price[^"]*"[^>]*>(.*?)</li>', block, re.S)
        opt = common.won_to_int(common.strip_tags(m.group(1))) if m else None
        rows.append({
            "pn": pn,
            "name": name,
            "price": price,
            "custom": custom,
            "opt": opt,
            "img": img,
            "ym": common.ym_from_url(img),
        })
    return rows


def _family(label: str) -> str:
    """온앤온 사이즈 → 85/90/F 계열. S_01·55=85, M_02·66=90, FREE=프리(F)."""
    if common.is_free_size(label):
        return "F"
    t = re.sub(r"\s+", "", str(label or "")).upper()
    if t in ("55", "S_01") or t.startswith("S_"):
        return "85"
    if t in ("66", "M_02") or t.startswith("M_"):
        return "90"
    return ""


_TAG_ORDER = {"85": 0, "90": 1, "F": 2}


def _detail_in_stock(pn: str) -> List[str]:
    html = common.http_get(DETAIL_URL.format(pn=pn), impersonate=IMPERSONATE)
    if not html:
        return []
    return common.cafe24_in_stock_sizes(html)


def scrape() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for page in range(1, 20):
        html = common.http_get(LIST_URL.format(page=page), impersonate=IMPERSONATE)
        if not html:
            break
        rows = _parse_list(html)
        if not rows:
            break
        items.extend(rows)
        if len(rows) < PAGE_SIZE:
            break
    common.log(f"  [온앤온] 목록 {len(items)}개")

    cands = []
    for it in items:
        price, custom = it["price"], it["custom"]
        if not price or not custom or price >= custom:
            continue
        if not _SEASON_2026_RE.search(it["name"]):
            continue
        cands.append(it)
    common.log(f"  [온앤온] 2026 시즌+할인 후보 {len(cands)}개 → 상세 확인")

    def work(it: Dict[str, Any]) -> None:
        it["in_stock"] = _detail_in_stock(it["pn"])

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
        opt: Optional[int] = it.get("opt")
        final_price = opt if (opt and opt < price) else None
        date = common.ym_to_date(it["ym"]) if it["ym"] else None
        products.append({
            "id": f"onon_{it['pn']}",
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
            "url": f"https://lounge-b.com/product/detail.html?product_no={it['pn']}",
            "img": it["img"],
            "date": date or "",
            "date_precision": "month" if date else "",
        })
    common.log(f"  [온앤온] 최종 {len(products)}개 (85·90·F 재고)")
    return products
