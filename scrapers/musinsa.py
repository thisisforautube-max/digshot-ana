#!/usr/bin/env python3
"""무신사 스탠다드 우먼 — 여성 세일 + 무신사 스탠다드 아울렛 여성 상품.

- 목록(브랜드 세일): api.musinsa.com/api2/dp/v2/plp/goods?brand=musinsastandardwoman&isSale=true...
- 목록(아울렛):     ...?category=107&brand=musinsastandardwoman...  (+ 무신사 스탠다드 아울렛 여성: brand=musinsastandard&gf=F)
- 옵션:  https://goods-detail.musinsa.com/api2/goods/{gid}/options
- 재고:  POST https://goods-detail.musinsa.com/api2/goods/{gid}/options/v2/prioritized-inventories
         (curl_cffi impersonate="chrome110" — 목록은 일반 requests 로도 200)

기준
----
- 정가 대비 판매가 할인율 **40% 이상** (무신사 스탠다드 남성 PWA와 같은 기준 — 30%↑ 는 2,400건 넘어 과다)
- 남성 전용(displayGenderCode == "M") 제외 · 여성(F)·공용(U)만
- 실재고 1개 이상 사이즈: S=85 · M=90 · FREE/F 등 프리·원사이즈=F ·
  바지 숫자 사이즈 24·25·26=85(S), 27·28=90(M)
- 쿠폰: 목록 API couponPrice(또는 finalPrice)가 판매가보다 낮을 때만 final_price
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

from curl_cffi import requests as cr

from . import common

BRAND_KEY = "musinsa"
BRAND_NAME = "무신사 스탠다드 우먼"

SITE = "https://www.musinsa.com"
PRODUCT_URL = "https://www.musinsa.com/products/{gid}"
API_HEADERS = {"Accept": "application/json", "Referer": SITE + "/", "Origin": SITE}

PLP = "https://api.musinsa.com/api2/dp/v2/plp/goods"
WOMAN_SALE_URL = (
    PLP + "?brand=musinsastandardwoman&isSale=true&gf=A&sortCode=DISCOUNT_RATE"
    "&size=60&page=1&caller=FLAGSHIP&countryCode=KR&localeCode=ko-KR"
)
WOMAN_OUTLET_URL = (
    PLP + "?category=107&brand=musinsastandardwoman&gf=A&sortCode=DISCOUNT_RATE"
    "&size=60&page=1&caller=CATEGORY&countryCode=KR&localeCode=ko-KR"
)
STD_OUTLET_WOMEN_URL = (
    PLP + "?category=107&brand=musinsastandard&gf=F&sortCode=DISCOUNT_RATE"
    "&size=60&page=1&caller=CATEGORY&countryCode=KR&localeCode=ko-KR"
)
OPTIONS_URL = "https://goods-detail.musinsa.com/api2/goods/{gid}/options"
INVENTORY_URL = (
    "https://goods-detail.musinsa.com/api2/goods/{gid}/options/v2/prioritized-inventories"
)

MIN_SALE_RATE = 40  # 정가 대비 판매가 할인율 40% 이상
MAX_LIST_PAGES = 120
STOCK_WORKERS = 5

_TAG_ORDER = {"85": 0, "90": 1, "F": 2}

_l = threading.local()


def _sess() -> Any:
    s = getattr(_l, "s", None)
    if s is None:
        s = cr.Session(impersonate="chrome110")
        _l.s = s
    return s


def _norm(s: Any) -> str:
    return re.sub(r"\s+", "", str(s or "")).upper()


def _family(label: str, cat1: str = "") -> str:
    """무신사 사이즈 라벨 → 85/90/F. 숫자(24~28)는 바지에서만 85/90 로 매핑."""
    if common.is_free_size(label):
        return "F"
    n = _norm(label)
    if n in ("S", "85", "55", "085"):
        return "85"
    if n in ("M", "90", "66", "090"):
        return "90"
    if (cat1 or "").strip() == "바지" and re.fullmatch(r"\d{2}", n):
        v = int(n)
        if v in (24, 25, 26):
            return "85"
        if v in (27, 28):
            return "90"
    return ""


def _fetch_list(start_url: str) -> Dict[str, Dict[str, Any]]:
    """목록 API 전체 페이지를 (nextPageUrl 로) 순례해 goodsNo → 항목 dict."""
    out: Dict[str, Dict[str, Any]] = {}
    url = start_url
    for _page in range(MAX_LIST_PAGES):
        data = None
        for attempt in range(4):
            try:
                d = common.http_get(url, kind="json", headers=API_HEADERS, ttl=0,
                                    tries=1, timeout=25.0)
                if isinstance(d, dict) and (d.get("meta") or {}).get("result") == "SUCCESS":
                    data = d.get("data") or {}
                    break
            except Exception:  # noqa: BLE001
                data = None
            time.sleep(1.0 + attempt)
        if data is None:
            break
        rows = data.get("list") or []
        if not rows:
            break
        for it in rows:
            if isinstance(it, dict) and it.get("goodsNo") is not None:
                out[str(it["goodsNo"])] = it
        pag = data.get("pagination") or {}
        if not pag.get("hasNext") or not pag.get("nextPageUrl"):
            break
        url = pag["nextPageUrl"]
    return out


def _check_stock(item: Dict[str, Any]) -> Dict[str, Any]:
    """옵션·재고 API로 타깃 사이즈 실재고 확인 → {'sizes': [(라벨, 태그)], 'error': str}."""
    gid = item["goodsNo"]
    cat1 = str(item.get("displayCategoryDepth1Name") or "")
    res: Dict[str, Any] = {"sizes": [], "error": ""}
    s = _sess()

    d: Optional[Dict[str, Any]] = None
    last = ""
    for attempt in range(3):
        try:
            r = s.get(OPTIONS_URL.format(gid=gid), headers=API_HEADERS, timeout=25)
            if r.status_code == 200:
                d = (r.json() or {}).get("data") or {}
                break
            last = f"options HTTP {r.status_code}"
            if r.status_code == 429:
                time.sleep(2.5 * (attempt + 1))
                continue
            time.sleep(1.0 + attempt)
        except Exception as e:  # noqa: BLE001
            last = repr(e)[:120]
            time.sleep(1.0 + attempt)
    if d is None:
        res["error"] = last or "options failed"
        return res

    basics = d.get("basic") or []
    option_items = d.get("optionItems") or []
    size_basic = None
    for b in basics:
        if any(k in str(b.get("name", "")) for k in ("사이즈", "길이", "기장", "타입", "핏")):
            size_basic = b
            break
    if size_basic is None and basics:
        size_basic = basics[0]
    vals = (size_basic or {}).get("optionValues") or []

    targets: List[Tuple[str, str, Any]] = []  # (표시 라벨, 태그, optionValueNo)
    seen_disp = set()
    for v in vals:
        raw = str(v.get("name") or "").strip()
        fam = _family(raw, cat1)
        if not fam:
            continue
        disp = "F" if fam == "F" else raw
        if disp.upper() in seen_disp:
            continue
        seen_disp.add(disp.upper())
        targets.append((disp, fam, v.get("no")))
    if not targets:
        return res

    hdrs = dict(API_HEADERS)
    hdrs["Referer"] = PRODUCT_URL.format(gid=gid)
    inv_rows = None
    for attempt in range(3):
        try:
            r2 = s.post(INVENTORY_URL.format(gid=gid),
                        json={"optionValueNos": [no for _, _, no in targets]},
                        headers=hdrs, timeout=25)
            if r2.status_code == 200:
                inv_rows = (r2.json() or {}).get("data") or []
                break
            last = f"inventory HTTP {r2.status_code}"
            if r2.status_code == 429:
                time.sleep(2.5 * (attempt + 1))
                continue
            time.sleep(1.0 + attempt)
        except Exception as e:  # noqa: BLE001
            last = repr(e)[:120]
            time.sleep(1.0 + attempt)
    if inv_rows is None:
        res["error"] = last or "inventory failed"
        return res

    # 물류센터별 행 → variant 단위 합침(하나라도 재고 있으면 재고 있음)
    by_variant: Dict[Any, bool] = {}
    for row in inv_rows:
        vid = row.get("productVariantId")
        if vid is None:
            continue
        if not row.get("outOfStock"):
            by_variant[vid] = True
        else:
            by_variant.setdefault(vid, False)

    held: List[Tuple[str, str]] = []
    for disp, fam, vno in targets:
        vids = []
        for oi in option_items:
            if vno in (oi.get("optionValueNos") or []) or any(
                v.get("no") == vno for v in (oi.get("optionValues") or [])
            ):
                vids.append(oi.get("no"))
        if any(by_variant.get(v) for v in vids):
            held.append((disp, fam))

    held.sort(key=lambda x: (_TAG_ORDER.get(x[1], 9), x[0].upper()))
    res["sizes"] = held
    return res


def scrape() -> List[Dict[str, Any]]:
    # 1) 목록 — 무신사 스탠다드 우먼 세일(전체, 아울렛 포함) + 무신사 스탠다드 아울렛 여성
    woman_sale = _fetch_list(WOMAN_SALE_URL)
    woman_outlet = _fetch_list(WOMAN_OUTLET_URL)
    std_outlet = _fetch_list(STD_OUTLET_WOMEN_URL)
    common.log(f"  [무신사] 우먼 세일 {len(woman_sale)}개 · 우먼 아울렛 {len(woman_outlet)}개 · "
               f"무신사 스탠다드 아울렛 여성 {len(std_outlet)}개")

    merged: Dict[str, Dict[str, Any]] = {}
    for gid, it in woman_sale.items():
        merged[gid] = it
    for gid, it in woman_outlet.items():        # 아울렛표시용(세일 목록에 없는 것만 추가)
        merged.setdefault(gid, it)
    for gid, it in std_outlet.items():
        if gid not in merged:
            merged[gid] = it

    cands: List[Dict[str, Any]] = []
    for it in merged.values():
        if it.get("isSoldOut"):
            continue
        if str(it.get("displayGenderCode") or "").upper() == "M":   # 남성 전용 제외
            continue
        try:
            sr = float(it.get("saleRate") or 0)
        except (TypeError, ValueError):
            sr = 0.0
        if sr < MIN_SALE_RATE:
            continue
        old = int(it.get("normalPrice") or 0)
        price = int(it.get("price") or 0)
        if old <= 0 or price <= 0 or price >= old:
            continue
        cands.append(it)
    common.log(f"  [무신사] {MIN_SALE_RATE}%↑ 여성 후보 {len(cands)}개 → 옵션·재고 확인")

    results: Dict[str, Dict[str, Any]] = {}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=STOCK_WORKERS) as ex:
        futs = {ex.submit(_check_stock, it): str(it["goodsNo"]) for it in cands}
        done = 0
        for fut in as_completed(futs):
            gid = futs[fut]
            try:
                results[gid] = fut.result()
            except Exception as e:  # noqa: BLE001
                results[gid] = {"sizes": [], "error": repr(e)[:120]}
            done += 1
            if done % 300 == 0 or done == len(cands):
                common.log(f"  [무신사] 재고 {done}/{len(cands)} · {time.time() - t0:.0f}s")

    products: List[Dict[str, Any]] = []
    for it in cands:
        gid = str(it["goodsNo"])
        held = (results.get(gid) or {}).get("sizes") or []
        if not held:
            continue
        sizes = [disp for disp, _ in held]
        tags = sorted({fam for _, fam in held}, key=lambda x: (_TAG_ORDER.get(x, 9), x))
        old = int(it.get("normalPrice") or 0)
        price = int(it.get("price") or 0)
        final_price: Optional[int] = None
        for k in ("couponPrice", "finalPrice"):
            v = it.get(k)
            try:
                v = int(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                v = None
            if v and 0 < v < price:
                final_price = v if final_price is None else min(final_price, v)
        products.append({
            "id": f"musinsa_{gid}",
            "brand": BRAND_KEY,
            "brand_name": BRAND_NAME,
            "name": common.clean_text(it.get("goodsName")),
            "price": price,
            "old": old,
            "discount": common.pct(old, price),
            "final_price": final_price,
            "final_discount": common.pct(old, final_price) if final_price else None,
            "sizes": sizes,
            "size_tags": tags,
            "url": PRODUCT_URL.format(gid=gid),
            "img": it.get("thumbnail") or "",
            "date": "",
            "date_precision": "",
        })
    n_err = sum(1 for r in results.values() if r.get("error"))
    common.log(f"  [무신사] 최종 {len(products)}개 (85·90·F 재고 · 재고조회 오류 {n_err}개)")
    return products
