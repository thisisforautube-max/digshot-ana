#!/usr/bin/env python3
"""digshot-ana-pwa 공통 유틸: 캐시, HTTP(curl_cffi·requests), 사이즈 도우미, 썸네일, 스냅샷·특이사항."""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from curl_cffi import requests as cffi_requests
from PIL import Image

KST = ZoneInfo("Asia/Seoul")

ROOT = Path(__file__).resolve().parent.parent
THUMB_DIR = ROOT / "thumbs"
CACHE_DIR = ROOT / ".cache"
CACHE_TTL = 3 * 3600  # 3시간 내 재실행은 캐시 재사용 (수집 중단 복구용)

UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

# Cafe24 봇확인(veritas-hub) 차단 페이지 판별 문자열
CHALLENGE_MARKERS = (
    "veritas-hub.cafe24.com",
    "cafe24.com/challenge",
    "challenges.cloudflare.com",
)

_print_lock = threading.Lock()


def log(*a: Any, **kw: Any) -> None:
    with _print_lock:
        print(*a, flush=True, **kw)


# ---------------------------------------------------------------------------
# 캐시 (원본 응답을 그대로 보관 → 재실행 시 빠르게 복구)
# ---------------------------------------------------------------------------
def _ckey(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:24]


def cache_get(key: str, kind: str = "text", ttl: float = CACHE_TTL) -> Any:
    if ttl <= 0:
        return None
    p = CACHE_DIR / f"{_ckey(key)}.{kind}"
    try:
        if p.exists() and time.time() - p.stat().st_mtime < ttl:
            if kind == "json":
                return json.loads(p.read_text(encoding="utf-8"))
            if kind == "bin":
                return p.read_bytes()
            return p.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    return None


