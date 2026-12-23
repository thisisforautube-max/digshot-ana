# 👗 디그샷 ANA

여성 성인 옷 **5곳 공식몰 세일을 85·90 사이즈 재고 기준으로 통합**해 보여주는 PWA입니다.

- 라이브: https://thisisforautube-max.github.io/digshot-ana/
- 저장소: https://github.com/thisisforautube-max/digshot-ana
- 매일 **09:00 · 18:00 KST** 자동 수집(`.github/workflows/update.yml`) → `data.json`·`thumbs/`·`prev_day_snapshot.json` 갱신 (18시 실행이 `--finalize-day`)

## 한눈에 (2026-12-23 19:09 KST 수집 기준)

| 항목 | 값 |
|---|---|
| 전체 상품 | **947개** |
| 브랜드별 | 시스티나 52 · 로엠 121 · 온앤온 107 · 스파오 240 · 미쏘 427 |
| 사이즈 | 85 보유 887 · 90 보유 916 · 둘 다 856 |
| 쿠폰가/최적가 별도 표기 | 163개 (온앤온 99 · 미쏘 64) |
| 썸네일 | 947/947장 (`thumbs/`, 160×160 JPEG) |
| 특이사항 | 첫 최종 스냅샷 `12/23 19:09 최종` 저장(다음 갱신부터 신규·가격 변동·품절 비교) |

## 수집 기준

**공통**
- 여성 **85·90 계열** 사이즈 — `85`, `085`, `088`, `090`, `55`, `66`, `S`, `M`, `S_01`, `M_02` 중 **실재고 1개 이상**인 할인(정가>판매가) 상품만 수록
- 모든 카드에 **구매 가능한 85·90계열 사이즈 칩**만 표기 (재고 수량 숫자 미표기)
- 할인율은 **정가 대비 판매가** 기준 → 할인율 배지·할인율 필터·정렬이 같은 숫자를 씀
- **쿠폰가/최적가**(스파오·미쏘 `finalDcPrice`, 온앤온 `optimum_discount_price`)가 판매가보다 낮으면 카드에 `쿠폰가 X원 Y%`로 별도 표기
- `date` 필드(YYYY-MM-DD) + `date_precision`: 스파오·미쏘는 **판매개시일**(`sellStartTs`, 일 단위), 시스티나·로엠·온앤온은 **업로드 월**(Cafe24 썸네일 경로 `YYYYMM` → 1일로 표기, 일 단위 미제공)
- 기본 정렬 **할인율 높은순** · 카드 전체가 공식몰 상품 링크 · 필터: 브랜드 드롭박스 · 할인율 드롭박스(전체/30/40/50/60%↑) · 사이즈 칩(전체/85·55·S/90·66·M) · 정렬 드롭박스(할인율/최근 등록·시작순/오래된 등록·시작순/가격 낮은순/가격 높은순) · 검색(상품명·브랜드) · 제목 클릭/초기화 버튼 → 필터·정렬 초기화 + 맨 위 스크롤

**몰별 수집 경로**

| # | 브랜드 | 공식몰 / 수집 경로 | 필터 | 수록 |
|---|---|---|---|---|
| 1 | 시스티나 SISTINA | IDFmall `cate_no=219` 목록(213개) + 상세 JSON-LD `hasVariant` (`curl_cffi` safari17_0) | 할인 52 · 업로드 2026-08~12 · 55=85·66=90 InStock | **52** |
| 2 | 로엠 ROEM | `roem.com/category/sale/4683/` 목록(282개) + 상세 JSON-LD (`safari17_0`) | 할인 282 · 업로드 2026-08↑ 190 → 085=85 / 088·090=90 InStock | **121** |
| 3 | 온앤온 ON&ON | `lounge-b.com cate_no=42` 목록(181개) + 상세 JSON-LD (`safari17_0`) | 2026 시즌코드(`[A-Z]{3}6`) 146 · 할인 129 → S_01·55=85 / M_02·66=90 InStock | **107** |
| 4 | 스파오 SPAO | `spao.com/api/item/sale?dispLctgNo=2605000005`(우먼, 502개) + 옵션 API `sellPossQty` | 판매개시 2026-08↑·판매중 326 → S=85·M=90 실재고 | **240** |
| 5 | 미쏘 MIXXO | `mixxo.com/v1/search/cate/item/api` 특가(515개) + 옵션 API `sellPossQty` | 판매중·할인 499 → S=85·M=90 실재고 | **427** |

