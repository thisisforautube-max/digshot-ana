# 👗 디그샷 ANA

여성 성인 옷 **7곳 공식몰 세일을 85·90·F(프리) 사이즈 재고 기준으로 통합**해 보여주는 PWA입니다.

- 라이브: https://thisisforautube-max.github.io/digshot-ana/
- 저장소: https://github.com/thisisforautube-max/digshot-ana
- 매일 **09:00 · 18:00 KST** 자동 수집(`.github/workflows/update.yml`) → `data.json`·`thumbs/`·`prev_day_snapshot.json` 갱신 (18시 실행이 `--finalize-day`)

## 한눈에 (2026-12-24 14:04 KST 수집 기준 · 잇미샤 추가)

| 항목 | 값 |
|---|---|
| 전체 상품 | **2,287개** |
| 브랜드별 | 시스티나 76 · 로엠 131 · 온앤온 118 · 스파오 300 · 미쏘 495 · 무신사 스탠다드 우먼 984 · **잇미샤 183** |
| 사이즈 | 85 보유 2,006 · 90 보유 1,948 · **F(프리) 보유 192**(전부 F만) · 85·90 둘 다 1,859 |
| 쿠폰가/최적가 별도 표기 | **510개** (로엠 131 · 온앤온 110 · 잇미샤 133 · 미쏘 65 · 시스티나 71) |
| 썸네일 | 2,287/2,287장 (`thumbs/`, 160×160 JPEG) |
| 특이사항 | 잇미샤 초기 편입 183개는 스냅샷에 합쳐 신규 폭탄 제외 · 직전 스냅샷 `12/23 20:26 최종(+잇미샤 183)`(2,268개) 대비 신규 26 · 인하 16 · 품절 7 |

## 수집 기준

**공통**
- 여성 **85·90 계열** 사이즈(`85`, `085`, `088`, `090`, `55`, `66`, `S`, `M`, `S_01`, `M_02`) 또는 **프리/원사이즈**(`FREE`, `F`, `ONE SIZE`, `OS`, `프리`, `원사이즈`, `단일`, `000` 등) 중 **실재고 1개 이상**인 할인(정가>판매가) 상품만 수록
- 모든 카드에 **구매 가능한 사이즈 칩**만 표기 — 프리사이즈는 `F`로 통일 표기(수량 숫자 미표기) · 칩 바탕·테두리·글씨 톤은 `S`·`M`·숫자·`F` 전부 동일
- 할인율은 **정가 대비 판매가** 기준 → 할인율 배지·할인율 필터·정렬이 같은 숫자를 씀
- **쿠폰가/최적가**가 판매가보다 낮으면 카드에 `쿠폰가 X원 Y%`로 별도 표기
  - 시스티나·로엠·온앤온: 상세의 **최적할인가**(공개 다운로드 쿠폰 반영, `span_optimum_discount_price` / 목록 `optimum_discount_price`)
  - 미쏘·스파오: `finalDcPrice` (판매가보다 낮을 때만) · 무신사: `couponPrice`/`finalPrice` (현재 전 상품 판매가와 동일 → 0건)
  - 잇미샤: 상세의 최대혜택가(`high_amt`, 공개 다운로드 쿠폰 반영) — 쿠폰 전 판매가(`supplyAmt`)와 정가(`origin`)는 카드의 판매가·정가로
- `date` 필드(YYYY-MM-DD) + `date_precision`: 스파오·미쏘는 **판매개시일**(`sellStartTs`, 일 단위), 시스티나·로엠·온앤온은 **업로드 월**(Cafe24 썸네일 경로 `YYYYMM` → 1일로 표기), 무신사·잇미샤는 날짜 없음
- 기본 정렬 **할인율 높은순** · 카드 전체가 공식몰 상품 링크 · 필터: 브랜드 드롭박스 · 할인율 드롭박스(전체/30/40/50/60%↑) · 사이즈 칩(**전체 / 85·55·S / 90·66·M / F (프리)**) · 정렬 드롭박스(할인율/최근 등록·시작순/오래된 등록·시작순/가격 낮은순/가격 높은순) · 검색(상품명·브랜드) · 제목 클릭/초기화 버튼 → 필터·정렬 초기화 + 맨 위 스크롤

**몰별 수집 경로**

