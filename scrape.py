#!/usr/bin/env python3
"""👗 디그샷 ANA — 여성 성인 옷 85·90·F(프리) 세일 7곳 통합 수집 스크립트

브랜드별 수집 모듈(scrapers/*.py)을 독립 실행해 한 곳이 실패해도 나머지는 살아남게 하고,
85·90 계열 또는 프리/원사이즈(F) 재고가 1개 이상 있는 할인 상품만 모아 data.json / prev_day_snapshot.json / thumbs/ 를 만든다.

사용
----
    python3 scrape.py                  # data.json 갱신 (prev_day_snapshot.json 은 유지)
    python3 scrape.py --finalize-day   # + prev_day_snapshot.json 을 이번 수집본으로 갱신
    python3 scrape.py --only spao,mixxo   # 특정 브랜드만 (개발용)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scrapers import common, itmichaa, mixxo, musinsa, onon, roem, sistina, spao  # noqa: E402
from scrapers.common import (  # noqa: E402
    KST, THUMB_DIR, compute_specials, log, make_snapshot, prune_thumbs, snapshot_map,
)

# (모듈, key, 표시 이름, 정렬 순서)
MODULES = [
    (sistina, "sistina", "시스티나"),
    (roem, "roem", "로엠"),
    (onon, "onon", "온앤온"),
    (spao, "spao", "스파오"),
    (mixxo, "mixxo", "미쏘"),
    (musinsa, "musinsa", "무신사 스탠다드 우먼"),
    (itmichaa, "itmichaa", "잇미샤"),
]

BRAND_ORDER = [m[1] for m in MODULES]
BRAND_NAME = {m[1]: m[2] for m in MODULES}

CRITERIA = {
    "common": "여성 85·90 계열 사이즈(85·085·088·090·55·66·S·M·S_01·M_02) 또는 프리/원사이즈(FREE·F·ONE SIZE·OS·프리·원사이즈·단일) 중 실재고 1개 이상인 할인(정가>판매가) 상품만 · 카드의 사이즈 칩은 재고 있는 사이즈만 표기(수량 숫자 미표기 · 프리/원사이즈는 F로 표기) · 할인율은 정가 대비 판매가 기준이며 쿠폰·최적가가 더 낮으면 별도 표기",
    "sistina": "IDFmall 본선(cate_no=219) · 업로드 2026-08~12만 · 사이즈 55=85·66=90·프리(FREE)=F · 상세 JSON-LD InStock만 · 상세 최적할인가(공개 다운로드 쿠폰 반영)=쿠폰가로 별도 표기 · 날짜는 업로드 월(일은 1일로 표기) · 패밀리세일(family.idfmall.co.kr, 입장코드 IDF, 2026-12-27 마감 · 별도 가입·일반몰 쿠폰/마일리지 미적용)은 시스티나 특가(4016)+SISTINA 신상품(219)에서 업로드 월 제한 없이 할인 중·85/90/F 재고만 수집해 '패밀리세일' 딱지로 구분",
    "roem": "로엠 세일(/category/sale/4683/) · 업로드 2026-08↑만 · 사이즈 085=85·088·090=90·프리(FREE)=F · JSON-LD InStock만 · 상세 최적할인가(공개 다운로드 쿠폰 반영)=쿠폰가로 별도 표기 · 날짜는 업로드 월(일은 1일로 표기)",
    "onon": "라운지비 온앤온(cate_no=42) · 2026 시즌코드만 · 사이즈 S_01·55=85·M_02·66=90·프리(FREE)=F · JSON-LD InStock만 · 최적할인가는 쿠폰가로 별도 표기 · 날짜는 업로드 월(일은 1일로 표기)",
    "spao": "스파오 기간할인 우먼(2605000005) · 판매개시 2026-08↑만 · 사이즈 S=85·M=90·FREE=F 실재고(sellPossQty>0) · 판매가(sellprice)와 쿠폰 최적가(finalDcPrice) 구분 · 날짜는 판매개시일",
    "mixxo": "미쏘 특가(전부 2026-11~12 최신) · 판매중 · 사이즈 S=85·M=90·FREE=F 실재고(sellPossQty>0) · 판매가(sellprice)와 쿠폰 최적가(finalDcPrice) 구분 · 날짜는 판매개시일",
    "musinsa": "무신사 스탠다드 우먼 세일(브랜드 musinsastandardwoman) + 무신사 스탠다드 아울렛 여성(category=107) · 할인율 40%↑ · 여성·공용만(남성 전용 제외) · 사이즈 S=85·M=90·FREE=F · 바지 숫자 24·25·26=85, 27·28=90 실재고 · 쿠폰(couponPrice·finalPrice)가 판매가보다 낮으면 별도 표기 · 날짜는 목록 API에 없음",
    "itmichaa": "시선인터내셔널 공식몰 sisun.com ITMICHAA 아울렛(상위카테고리 2117) · 제조연월 2026.01 이후만(25' 시즌오프 등 오래된 재고·제조연월 없는 잡화 제외) · 사이즈 5(55)=85·6(66)=90·F(FREE)=F (4(44)·7(77)·신발 사이즈 제외 · 카드 표기는 55·66·F) · 옵션 API limitQty>0 실재고 · 상세 공개 다운로드 쿠폰(전상품 10%·아울렛 시즌오프 +10/+20% 등) 반영 최대혜택가=쿠폰가로 별도 표기 · 같은 이름·가격 중복 등록(리오더·다른 컬러)은 제조연월 최신 것 하나로 병합 · 판매개시일 미제공(날짜 없음)",
}


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        log(f"  [warn] {path.name} 읽기 실패: {e}")
        return None


def _normalize(p: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    """브랜드 모듈 반환값을 공통 스키마로 정리."""
    try:
        pid = str(p.get("id") or "").strip()
        name = common.clean_text(p.get("name"))
        price = int(p.get("price") or 0)
        if not pid or not name or price <= 0:
            return None
        old = p.get("old")
        old = int(old) if old is not None and int(old) > price else None
        disc = p.get("discount")
        if disc is None and old:
            disc = common.pct(old, price)
        if disc is not None:
            disc = round(float(disc), 1)
        final_price = p.get("final_price")
        if final_price is not None:
            final_price = int(final_price)
            if final_price >= price:
                final_price = None
        final_disc = p.get("final_discount")
        if final_disc is None and final_price and old:
            final_disc = common.pct(old, final_price)
        if final_disc is not None:
            final_disc = round(float(final_disc), 1)
        sizes = list(p.get("sizes") or [])
        tags = list(p.get("size_tags") or [])
        tags = [t for t in ("85", "90", "F") if t in tags]
        if not tags:
            return None
        date = str(p.get("date") or "")
        if date and len(date) != 10:
            date = ""
        out = {
            "id": pid,
            "brand": key,
            "brand_name": BRAND_NAME.get(key, p.get("brand_name") or key),
            "name": name,
            "price": price,
            "old": old,
            "discount": disc,
            "saving": (old - price) if old else None,
            "final_price": final_price,
            "final_discount": final_disc,
            "sizes": sizes,
            "size_tags": tags,
            "url": p.get("url") or "",
            "img": p.get("img") or "",
            "thumb": f"thumbs/{pid}.jpg",
            "date": date,
            "date_precision": p.get("date_precision") or "",
        }
        if p.get("family_sale"):
            out["family_sale"] = True
            out["sale_label"] = p.get("sale_label") or "패밀리세일"
            out["sale_code"] = p.get("sale_code") or ""
            out["sale_end"] = p.get("sale_end") or ""
        return out
    except Exception as e:  # noqa: BLE001
        log(f"  [normalize err] {p.get('id')} {e}")
        return None


# ---------------------------------------------------------------------------
# 특이사항 '추가됨' 시각 (specials_updated_at)
# ---------------------------------------------------------------------------
SPECIAL_ADDED_CATS = ("new", "drops", "ups", "rises", "coupons")


def specials_added_keys(specials: Optional[Dict[str, Any]]) -> set:
    """'추가' 성격의 특이사항(신규·인하·인상·쿠폰) 항목 식별 키 집합. 품절(gone)은 제외."""
    keys = set()
    if not isinstance(specials, dict):
        return keys
    for cat in SPECIAL_ADDED_CATS:
        items = specials.get(cat)
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            ident = None
            for f in ("code", "id", "asin", "no", "goodsNo", "name"):
                if it.get(f) not in (None, ""):
                    ident = str(it.get(f))
                    break
            if ident is not None:
                keys.add(f"{cat}:{ident}")
    return keys


def specials_updated_at_for(
    specials: Dict[str, Any],
    old_data: Optional[Dict[str, Any]],
    prev_label_now: str,
    now: datetime,
) -> str:
    """특이사항 상단 '추가됨' 한 줄에 쓸 시각 (KST 'YYYY-MM-DD HH:MM KST').

    - 직전 data.json과 같은 전일 스냅샷 주기(prev_label 동일)에서 추가 특이사항 키가
      새로 생기지 않았으면 직전 specials_updated_at을 유지한다.
    - 새 항목(신규·추가 인하·인상·쿠폰)이 하나라도 새로 생기면 지금 수집 시각으로 갱신한다.
    - 추가 특이사항이 없으면 빈 문자열(화면에서 줄을 그리지 않음).
    """
    cur = specials_added_keys(specials)
    if not cur:
        return ""
    old = old_data if isinstance(old_data, dict) else {}
    same_cycle = str(old.get("prev_label") or "") == str(prev_label_now or "")
    old_keys = specials_added_keys(old.get("specials")) if same_cycle else set()
    prev_stamp = str(old.get("specials_updated_at") or "").strip() if same_cycle else ""
    stamp = now.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")
    if cur - old_keys:
        return stamp
    return prev_stamp or stamp


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="👗 디그샷 ANA — 여성 85·90 세일 통합 수집")
    ap.add_argument("--finalize-day", action="store_true",
                    help="prev_day_snapshot.json 을 이번 수집본으로 갱신(매일 18시 최종 실행용)")
    ap.add_argument("--only", default="", help="쉼표로 구분한 브랜드 key 만 수집 (개발용)")
    ap.add_argument("--no-thumbs", action="store_true", help="썸네일 다운로드 생략")
    ap.add_argument("--out-dir", default=str(ROOT))
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    data_path = out_dir / "data.json"
    prev_path = out_dir / "prev_day_snapshot.json"

    now = datetime.now(KST)
    log(f"[digshot-ana] collect start {now:%Y-%m-%d %H:%M:%S} KST (finalize={args.finalize_day})")

    prev_snap = _load_json(prev_path)
    prev_products = snapshot_map(prev_snap)
    p_label = (prev_snap or {}).get("label") or ""
    # 직전 data.json — specials_updated_at(특이사항 추가 시각) 유지·비교용
    old_data = _load_json(data_path)

    only = [x.strip() for x in args.only.split(",") if x.strip()]
    products: List[Dict[str, Any]] = []
    warnings: List[str] = []
    brand_counts: Dict[str, int] = {}
    by_brand_notes: Dict[str, Any] = {}
    t_all = time.time()

    for mod, key, label in MODULES:
        if only and key not in only:
            continue
        t0 = time.time()
        try:
            res = mod.scrape()
            n_in = len(res)
            n_ok = 0
            for p in res:
                q = _normalize(p, key)
                if q:
                    products.append(q)
                    n_ok += 1
            brand_counts[key] = n_ok
            by_brand_notes[key] = {
                "name": label,
                "count": n_ok,
                "scraped": n_in,
                "seconds": round(time.time() - t0, 1),
            }
            log(f"== {label}: {n_ok}개 (수집 {n_in}개 · {time.time() - t0:.0f}s)")
        except Exception as e:  # noqa: BLE001
            msg = f"{label}: 수집 실패 — {repr(e)[:160]}"
            warnings.append(msg)
            brand_counts[key] = 0
            by_brand_notes[key] = {"name": label, "count": 0, "error": repr(e)[:160],
                                   "seconds": round(time.time() - t0, 1)}
            log(f"!! {msg}")
            log(traceback.format_exc(limit=2))

    if not only:
        for k in BRAND_ORDER:
            if k not in brand_counts:
                warnings.append(f"{BRAND_NAME[k]}: 수집 결과 없음")
        for h in common.blocked_hosts():
            warnings.append(f"{h}: Cafe24 봇확인(challenge) 감지 — 이번 실행에서 수집 중단")

    # 중복 id 제거
    seen = set()
    uniq_products: List[Dict[str, Any]] = []
    for p in products:
        if p["id"] in seen:
            continue
        seen.add(p["id"])
        uniq_products.append(p)
    products = uniq_products

    # 정렬: 할인율 높은순 → 가격 낮은순 → id
    products.sort(key=lambda p: (
        0 if p.get("discount") is not None else 1,
        -(p.get("discount") or 0), p["price"], p["id"],
    ))

    # 특이사항 (직전 최종 스냅샷 대비 누적)
    sp_new, sp_drops, sp_ups, sp_gone = compute_specials(products, prev_products, prev_snap)

    # 썸네일
    if not args.no_thumbs:
        log("[썸네일] 확보 중…")
        t0 = time.time()

        def th_work(p: Dict[str, Any]) -> None:
            ok = common.save_thumb(p["id"], p.get("img") or "", ua=common.UA_DESKTOP)
            if not ok:
                p["thumb"] = ""
            elif not (THUMB_DIR / f"{p['id']}.jpg").exists():
                p["thumb"] = ""

        todo = [p for p in products if p.get("img")]
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(th_work, todo))
        for p in products:
            if p.get("thumb") and not (THUMB_DIR / f"{p['id']}.jpg").exists():
                p["thumb"] = ""
        for g in sp_gone:
            if g.get("thumb") and not (THUMB_DIR / f"{Path(g['thumb']).name}").exists():
                g["thumb"] = ""
        n_have = sum(1 for p in products if p.get("thumb"))
        log(f"  썸네일 {n_have}/{len(products)}개 ({time.time() - t0:.0f}s)")

    counts = {
        "total": len(products),
        "by_brand": {k: brand_counts.get(k, 0) for k in BRAND_ORDER},
        "with85": sum(1 for p in products if "85" in (p.get("size_tags") or [])),
        "with90": sum(1 for p in products if "90" in (p.get("size_tags") or [])),
        "withF": sum(1 for p in products if "F" in (p.get("size_tags") or [])),
        "both": sum(1 for p in products if {"85", "90"} <= set(p.get("size_tags") or [])),
        "onlyF": sum(1 for p in products if set(p.get("size_tags") or []) == {"F"}),
        "discount_known": sum(1 for p in products if p.get("discount") is not None),
        "final_offers": sum(1 for p in products if p.get("final_price")),
        "withThumb": sum(1 for p in products if p.get("thumb")),
        "family_sale": sum(1 for p in products if p.get("family_sale")),
        "new": len(sp_new),
        "drops": len(sp_drops),
        "ups": len(sp_ups),
        "gone": len(sp_gone),
    }
    payload = {
        "schema": 1,
        "app": "디그샷 ANA",
        "generated_at": f"{now:%Y-%m-%d %H:%M} KST",
        "generated_at_iso": now.isoformat(timespec="seconds"),
        "prev_label": p_label or f"{now.month}/{now.day} {now:%H:%M} 최종",
        "count": len(products),
        "counts": counts,
        "brands": [{"key": k, "name": BRAND_NAME[k], "count": brand_counts.get(k, 0)} for k in BRAND_ORDER],
        "criteria": CRITERIA,
        "warnings": warnings,
        "brand_stats": by_brand_notes,
        "specials_updated_at": specials_updated_at_for(
            {"new": sp_new, "drops": sp_drops, "ups": sp_ups, "gone": sp_gone},
            old_data, p_label or f"{now.month}/{now.day} {now:%H:%M} 최종", now),
        "specials": {"new": sp_new, "drops": sp_drops, "ups": sp_ups, "gone": sp_gone},
        "products": products,
    }
    data_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"data.json 저장: {counts['total']}개 · 85 {counts['with85']} · 90 {counts['with90']} · "
        f"F {counts['withF']}(F만 {counts['onlyF']}) · "
        f"둘다 {counts['both']} · 쿠폰가 {counts['final_offers']} · 신규 {counts['new']} · "
        f"인하 {counts['drops']} · 인상 {counts['ups']} · 품절 {counts['gone']} · 패밀리세일 {counts['family_sale']}")

    # 스냅샷: 첫 실행이거나 --finalize-day 일 때 갱신
    if args.finalize_day or prev_snap is None:
        snap = make_snapshot(products, now, final=True)
        prev_path.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        log(f"prev_day_snapshot.json 갱신: {snap['captured_at']} ({snap['count']}개)")
    else:
        log(f"prev_day_snapshot.json 유지: {prev_snap.get('label')} ({prev_snap.get('count')}개)")

    # 썸네일 정리 (--only 로 일부 브랜드만 돌릴 때는 다른 브랜드 썸네일을 지우지 않는다)
    if not args.no_thumbs and products and not only:
        keep = [p["id"] for p in products] + [g["id"] for g in sp_gone]
        prune_thumbs(keep)

    if warnings:
        log("경고: " + " | ".join(warnings))
    log(f"[digshot-ana] done in {time.time() - t_all:.0f}s — {len(products)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
