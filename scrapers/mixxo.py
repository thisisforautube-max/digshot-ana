#!/usr/bin/env python3
"""미쏘(MIXXO) — 공식몰 mixxo.com 특가(dispLctgNo=2611001181 / dispMctgNo=2611001182).

- 목록 API: https://www.mixxo.com/v1/search/cate/item/api?aggSize=200&aggColor=200
            &aggPrice=200&aggFit=200&dispLctgNo=2611001181&page={n}
            &dispMctgNo=2611001182&size=60&infinity=true
            → data.srchOutCome.item.list[] (60개/페이지, 전부 2026-11~12 최신)
- 옵션 API: https://www.mixxo.com/api/i/items/{itemNo}/lowervends/{lowerVendNo}/options
            (컬러 옵션) → 같은 URL + ?colorOptionNo={itemOptionNo}  (사이즈 옵션, sellPossQty)
- 사이즈: S=85, M=90 · sellPossQty>0 실재고만
- 가격 구분:
    price       = sellprice   (판매가)
    old         = orgSellprice(정가)
    discount    = 정가 대비 판매가 할인율
    final_price = finalDcPrice(쿠폰 반영 최적가) — 판매가보다 낮을 때만 보관
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from . import common

BRAND_KEY = "mixxo"
BRAND_NAME = "미쏘"

LIST_URL = (
    "https://www.mixxo.com/v1/search/cate/item/api"
    "?aggSize=200&aggColor=200&aggPrice=200&aggFit=200"
    "&dispLctgNo=2611001181&page={page}&dispMctgNo=2611001182&size=60&infinity=true"
)
OPTIONS_URL = "https://www.mixxo.com/api/i/items/{itemNo}/lowervends/{lowerVendNo}/options"
IMG_BASE = "https://mixxo-item.elandrs.com/"
ITEM_URL = "https://www.mixxo.com/i/item?itemNo={itemNo}&lowerVendNo={lowerVendNo}"
PAGE_SIZE = 60


def _family(label: str) -> str:
    if common.is_free_size(label):
        return "F"
    t = re.sub(r"\s+", "", str(label or "")).upper()
    if t == "S":
        return "85"
    if t == "M":
        return "90"
    return ""


_TAG_ORDER = {"85": 0, "90": 1, "F": 2}


def _sold_out(x: Dict[str, Any]) -> bool:
    if str(x.get("saleStatus") or "").upper() == "SOLD_OUT":
        return True
    for k in ("soldOutYn", "unavailableYn", "upcomingYn", "sellEndYn", "discontinuedYn"):
        if str(x.get(k) or "N").upper() == "Y":
            return True
    if str(x.get("itemSellPossYn") or "Y").upper() == "N":
        return True
    return False


def _extract_list(data: Any) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    if not isinstance(data, dict) or str(data.get("resultCode")) != "200":
        return [], None
    d = data.get("data") or {}
    soc = d.get("srchOutCome") or {}
    item = soc.get("item") if isinstance(soc, dict) else None
    if isinstance(item, dict):
        lst = item.get("list")
        total = item.get("total")
        return ([x for x in lst if isinstance(x, dict)] if isinstance(lst, list) else []), total
    # 예외 응답 형태: data.list[]
    lst = d.get("list") if isinstance(d, dict) else None
    total = d.get("total") if isinstance(d, dict) else None
    if isinstance(lst, list):
        return [x for x in lst if isinstance(x, dict)], total
    return [], None


def _options(item_no: str, lower_vend_no: str, color_option_no: Optional[str] = None):
    """옵션 API → (optionType, options[list]). 실패 시 ('', [])."""
    url = OPTIONS_URL.format(itemNo=item_no, lowerVendNo=lower_vend_no)
    if color_option_no:
        url += f"?colorOptionNo={color_option_no}"
    data = common.http_get(url, kind="json")
    if not isinstance(data, dict) or str(data.get("resultCode")) != "200":
        return "", []
    d = data.get("data") or {}
    opts = d.get("options")
    if not isinstance(opts, list):
        return "", []
    return str(d.get("optionType") or ""), [o for o in opts if isinstance(o, dict)]


def _in_stock_sizes(x: Dict[str, Any]) -> List[str]:
    item_no = str(x.get("itemNo") or "")
    lower_vend_no = str(x.get("lowerVendNo") or "")
    if not item_no or not lower_vend_no:
        return []
    first_type, first = _options(item_no, lower_vend_no)
    if not first:
        return []

    qty: Dict[str, int] = {}

    def add_size_opts(opts: List[Dict[str, Any]]) -> None:
        for o in opts:
            nm = common.clean_text(o.get("itemOptionName"))
            if not nm:
                continue
            try:
                q = int(o.get("sellPossQty") or 0)
            except (TypeError, ValueError):
                q = 0
            qty[nm] = qty.get(nm, 0) + max(0, q)

    if first_type.upper() == "SIZE":
        add_size_opts(first)
    else:
        for c in first:
            cno = str(c.get("itemOptionNo") or "")
            if not cno:
                continue
            _, size_opts = _options(item_no, lower_vend_no, cno)
            add_size_opts(size_opts)

    return [nm for nm, q in qty.items() if q > 0]


def scrape() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    total: Optional[int] = None
    for page in range(1, 30):
        data = common.http_get(LIST_URL.format(page=page), kind="json")
        rows, t = _extract_list(data)
        if t and total is None:
            total = int(t)
        if not rows:
            break
        items.extend(rows)
        if total and len(items) >= total:
            break
        if len(rows) < PAGE_SIZE:
            break
    common.log(f"  [미쏘] 목록 {len(items)}개 (total={total})")

    cands = []
    for x in items:
        if _sold_out(x):
            continue
        old = int(x.get("orgSellprice") or 0)
        price = int(x.get("sellprice") or 0)
        if old <= 0 or price <= 0 or price >= old:
            continue
        cands.append(x)
    common.log(f"  [미쏘] 판매중+할인 후보 {len(cands)}개 → 옵션 확인")

    def work(x: Dict[str, Any]) -> None:
        x["_in_stock"] = _in_stock_sizes(x)

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(work, cands))

    products: List[Dict[str, Any]] = []
    for x in cands:
        in_stock = x.get("_in_stock") or []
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
        picked.sort(key=lambda t: (_TAG_ORDER.get(t[1], 9), t[0].upper()))
        sizes = [s for s, _ in picked]
        tags = sorted({b for _, b in picked}, key=lambda v: (_TAG_ORDER.get(v, 9), v))

        old = int(x.get("orgSellprice") or 0)
        price = int(x.get("sellprice") or 0)
        final_raw = x.get("finalDcPrice")
        final_price: Optional[int] = int(final_raw) if final_raw not in (None, "") else None
        if final_price is not None and final_price >= price:
            final_price = None
        item_no = str(x.get("itemNo") or "")
        lower_vend_no = str(x.get("lowerVendNo") or "")
        img_path = str(x.get("representImagePath") or "").lstrip("/")
        img = (IMG_BASE + img_path) if img_path else ""
        products.append({
            "id": f"mixxo_{item_no}",
            "brand": BRAND_KEY,
            "brand_name": BRAND_NAME,
            "name": common.clean_text(x.get("itemName")),
            "price": price,
            "old": old,
            "discount": common.pct(old, price),
            "final_price": final_price,
            "final_discount": common.pct(old, final_price) if final_price else None,
            "sizes": sizes,
            "size_tags": tags,
            "url": ITEM_URL.format(itemNo=item_no, lowerVendNo=lower_vend_no),
            "img": img,
            "date": common.iso_date_from_ts(x.get("sellStartTs")) or "",
            "date_precision": "day",
        })
    common.log(f"  [미쏘] 최종 {len(products)}개 (85·90·F 재고)")
    return products