| # | 브랜드 | 공식몰 / 수집 경로 | 필터 | 수록 |
|---|---|---|---|---|
| 1 | 시스티나 SISTINA | IDFmall `cate_no=219` 목록 + 상세 JSON-LD `hasVariant` (`curl_cffi` safari17_0) | 할인 · 업로드 2026-08~12 · 55=85·66=90·FREE=F InStock | **52** |
| 2 | 로엠 ROEM | `roem.com/category/sale/4683/` 목록 + 상세 JSON-LD (`safari17_0`) | 할인 · 업로드 2026-08↑ · 085=85 / 088·090=90 / FREE=F InStock | **131** |
| 3 | 온앤온 ON&ON | `lounge-b.com cate_no=42` 목록 + 상세 JSON-LD (`safari17_0`) | 2026 시즌코드(`[A-Z]{3}6`) · 할인 · S_01·55=85 / M_02·66=90 / FREE=F InStock | **118** |
| 4 | 스파오 SPAO | `spao.com/api/item/sale?dispLctgNo=2605000005`(우먼) + 옵션 API `sellPossQty` | 판매개시 2026-08↑ · S=85·M=90·FREE=F 실재고 | **302** |
| 5 | 미쏘 MIXXO | `mixxo.com/v1/search/cate/item/api` 특가 + 옵션 API `sellPossQty` | 2026-11~12 · 판매중 · S=85·M=90·FREE=F 실재고 | **495** |
| 6 | 무신사 스탠다드 우먼 | `api.musinsa.com/api2/dp/v2/plp/goods` — `brand=musinsastandardwoman&isSale=true` + 아울렛(`category=107`) + `brand=musinsastandard` 아울렛 여성(`gf=F`) + 옵션·재고 API (`chrome110`) | **할인율 40%↑** · 여성·공용만(남성 전용 제외) · S=85·M=90·FREE/F=F · 바지 24·25·26=85, 27·28=90 실재고 | **984** |
| 7 | 잇미샤 it MICHAA | `sisun.com/ITMICHAA/shop/list?menu=ALL&upper_cate_code=2117` 아울렛 목록 + `GET /shop/coordination/option.do?goods_code=` 옵션·재고(`limitQty`) + 상세(`/ITMICHAA/shop/view`) 제조연월·가격 | **제조연월 2026.01↑** · 25′ 시즌오프 등 오래된 재고·제조연월 없는 잡화 제외 · `5(55)`=85·`6(66)`=90·`F(FREE)`=F(`4(44)`·`7(77)`·신발 제외, 카드 표기 55·66·F) · 공개 쿠폰 최대혜택가=쿠폰가 · 이름+가격 중복은 제조연월 최신 것 하나로 병합 | **183** |

- 제외: 리스트·쉬즈미스·에잇세컨즈 / 패션24·하프클럽 등 외부 이월몰
- Cafe24 3몰(IDFmall·ROEM·라운지비)은 `curl_cffi` `impersonate="safari17_0"` 고정, `veritas-hub.cafe24.com/challenge` 응답을 감지하면 그 호스트를 이번 실행에서 건너뛰고 `warnings`에 남깁니다.
- 스파오·미쏘는 robots.txt가 일반 UA를 막는 사이트라 개인 열람용 저빈도(하루 2회)로만 호출합니다.

## 파일 구조

```
digshot-ana-pwa/
├── index.html              # 모바일 우선 라이트/다크 UI (브랜드·할인율·정렬 드롭박스, 사이즈 칩, 검색, 특이사항, 더 보기)
├── data.json               # 수록 상품 2,287개 + criteria·warnings·specials
├── prev_day_snapshot.json  # 직전 최종 스냅샷(특이사항 비교 기준)
├── thumbs/                 # 160×160 JPEG 썸네일 2,287장
├── sw.js                   # Service Worker (CACHE_NAME='digshot-ana-pwa-v3')
├── manifest.json · icon-192.png · icon-512.png · .nojekyll
├── scrape.py               # 통합 수집 오케스트레이터 (브랜드별 try/except, warnings 기록)
├── scrapers/
│   ├── common.py           # 캐시·HTTP(curl_cffi/requests)·사이즈·쿠폰·썸네일·스냅샷/특이사항
│   ├── sistina.py  roem.py  onon.py  spao.py  mixxo.py  musinsa.py  itmichaa.py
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

- 7곳 모두 신선하게 수집해 약 3.5~4분(썸네일 포함), 캐시(`.cache/`, 3시간 TTL)가 있으면 몇 초. (무신사는 캐시 없이 매번 조회 — 후보 1,075개 옵션·재고 확인에 약 90초 · 잇미샤는 옵션 689개 + 상세 558개 확인에 약 100~160초)
- 특이사항: 직전 **최종 스냅샷** 대비 **신규 / 가격 변동(인하·인상) / 품절(내려감)** 계산. 09시·18시 실행 모두 그날의 최종 스냅샷 기준으로 누적 비교하고, 18시 실행(`--finalize-day`)에서 스냅샷을 새로 씁니다.
- `품절 (내려감)` 섹션은 기본 접힘 토글(갱신·초기화·제목 클릭 시 다시 접힘).
- 실패한 몰은 `data.json`의 `warnings`와 `brand_stats`에 남고, 앱의 `📋 몰별 수집 기준` 박스에도 경고로 표시됩니다.