- 제외: 리스트·쉬즈미스·에잇세컨즈 / 패션24·하프클럽 등 외부 이월몰
- Cafe24 3몰(IDFmall·ROEM·라운지비)은 `curl_cffi` `impersonate="safari17_0"` 고정, `veritas-hub.cafe24.com/challenge` 응답을 감지하면 그 호스트를 이번 실행에서 건너뛰고 `warnings`에 남깁니다.
- 스파오·미쏘는 robots.txt가 일반 UA를 막는 사이트라 개인 열람용 저빈도(하루 2회)로만 호출합니다.

## 파일 구조

```
digshot-ana-pwa/
├── index.html              # 모바일 우선 라이트/다크 UI (브랜드·할인율·정렬 드롭박스, 사이즈 칩, 검색, 특이사항, 더 보기)
├── data.json               # 수록 상품 947개 + criteria·warnings·specials
├── prev_day_snapshot.json  # 직전 최종 스냅샷(특이사항 비교 기준)
├── thumbs/                 # 160×160 JPEG 썸네일 947장
├── sw.js                   # Service Worker (CACHE_NAME='digshot-ana-pwa-v1')
├── manifest.json · icon-192.png · icon-512.png · .nojekyll
├── scrape.py               # 통합 수집 오케스트레이터 (브랜드별 try/except, warnings 기록)
├── scrapers/
│   ├── common.py           # 캐시·HTTP(curl_cffi/requests)·사이즈·썸네일·스냅샷/특이사항
│   ├── sistina.py  roem.py  onon.py  spao.py  mixxo.py
├── requirements.txt        # requests, Pillow, curl_cffi
└── .github/workflows/update.yml · deploy-ui.yml   # 저장소에는 웹에서 추가 (Pickle GitHub App은 workflows 쓰기 권한 없음)
```

## 로컬 실행 / 갱신

```bash
cd digshot-ana-pwa
pip install -r requirements.txt

python3 scrape.py                  # data.json 갱신 (prev_day_snapshot 유지)
python3 scrape.py --finalize-day   # + prev_day_snapshot.json 갱신 (18시 최종 실행용)
python3 scrape.py --only spao,mixxo   # 특정 브랜드만 (개발용)
```

- 5곳 모두 신선하게 수집해 약 2~2.5분(썸네일 포함), 캐시(`.cache/`, 3시간 TTL)가 있으면 몇 초.
- 특이사항: 직전 **최종 스냅샷** 대비 **신규 / 가격 변동(인하·인상) / 품절(내려감)** 계산. 09시·18시 실행 모두 그날의 최종 스냅샷 기준으로 누적 비교하고, 18시 실행(`--finalize-day`)에서 스냅샷을 새로 씁니다.
- `품절 (내려감)` 섹션은 기본 접힘 토글(갱신·초기화·제목 클릭 시 다시 접힘).
- 실패한 몰은 `data.json`의 `warnings`와 `brand_stats`에 남고, 앱의 `📋 몰별 수집 기준` 박스에도 경고로 표시됩니다.

## 검증 (2026-12-23, 헤드리스 Chromium 430×932)

- 로컬 검증 43/43 통과 (`/workspace/proofs/digshot-ana-pwa/로컬_검증결과.json`): 브랜드·할인율(30/40/50/60)·사이즈(85/90)·검색·정렬 5가지·품절 접기/펼치기/초기화 시 재접힘·제목 클릭 초기화+맨 위 스크롤·썸네일 로드·더 보기·콘솔/페이지 에러 0
- 특이사항 시뮬레이션(직전 스냅샷을 고쳐 신규 2·인하 1·인상 1·품절 2 생성)으로 `_test_site`에서 검증하고, 실데이터(947개, 특이사항 없음)는 별도 확인
- 모바일 스크린샷: `00_로컬_실데이터_모바일.png` (실데이터) · `01_로컬_모바일_기본.png` ~ `08_로컬_쿠폰가_카드.png`