def cache_put(key: str, kind: str, data: Any) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        p = CACHE_DIR / f"{_ckey(key)}.{kind}"
        if kind == "json":
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        elif kind == "bin":
            p.write_bytes(data)
        else:
            p.write_text(data, encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# 스레드별 세션 + 요청 간격 제한
# ---------------------------------------------------------------------------
class RateLimiter:
    def __init__(self, interval: float) -> None:
        self.interval = interval
        self.lock = threading.Lock()
        self.last = 0.0

    def wait(self) -> None:
        if self.interval <= 0:
            return
        with self.lock:
            now = time.monotonic()
            d = self.last + self.interval - now
            if d > 0:
                time.sleep(d)
            self.last = time.monotonic()


_tls = threading.local()

# 이번 실행에서 Cafe24 봇확인(challenge)에 걸린 호스트 → 같은 호스트의 남은 요청은 빠르게 포기
_blocked_hosts: set = set()
_blocked_lock = threading.Lock()


def _host_of(url: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc.lower()
    except Exception:  # noqa: BLE001
        return ""


def _mark_blocked(url: str) -> None:
    h = _host_of(url)
    with _blocked_lock:
        if h and h not in _blocked_hosts:
            _blocked_hosts.add(h)
            log(f"  [blocked] {h} — 이번 실행에서는 추가 요청을 중단합니다")


def _is_blocked(url: str) -> bool:
    h = _host_of(url)
    with _blocked_lock:
        return h in _blocked_hosts


def blocked_hosts() -> List[str]:
    with _blocked_lock:
        return sorted(_blocked_hosts)


def _requests_session(ua: str) -> requests.Session:
    key = "r_" + hashlib.md5(ua.encode()).hexdigest()[:8]
    s = getattr(_tls, key, None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": ua, "Accept-Language": "ko-KR,ko;q=0.9"})
        setattr(_tls, key, s)
    return s


def _cffi_session(impersonate: str = "safari17_0") -> Any:
    key = "c_" + hashlib.md5(impersonate.encode()).hexdigest()[:8]
    s = getattr(_tls, key, None)
    if s is None:
        s = cffi_requests.Session(impersonate=impersonate)
        setattr(_tls, key, s)
    return s


def _looks_like_challenge(url: str, text: str) -> bool:
    u = (url or "").lower()
    if "veritas-hub" in u or "cafe24.com/challenge" in u:
        return True
    if text and any(m in text for m in CHALLENGE_MARKERS):
        return True
    return False


def http_get(
    url: str,
    *,
    impersonate: Optional[str] = None,
    ua: str = UA_DESKTOP,
    headers: Optional[Dict[str, str]] = None,
    limiter: Optional[RateLimiter] = None,
    tries: int = 3,
    timeout: float = 30.0,
    kind: str = "text",
    ttl: float = CACHE_TTL,
    min_len: int = 1,
) -> Any:
    """GET → kind('text'|'json'|'bin'). 실패 시 None.

    impersonate 를 주면 curl_cffi(safari17_0 등)로 요청한다(Cafe24 3몰 필수).
    """
    tag = ("cffi:" + impersonate) if impersonate else ("req:" + ua)
    ck = f"GET|{tag}|{url}"
    cache_kind = "json" if kind == "json" else ("bin" if kind == "bin" else "text")
    cached = cache_get(ck, cache_kind, ttl)
    if cached is not None:
        return cached
    if _is_blocked(url):
        return None

    last = ""
    for attempt in range(tries):
        if limiter:
            limiter.wait()
        try:
            if impersonate:
                s = _cffi_session(impersonate)
                r = s.get(url, headers=headers, timeout=timeout)
            else:
                s = _requests_session(ua)
                r = s.get(url, headers=headers, timeout=timeout)
            status = r.status_code
            if status == 200:
                if kind == "json":
                    try:
                        data = r.json()
                        cache_put(ck, "json", data)
                        return data
                    except ValueError:
                        last = "not json"
                elif kind == "bin":
                    if len(r.content) > min_len:
                        cache_put(ck, "bin", r.content)
                        return r.content
                    last = "short bin"
                else:
                    txt = r.text
                    if _looks_like_challenge(str(r.url), txt):
                        last = "cafe24 challenge"
                        _mark_blocked(url)
                        return None
                    if len(txt) > min_len:
                        cache_put(ck, "text", txt)
                        return txt
                    last = "short text"
            elif status in (403, 429, 503):
                last = f"HTTP {status}"
                time.sleep(2.5 + attempt * 4.0)
                continue
            else:
                last = f"HTTP {status}"
        except Exception as e:  # noqa: BLE001
            last = repr(e)[:110]
        time.sleep(0.8 + attempt * 1.2)
    log(f"  [fetch fail] {url[:120]} ({last})")
    return None


# ---------------------------------------------------------------------------
# 텍스트·숫자 도우미
# ---------------------------------------------------------------------------
_TAG_RE = re.compile(r"<[^>]+>")


def strip_tags(s: Any) -> str:
    if s is None:
        return ""
    t = _TAG_RE.sub(" ", str(s))
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&")
         .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
         .replace("&#39;", "'"))
    return clean_text(t)


def clean_text(s: Any) -> str:
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


def won_to_int(s: Any) -> Optional[int]:
    if s is None:
        return None
    m = re.search(r"(\d[\d,]*)", str(s))
    if not m:
        return None
    try:
        return int(m.group(1).replace(",", ""))
    except ValueError:
        return None


def pct(old: Optional[int], price: Optional[int]) -> Optional[float]:
    try:
        if old and price and int(old) > int(price) > 0:
            return round((1 - int(price) / int(old)) * 100.0, 1)
    except (TypeError, ValueError):
        pass
    return None


# ---------------------------------------------------------------------------
# 프리사이즈 / 원사이즈 판별 (표시 라벨은 모두 "F")
# ---------------------------------------------------------------------------
_FREE_EXACT = {
    "FREE", "F", "FREESIZE", "ONE", "ONESIZE", "OS", "O/S",
    "프리", "프리사이즈", "원사이즈", "단일", "단일사이즈", "000",
}


def is_free_size(label: Any) -> bool:
    """프리사이즈·원사이즈 라벨인지 판별한다.

    예: FREE, FREE_00, FREE(999), F, F(999), ONE SIZE, ONE, OS, 프리, 프리사이즈,
        원사이즈, 단일, 단일사이즈, 000.
    숫자 사이즈(S(085)·090·55·66 등)나 XS/L/XL 과는 겹치지 않는다.
    """
    if label is None:
        return False
    s = clean_text(label)
    if not s:
        return False
    t = re.sub(r"\(.*?\)", "", s)            # FREE(999) → FREE
    t = re.sub(r"[\s_\-/]+", "", t).upper()   # ONE SIZE → ONESIZE, FREE_00 → FREE00
    if not t:
        return False
    if t in _FREE_EXACT:
        return True
    base = re.sub(r"\d+$", "", t)             # FREE00 / F00 → FREE / F
    if base and base != t and base in _FREE_EXACT:
        return True
    return False


def ym_from_url(url: str) -> str:
    """Cafe24 상품 이미지 경로의 업로드 연월 (/web/product/medium/202612/...) → '202612'."""
    m = re.search(r"/web/product/[a-z]+/(\d{6})/", str(url or ""))
    return m.group(1) if m else ""


def ym_to_date(ym: str) -> Optional[str]:
    """'202612' → '2026-12-01' (월 단위만 확인 가능하므로 일은 1일로 둔다)."""
    if not re.fullmatch(r"20\d{4}", str(ym or "")):
        return None
    return f"{ym[:4]}-{ym[4:6]}-01"


def iso_date_from_ts(ts: Any) -> Optional[str]:
    """'2026-11-25 14:15:16' 또는 epoch(ms/s) → '2026-11-25'."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        v = float(ts)
        if v > 1e12:
            v = v / 1000.0
        try:
            from datetime import datetime
            return datetime.fromtimestamp(v, KST).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            return None
    m = re.match(r"(\d{4})[-./](\d{2})[-./](\d{2})", str(ts).strip())
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


# ---------------------------------------------------------------------------
# Cafe24 상세 JSON-LD → 재고 있는 사이즈 라벨
# ---------------------------------------------------------------------------
def cafe24_in_stock_sizes(html: str) -> List[str]:
    """Cafe24 상세 HTML의 JSON-LD ProductGroup.hasVariant[] 에서 InStock 사이즈 라벨(중복 제거)."""
    found: List[str] = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html or "", re.S):
        txt = m.group(1).strip()
        try:
            d = json.loads(txt)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(d, dict) or d.get("@type") != "ProductGroup":
            continue
        for v in d.get("hasVariant") or []:
            if not isinstance(v, dict):
                continue
            sz = v.get("size")
            avail = str((v.get("offers") or {}).get("availability") or "")
            if sz is not None and avail.endswith("InStock"):
                found.append(clean_text(sz))
    out: List[str] = []
    seen = set()
    for s in found:
        k = s.upper()
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


# ---------------------------------------------------------------------------
# Cafe24 상세 HTML → 최적할인가(공개·다운로드 쿠폰 반영가)
# ---------------------------------------------------------------------------
def cafe24_optimum_price(html: str) -> Optional[int]:
    """상세 HTML의 '최적할인가'(span_optimum_discount_price) — 공개 다운로드 쿠폰 반영가.

    예: 로엠 '[Welcome] 20% 쿠폰'·시스티나 '12월 신상 10%' 등 상품 상세에 공개된
    다운로드 쿠폰을 적용했을 때의 가격. 없으면 None.
    """
    m = re.search(r'id="span_optimum_discount_price"[^>]*>\s*([\d,]+)', html or "")
    if not m:
        return None
    try:
        return int(m.group(1).replace(",", ""))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 썸네일
# ---------------------------------------------------------------------------
THUMB_SIZE = 160
THUMB_QUALITY = 74


def make_thumb_bytes(raw: bytes) -> Optional[bytes]:
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = im.size
        s = min(w, h)
        left = (w - s) // 2
        top = (h - s) // 2
        im = im.crop((left, top, left + s, top + s)).resize((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=THUMB_QUALITY, optimize=True)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def save_thumb(
    product_id: str,
    img_url: str,
    *,
    impersonate: Optional[str] = None,
    ua: str = UA_DESKTOP,
    limiter: Optional[RateLimiter] = None,
) -> bool:
    """이미지 URL → thumbs/{id}.jpg (160×160 JPEG). 이미 있으면 그대로 둔다."""
    if not img_url:
        return False
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    dst = THUMB_DIR / f"{product_id}.jpg"
    if dst.exists() and dst.stat().st_size > 300:
        return True
    url = img_url
    if url.startswith("//"):
        url = "https:" + url
    raw = http_get(url, impersonate=impersonate, ua=ua, limiter=limiter, kind="bin", tries=2, timeout=25.0)
    if not raw:
        return False
    th = make_thumb_bytes(raw)
    if not th:
        return False
    try:
        dst.write_bytes(th)
        return True
    except OSError:
        return False


def prune_thumbs(keep_ids: Iterable[str]) -> None:
    keep = set(keep_ids)
    if not THUMB_DIR.exists():
        return
    removed = 0
    for f in THUMB_DIR.glob("*.jpg"):
        if f.stem not in keep:
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
    if removed:
        log(f"  thumbs 정리: {removed}개 삭제")


# ---------------------------------------------------------------------------
# 스냅샷 / 특이사항
# ---------------------------------------------------------------------------
def snapshot_map(snap: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    if not snap:
        return {}
    prods = snap.get("products")
    if isinstance(prods, list):
        return {str(p.get("id")): p for p in prods if p.get("id")}
    if isinstance(prods, dict):
        return prods
    return {}


def make_snapshot(products: List[Dict[str, Any]], now, final: bool = True) -> Dict[str, Any]:
    label = f"{now.month}/{now.day} {now:%H:%M} " + ("최종" if final else "기준")
    return {
        "captured_at": f"{now:%Y-%m-%d %H:%M} KST",
        "captured_at_iso": now.isoformat(timespec="seconds"),
        "label": label,
        "count": len(products),
        "products": {
            p["id"]: {
                "id": p["id"],
                "brand": p["brand"],
                "brand_name": p.get("brand_name") or "",
                "name": p["name"],
                "price": p["price"],
                "old": p.get("old"),
                "discount": p.get("discount"),
                "final_price": p.get("final_price"),
                "final_discount": p.get("final_discount"),
                "sizes": p.get("sizes") or [],
                "size_tags": p.get("size_tags") or [],
                "date": p.get("date") or "",
                "date_precision": p.get("date_precision") or "",
                "thumb": p.get("thumb") or "",
                "img": p.get("img") or "",
                "url": p.get("url") or "",
                "family_sale": bool(p.get("family_sale")),
                "sale_label": p.get("sale_label") or "",
            }
            for p in products
        },
    }


def slim_special(p: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = {
        "id": p["id"],
        "brand": p["brand"],
        "brand_name": p.get("brand_name") or "",
        "name": p["name"],
        "price": p["price"],
        "old": p.get("old"),
        "discount": p.get("discount"),
        "final_price": p.get("final_price"),
        "final_discount": p.get("final_discount"),
        "sizes": p.get("sizes") or [],
        "size_tags": p.get("size_tags") or [],
        "date": p.get("date") or "",
        "date_precision": p.get("date_precision") or "",
        "thumb": p.get("thumb") or "",
        "img": p.get("img") or "",
        "url": p.get("url") or "",
        "family_sale": bool(p.get("family_sale")),
        "sale_label": p.get("sale_label") or "",
    }
    if extra:
        out.update(extra)
    return out


def _sp_key(x: Dict[str, Any]) -> Tuple[Any, ...]:
    return (-(x.get("discount") or 0), x.get("price") or 0, str(x.get("id") or ""))


def compute_specials(
    products: List[Dict[str, Any]],
    prev_products: Dict[str, Dict[str, Any]],
    prev_snap: Optional[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """직전 최종 스냅샷 대비 신규 진입 / 가격 인하 / 가격 인상 / 품절(내려감)."""
    sp_new: List[Dict[str, Any]] = []
    sp_drops: List[Dict[str, Any]] = []
    sp_ups: List[Dict[str, Any]] = []
    sp_gone: List[Dict[str, Any]] = []
    if prev_snap is None:
        return sp_new, sp_drops, sp_ups, sp_gone
    cur_ids = {p["id"] for p in products}
    for p in products:
        prev = prev_products.get(p["id"])
        if not prev:
            sp_new.append(slim_special(p))
            continue
        prev_price = prev.get("price")
        try:
            if prev_price is not None and int(p["price"]) != int(prev_price):
                extra = {
                    "old_price": int(prev_price),
                    "old_discount": prev.get("discount"),
                }
                if int(p["price"]) < int(prev_price):
                    sp_drops.append(slim_special(p, extra))
                else:
                    sp_ups.append(slim_special(p, extra))
        except (TypeError, ValueError):
            pass
    for pid, g in prev_products.items():
        if pid in cur_ids:
            continue
        sp_gone.append({
            "id": g.get("id") or pid,
            "brand": g.get("brand") or "",
            "brand_name": g.get("brand_name") or "",
            "name": g.get("name") or "",
            "price": g.get("price"),
            "old": g.get("old"),
            "discount": g.get("discount"),
            "final_price": g.get("final_price"),
            "final_discount": g.get("final_discount"),
            "sizes": g.get("sizes") or [],
            "size_tags": g.get("size_tags") or [],
            "date": g.get("date") or "",
            "date_precision": g.get("date_precision") or "",
            "thumb": g.get("thumb") or "",
            "img": g.get("img") or "",
            "url": g.get("url") or "",
            "family_sale": bool(g.get("family_sale")),
            "sale_label": g.get("sale_label") or "",
        })
    sp_new.sort(key=_sp_key)
    sp_drops.sort(key=_sp_key)
    sp_ups.sort(key=_sp_key)
    sp_gone.sort(key=lambda x: (x.get("brand") or "", x.get("name") or ""))
    return sp_new, sp_drops, sp_ups, sp_gone
