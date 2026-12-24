#!/usr/bin/env python3
"""잇미샤(it MICHAA) — 시선인터내셔널 공식몰 sisun.com `ITMICHAA` 아울렛.

- 목록: https://sisun.com/ITMICHAA/shop/list?menu=ALL&upper_cate_code=2117&ithrCd=&pageNo={n}&ord_div=new
        (50행/페이지 · 서버렌더 HTML · 2026-12-24 기준 전체 1,166행 = goods_code 689개)
        같은 goods_code 도 컬러별로 한 행씩 나오므로 goods_code 로 합친다.
- 옵션/재고: GET https://sisun.com/shop/coordination/option.do?goods_code={code}
        → goodsOptionList[] {goodsCode, goodsColor, goodsSize, limitQty}
        (같은 상품에 묶인 컬러·goods_code 들의 사이즈와 잔여수량 limitQty>0 를 한 번에 준다)
- 상세: https://sisun.com/ITMICHAA/shop/view?goods_code={code}&goods_color={color}
        → 제조연월 · 정가(origin) · 쿠폰 전 판매가(supplyAmt) · 공개 쿠폰 적용 최대혜택가(high_amt)

기준
----
- 공식몰 ITMICHAA 아울렛(2117)만 사용 (패션24·하프클럽 등 외부 이월몰 제외)
- **제조연월 2026.01 이후만** — 목록에 붙은 25' 시즌오프 등 오래된 재고 제외.
  제조연월이 없는 잡화(스카프·머플러·가방 등)는 확인 불가로 제외.
- 사이즈: `5(55)`=85 · `6(66)`=90 · `F(FREE)`=F  /  `4(44)`·`7(77)` 제외, 신발 `4(235)`·`5(240)`·`6(245)` 제외
  · 옵션 API 의 limitQty>0(실재고)만 · 카드 표기는 55 / 66 / F
- 쿠폰: 상세에 공개된 다운로드 쿠폰(전상품 10% · 아울렛 시즌오프 +10%/+20% · 한겨울특가 · 온라인단독 등)을
  적용한 **최대혜택가**(high_amt)가 쿠폰 전 판매가(supplyAmt)보다 낮으면 `final_price`(쿠폰가)로 별도 표기.
  개인 전용 쿠폰은 보지 않는다.
- 같은 이름·같은 가격(정가)의 상품이 goods_code 만 다르게(리오더·다른 컬러) 중복 등록되어 있어
  이름+판매가+정가가 같으면 제조연월이 가장 최신인 것 하나로 합친다.
- 목록·상세에 판매개시일이 없어 `date` 는 비운다.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from . import common

BRAND_KEY = "itmichaa"
BRAND_NAME = "잇미샤"

BASE = "https://sisun.com"
LIST_URL = BASE + "/ITMICHAA/shop/list?menu=ALL&upper_cate_code=2117&ithrCd=&pageNo={page}&ord_div=new"
OPTION_URL = BASE + "/shop/coordination/option.do?goods_code={code}"
VIEW_URL = BASE + "/ITMICHAA/shop/view?goods_code={code}&goods_color={color}&ithrCd=&upper_cate_code=2117"
MIN_MADE = "2026.01"  # 제조연월 2026.01 이후(2026년 생산분)만
MAX_PAGES = 40
WORKERS = 5

_TAG_ORDER = {"85": 0, "90": 1, "F": 2}

_BLOCK_RE = re.compile(
    r'<input type="hidden" class="goods-code" value="([^"]+)"\s*/>\s*<input type="hidden" value="([^"]*)"\s*/>'
)
_TOTAL_RE = re.compile(r'item_list_total">Total\s*<span>(\d+)')
_NAME_RE = re.compile(r'class="pdt_name_main">(.*?)</span>', re.S)
_PRICE_RE = re.compile(r'class="pdt_price_main">\s*([\d,]+)')
_OLD_RE = re.compile(r'<del>([\d,]+)</del>')
_DISC_RE = re.compile(r'<span>(\d+)%</span>')
_IMG_RE = re.compile(r'<div class="img_wrap"[^>]*>.*?<img\s+src="([^"]+)"', re.S)
_HREF_RE = re.compile(r'<a href="(/ITMICHAA/shop/view[^"]+)">\s*<img', re.S)

_MADE_RE = re.compile(r'제조연월</span>\s*<span class="pdp_info_row__value">(.*?)</span>', re.S)
_ORIGIN_RE = re.compile(r'<span class="origin">([\d,]+)원</span>')
_CURRENT_RE = re.compile(r'<span class="current">([\d,]+)원</span>')
_SALE_RE = re.compile(
    r'<div class="sale"\s+supplyAmt="(\d+)"\s+high_amt="(\d+)"\s+curPrice="(\d+)"\s+lowPrice="(\d+)"'
)
_COUPON_RE = re.compile(r'couponNm="([^"]+)"')

def _get_json(url: str, limiter: Optional[common.RateLimiter] = None) -> Optional[Dict[str, Any]]:
    """옵션 API는 GET 으로도 JSON 을 준다 (common.http_get · 3시간 캐시)."""
    res = common.http_get(url, limiter=limiter, kind="json", tries=3, timeout=30.0,
                          headers={"Referer": BASE + "/ITMICHAA/", "Accept": "application/json"})
    return res if isinstance(res, dict) else None


def _size_family(label: Any) -> Tuple[str, str]:
    """잇미샤 사이즈 라벨 → (계열 85/90/F, 카드 표기).

    `5(55)`→(85, 55) · `6(66)`→(90, 66) · `F(FREE)`→(F, F) · 그 외(4(44), 7(77), 신발 4(235)…)는 ("", "").
    """
    s = common.clean_text(label).upper()
    if not s:
        return "", ""
    if common.is_free_size(s) or "FREE" in s:
        return "F", "F"
    m = re.fullmatch(r"(\d+)\s*\((\d{2,3})\)", s)
    if not m:
        return "", ""
    n = m.group(2)
    if n in ("55", "85"):
        return "85", "55"
    if n in ("66", "90"):
        return "90", "66"
    return "", ""


def _parse_list(html: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    parts = _BLOCK_RE.split(html or "")
    for i in range(1, len(parts) - 2, 3):
        code, udt, block = parts[i].strip(), parts[i + 1].strip(), parts[i + 2]
        block = block.split('<input type="hidden" class="goods-code"')[0]
        if 'class="pdt_list_box"' not in block:
            continue
        m = _NAME_RE.search(block)
        name = common.clean_text(common.strip_tags(m.group(1))) if m else ""
        if not code or not name:
            continue
        m = _PRICE_RE.search(block)
        price = common.won_to_int(m.group(1)) if m else None
        m = _OLD_RE.search(block)
        old = common.won_to_int(m.group(1)) if m else None
        m = _DISC_RE.search(block)
        disc = int(m.group(1)) if m else None
        m = _IMG_RE.search(block)
        img = m.group(1).strip() if m else ""
        if img.startswith("//"):
            img = "https:" + img
        m = _HREF_RE.search(block)
        href = (m.group(1).replace("&amp;", "&").strip() if m else "")
        cm = re.search(r"goods_color=(\d+)", href)
        color = cm.group(1) if cm else ""
        rows.append({
            "code": code, "udt": udt, "name": name, "price": price, "old": old,
            "disc": disc, "img": img, "href": href, "color": color,
        })
    return rows


def _parse_detail(html: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"made": "", "origin": None, "current": None, "sale": None, "coupons": []}
    if not html:
        return out
    m = _MADE_RE.search(html)
    if m:
        out["made"] = common.clean_text(common.strip_tags(m.group(1)))
    m = _ORIGIN_RE.search(html)
    if m:
        out["origin"] = common.won_to_int(m.group(1))
    m = _CURRENT_RE.search(html)
    if m:
        out["current"] = common.won_to_int(m.group(1))
    m = _SALE_RE.search(html)
    if m:
        out["sale"] = tuple(int(x) for x in m.groups())  # supplyAmt, high_amt, curPrice, lowPrice
    out["coupons"] = sorted(set(_COUPON_RE.findall(html)))
    return out


def scrape() -> List[Dict[str, Any]]:
    limiter = common.RateLimiter(0.04)

    # 1) 아울렛 목록 전체 (신상품순)
    total = None
    list_rows: List[Dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        html = common.http_get(LIST_URL.format(page=page), limiter=limiter)
        if not html:
            break
        if total is None:
            mt = _TOTAL_RE.search(html)
            if mt:
                total = int(mt.group(1))
        rows = _parse_list(html)
        if not rows:
            break
        list_rows.extend(rows)
        if total is not None and len(list_rows) >= total:
            break
        if len(rows) < 48:
            break
    common.log(f"  [잇미샤] 아울렛 목록 {len(list_rows)}행 (사이트 표기 {total if total is not None else '?'}개)")

    # goods_code 로 합치기 (컬러별로 여러 행)
    items: Dict[str, Dict[str, Any]] = {}
    for r in list_rows:
        it = items.get(r["code"])
        if it is None:
            items[r["code"]] = {
                "code": r["code"], "name": r["name"], "list_price": r["price"], "old": r["old"],
                "disc": r["disc"], "img": r["img"], "href": r["href"], "color": r["color"],
                "colors": [r["color"]] if r["color"] else [],
            }
        elif r["color"] and r["color"] not in it["colors"]:
            it["colors"].append(r["color"])
    common.log(f"  [잇미샤] goods_code {len(items)}개")

    codes = list(items.keys())

    # 2) 옵션·재고 API (goods_code 별 → 묶인 컬러·goods_code 전부)
    def opt_work(code: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        return code, _get_json(OPTION_URL.format(code=code), limiter)

    options: Dict[str, List[Dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for code, res in ex.map(opt_work, codes):
            if isinstance(res, dict) and res.get("result") == "success":
                options[code] = res.get("goodsOptionList") or []
    common.log(f"  [잇미샤] 옵션 API 성공 {len(options)}/{len(codes)}")

    # 같은 상품에 묶인 goods_code(컬러 코드)끼리 그룹화
    groups: Dict[Any, List[str]] = {}
    for code in codes:
        opts = options.get(code) or []
        if not opts:
            continue
        sig = frozenset((str(o.get("goodsCode") or ""), str(o.get("goodsColor") or "")) for o in opts)
        groups.setdefault(sig, []).append(code)

    # 3) 재고 있는 85/90/F 사이즈만 추린 그룹 → 상세 확인
    cands: List[Dict[str, Any]] = []
    for sig, gcodes in groups.items():
        gcodes = sorted(gcodes)
        rep = gcodes[0]
        labels: Dict[str, str] = {}
        tags = set()
        for o in options.get(rep) or []:
            try:
                qty = int(o.get("limitQty") or 0)
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                continue
            fam, disp = _size_family(o.get("goodsSize"))
            if not fam:
                continue
            tags.add(fam)
            labels.setdefault(fam, disp)
        if not tags:
            continue
        cands.append({
            "codes": gcodes, "rep": rep, "tags": sorted(tags, key=lambda x: _TAG_ORDER.get(x, 9)),
            "labels": labels,
        })
    common.log(f"  [잇미샤] 85·90·F 재고 그룹 {len(cands)}개 → 상세 확인")

    def detail_work(c: Dict[str, Any]) -> None:
        it = items[c["rep"]]
        color = it["color"] or (it["colors"][0] if it["colors"] else "")
        url = VIEW_URL.format(code=c["rep"], color=color)
        html = common.http_get(url, limiter=limiter)
        c["detail"] = _parse_detail(html or "")

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(detail_work, cands))

    # 4) 제조연월 2026.01 이후 + 가격 계산
    picked: List[Dict[str, Any]] = []
    n_old = n_nomade = 0
    for c in cands:
        d = c.get("detail") or {}
        made = d.get("made") or ""
        if not re.fullmatch(r"20\d{2}\.\d{2}", made):
            n_nomade += 1
            continue
        if made < MIN_MADE:
            n_old += 1
            continue
        it = items[c["rep"]]
        origin = d.get("origin")
        current = d.get("current")
        sale = d.get("sale")
        price: Optional[int] = None
        final_price: Optional[int] = None
        if sale and sale[0] > 0:
            sup, high = sale[0], sale[1]
            price = sup
            if high and high < sup:
                final_price = high
        elif current:
            price = current
        if not price or price <= 0:
            price = it.get("list_price")
            final_price = None
        if not price or price <= 0:
            continue
        if final_price is not None and final_price >= price:
            final_price = None
        old = origin if (origin and origin > price) else None
        # 목록의 정가가 더 크면 보완 (상세에 origin 이 없을 때만)
        if old is None and it.get("old") and it["old"] > price and not origin:
            old = it["old"]
        discount = common.pct(old, price) if old else None
        final_discount = common.pct(origin or old, final_price) if (final_price and (origin or old)) else None
        picked.append({
            "code": c["rep"], "codes": c["codes"], "name": it["name"], "price": price,
            "old": old, "origin": origin, "discount": discount,
            "final_price": final_price, "final_discount": final_discount,
            "tags": c["tags"], "labels": [c["labels"][t] for t in c["tags"] if t in c["labels"]],
            "made": made, "img": it["img"], "href": it["href"], "color": it["color"],
            "coupons": d.get("coupons") or [],
        })
    common.log(f"  [잇미샤] 제조연월 {MIN_MADE}↑ {len(picked)}개 (제외: 오래된 제조 {n_old} · 제조연월 없음 {n_nomade})")

    # 5) 같은 이름·판매가·정가 중복(리오더·다른 컬러 코드) 합치기 → 제조연월 최신 것 대표
    merged: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
    for p in picked:
        merged.setdefault((p["name"], p["price"], p["old"]), []).append(p)

    products: List[Dict[str, Any]] = []
    n_dup = 0
    for key, ps in merged.items():
        ps.sort(key=lambda x: (x["made"], x["code"]), reverse=True)
        rep = ps[0]
        n_dup += len(ps) - 1
        tags = set()
        labels: Dict[str, str] = {}
        for p in ps:
            for t, l in zip(p["tags"], p["labels"]):
                tags.add(t)
                labels.setdefault(t, l)
        ordered = sorted(tags, key=lambda x: _TAG_ORDER.get(x, 9))
        pid = f"itmichaa_{rep['code']}"
        url = VIEW_URL.format(code=rep["code"], color=rep["color"] or "008")
        img = rep["img"]
        if not img:
            for q in ps:
                if q["img"]:
                    img = q["img"]
                    break
        products.append({
            "id": pid,
            "brand": BRAND_KEY,
            "brand_name": BRAND_NAME,
            "name": rep["name"],
            "price": rep["price"],
            "old": rep["origin"] or rep["old"],
            "discount": rep["discount"],
            "final_price": rep["final_price"],
            "final_discount": rep["final_discount"],
            "sizes": [labels[t] for t in ordered if t in labels],
            "size_tags": ordered,
            "url": url,
            "img": img,
            "date": "",
            "date_precision": "",
        })
    common.log(f"  [잇미샤] 중복 이름+가격 병합 {n_dup}건 → 최종 {len(products)}개 (85·90·F 재고 · {MIN_MADE}↑)")
    return products
