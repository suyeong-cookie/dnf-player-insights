# 던파 유저 분석 자동 리포트 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 네오플 오픈 API 로 던파 명성 전수·장비·타임라인을 매일 모아 직업 밸런스·세그먼트와 성장 구간별 참여·휴식·복귀를 집계하고, LLM 요약과 함께 GitHub Pages 에 자동 공개한다.

**Architecture:** 파이썬 패키지 `dnfi` 하나에 수집(collect) → 집계(analysis) → 리포트(report) → 페이지(site) 단계를 둔다. 원본은 `data/raw/<날짜>/`(git 제외)에만 두고, 공개 산출물은 안전장치(`assert_public_safe`)를 거친 집계 JSON 만 `public/data/<날짜>/` 에 쓴다. GitHub Actions 가 매일 같은 명령을 돌리고 집계만 커밋한 뒤 정적 페이지를 Pages 로 배포한다.

**Tech Stack:** Python 3.11, httpx, pandas + pyarrow, PyYAML, Jinja2, Altair(Vega-Lite) + vega-embed(CDN), anthropic SDK, pytest. 로컬 가상환경은 uv.

**Spec:** `docs/superpowers/specs/2026-12-03-dnf-player-insights-design.md`

## Global Constraints

- 원본 데이터·캐릭터명·캐릭터 고유 코드·모험단명·길드명은 저장소, 페이지, Actions 산출물 어디에도 나가지 않는다. 공개 JSON 은 반드시 `write_public_json` 으로만 쓴다.
- API 키는 `apikey` 헤더로만 보낸다. URL·로그·오류 메시지·예외 문자열에 키가 나오면 안 된다.
- 호출 한도: 기본 초당 20건(전체 스레드 합계), 설정으로 최대 50건까지만. 429·5xx·연결 오류는 1·2·4·8초 간격으로 4번까지 다시 시도한다.
- 타임라인 시각은 한국 시간(Asia/Seoul)으로 만든다. 끝 시각은 지금 이하, 한 번 기간은 90일 이하(어기면 `DNF006`).
- 직업 키는 항상 `job_id:grow_id` 문자열(`unit_key`). 전직 코드만으로는 겹친다.
- 단위 직업은 `/df/jobs` 의 1차 전직(12-03 기준 71개), 부를 때 `isAllJobGrow=true`.
- 버퍼가 될 수 있는 1차 전직 이름: `크루세이더`, `패러메딕`, `뮤즈`, `인챈트리스`. 이 전직은 `isBuff=true`·`false` 로 따로 훑는다.
- 세그먼트: 직업·역할 안 명성 백분위 `pct > 0.90` 상위권(`top`), `0.40 < pct <= 0.60` 중위권(`mid`), 나머지 `other`. 쏠림 지수의 "전체 상위권"은 역할(딜러·버퍼) 전체 안 `global_pct > 0.90`.
- 표본 부족 기준 `min_n = 20`: 이보다 적은 칸은 수치 대신 `insufficient: true`, 순위·핵심 발견에서 제외.
- 휴식·복귀: 공백 기준 30일(민감도 14·60일), 최근 1년 활동일 20일 이상만 대상.
- 페이지·README 의 모든 수치는 집계 JSON 에서 나온다. 화면 글은 한국어, 명성으로 직업 성능을 판단하는 문장 금지.
- 페이지 아래 고정 문구: `이 사이트는 네오플 오픈 API 서비스를 이용해 만든 개인 프로젝트이며, 네오플·던전앤파이터와 관계가 없습니다.`
- 네오플·던파 로고와 공식 디자인을 쓰지 않는다.
- 커밋 작성자는 저장소 설정(suyeong-cookie, noreply)을 그대로 쓴다. 작업 브랜치 `feat/pipeline` 에서 하고, 작업 단위마다 push 한다.

## Review Focus

1. 네오플 API 가 점검·장애로 한 단계 중간에 계속 실패한다 → 그날 공개 파일이 하나도 바뀌지 않고, 어제 페이지가 그대로 남고, 실행은 실패로 끝난다. (Task 1 재시도 시험, Task 6 원자적 공개 시험)
2. 첫 주라 7일 전 집계가 없다 → 리포트와 핵심 발견이 비교 없이 오늘 값만으로 만들어지고 오류가 나지 않는다. (Task 10, Task 11 시험)
3. Claude 키가 없거나 API 가 오류를 낸다 → 리포트만 "건너뜀"으로 기록되고 나머지 페이지는 정상 생성. (Task 10 시험)
4. 한 명성 값에 200명 넘게 몰린다 → 무한 반복 없이 그 값을 기록하고 다음 값으로 내려간다. (Task 3 시험)
5. Actions 는 UTC 로 돈다 → 타임라인 구간이 한국 시간 기준으로 만들어져 `DNF006` 이 나지 않는다. (Task 1 시간 시험)

---

### Task 1: 프로젝트 골격, 설정, 시간 도구, API 클라이언트

**Files:**
- Create: `pyproject.toml`, `Makefile`, `src/dnfi/__init__.py`, `src/dnfi/config.py`, `src/dnfi/timeutil.py`, `src/dnfi/client.py`
- Test: `tests/test_timeutil.py`, `tests/test_client.py`

**Interfaces:**
- Produces:
  - `Settings`(frozen dataclass): `neople_api_key: str | None`, `anthropic_api_key: str | None`, `rate_per_sec: float = 20.0`, `workers: int = 8`, `equip_per_segment: int = 50`, `participation_per_band: int = 30`, `rest_per_unit: int = 60`, `rest_min_active_days: int = 20`, `gap_days: int = 30`, `gap_sensitivity: tuple[int, ...] = (14, 60)`, `min_n: int = 20`, `llm_model: str = "claude-haiku-5-5"`, `seed: int = 20261203`
  - `load_settings(env: Mapping[str, str] | None = None, dotenv: Path | None = Path(".env")) -> Settings` — 환경변수 `NEOPLE_API_KEY`, `ANTHROPIC_API_KEY`, `DNFI_RATE`, `DNFI_WORKERS` 를 읽고, `.env` 가 있으면 환경변수에 없는 값만 채운다. `rate_per_sec` 는 50 을 넘으면 `ValueError`.
  - `KST`, `now_kst() -> datetime`(분 단위 내림, tz 있음), `windows_back(end: datetime, days: int, span: int = 90) -> list[tuple[datetime, datetime]]`(최근 것부터, 각 구간 `span` 일 이하, 모두 KST), `fmt_api(dt: datetime) -> str`(`%Y%m%dT%H%M`, KST 로 바꾼 뒤)
  - `NeopleError(Exception)`: `.status: int`, `.code: str | None`, `.path: str`
  - `NeopleClient(api_key: str, rate_per_sec: float = 20.0, *, transport: httpx.BaseTransport | None = None, max_retries: int = 4, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic, base_url: str = "https://api.neople.co.kr")`
    - `.get(path: str, params: dict | None = None, *, stage: str = "misc") -> dict`
    - `.calls: Counter[str]` 단계별 호출 수(재시도 포함)
  - `pmap(fn: Callable[[T], R], items: Iterable[T], workers: int) -> list[R]` (`src/dnfi/client.py`, 순서 유지, 첫 예외를 다시 던짐)

- [ ] **Step 1: 골격 만들기.** `pyproject.toml`(패키지 `src/dnfi`, 의존성 Tech Stack, 선택 의존성 `dev = [pytest]`), `Makefile`(`venv`: `uv venv .venv && uv pip install -e '.[dev]'`, `test`: `.venv/bin/pytest -q`). `make venv` 실행 후 `.venv/bin/python -c "import dnfi"` 가 오류 없이 끝나야 한다. `feat/pipeline` 브랜치를 만든다.

- [ ] **Step 2: 시간 시험 작성**

```python
def test_windows_back_kst_and_span():
    end = datetime(2026, 12, 3, 5, 20, tzinfo=timezone.utc)  # Actions 의 UTC 시각
    ws = windows_back(end, days=365)
    assert ws[0][1] == datetime(2026, 12, 3, 14, 20, tzinfo=KST)
    assert all((e - s) <= timedelta(days=90) for s, e in ws)
    assert ws[-1][0] <= ws[0][1] - timedelta(days=365)
    assert all(ws[i][0] == ws[i + 1][1] for i in range(len(ws) - 1))

def test_fmt_api_converts_to_kst():
    assert fmt_api(datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)) == "20261203T0300"
```

- [ ] **Step 3: 클라이언트 시험 작성** (`httpx.MockTransport` 로 응답 흉내, `sleep` 은 기록용 리스트)

```python
def test_key_only_in_header(): ...   # 요청 헤더 apikey == "K", str(request.url) 에 "K" 없음
def test_retry_then_success():       # 503, 200 → 결과 반환, calls["s"] == 2, sleeps == [1]
def test_dnf006_no_retry():          # 400 {"error":{"code":"DNF006"}} → NeopleError(code="DNF006"), 호출 1번
def test_error_hides_key():          # 키 "SECRET123" 로 500 4번+1 → NeopleError, "SECRET123" not in str(err) and not in repr(err)
def test_rate_limit_spacing():       # rate 10, 가짜 clock → 세 번 호출 사이 sleep 합계 >= 0.2
def test_pmap_keeps_order_and_raises()
```

- [ ] **Step 4: 시험이 실패하는지 확인.** Run: `make test` → 정의 없음 오류로 FAIL.
- [ ] **Step 5: 구현.** 속도 제한은 스레드 간 공유하는 잠금 + 다음 허용 시각 방식. `pmap` 은 `ThreadPoolExecutor`.
- [ ] **Step 6: 시험 통과 확인.** Run: `make test` → 모두 PASS.
- [ ] **Step 7: 커밋·push.** `git commit -m "feat: 골격, 설정, 한국 시간 구간, 네오플 클라이언트"` 후 `git push -u origin feat/pipeline`.

### Task 2: 공개 안전장치와 실제 응답 녹화 파일

**Files:**
- Create: `src/dnfi/privacy.py`, `src/dnfi/public.py`, `scripts/record_fixtures.py`, `tests/fixtures/*.json`
- Test: `tests/test_privacy.py`

**Interfaces:**
- Consumes: `NeopleClient`, `load_settings`, `now_kst`, `windows_back`, `fmt_api`
- Produces:
  - `FORBIDDEN_KEYS = frozenset({"characterId", "characterName", "adventureName", "guildId", "guildName", "character_id", "character_name", "adventure_name", "guild_id", "guild_name"})`
  - `PrivacyError(Exception)`
  - `assert_public_safe(obj: Any, *, known_names: Collection[str] = (), known_ids: Collection[str] = ()) -> None` — 키 이름이 금지 목록이면 오류. 문자열 값은 공백·문장부호로 자른 조각이 `known_names` 에 있거나, 값 안의 32자리 16진수 조각이 `known_ids` 에 있으면 오류. 전수 목록이 수백만 명이라 "포함" 검사는 이 두 방식(집합 조회)으로만 한다.
  - `pseudonymize(obj: Any, mapping: dict[str, str] | None = None) -> Any` — 금지 키의 값을 `cid_001`, `가명001`, `모험단001`, `길드001` 식으로 바꾼다(같은 값은 같은 가명). 녹화 파일에만 쓴다.
  - `write_public_json(path: Path, obj: Any, *, known_names=(), known_ids=()) -> None` — 검사 후 UTF-8, `ensure_ascii=False`, `indent=2` 로 쓴다.
  - 녹화 파일: `tests/fixtures/jobs.json`(원본 그대로), `fame_page.json`(한 쪽, 행 5개로 줄임), `equipment.json`, `timeline_dense.json`(상위권 1명 90일 첫 쪽), `timeline_sparse.json`(중위권 1명), `error_dnf006.json`

- [ ] **Step 1: 시험 작성**

```python
def test_forbidden_key_rejected():
    with pytest.raises(PrivacyError): assert_public_safe({"rows": [{"characterName": "x"}]})
def test_known_name_in_text_rejected():
    with pytest.raises(PrivacyError): assert_public_safe({"t": "유저 홍길동 복귀"}, known_names={"홍길동"})
def test_aggregates_pass():
    assert_public_safe({"jobs": [{"unit_key": "a:b", "share": 0.1}]}, known_ids={"c" * 32})
def test_write_public_json_checks_first(tmp_path):  # 금지 키 → 파일이 생기지 않음
def test_pseudonymize_stable():                       # 같은 이름 두 번 → 같은 가명
def test_fixtures_contain_no_real_identifiers():      # tests/fixtures 아래 모든 금지 키 값이 cid_/가명/모험단/길드 로 시작하거나 None
```

- [ ] **Step 2: 실패 확인.** Run: `.venv/bin/pytest tests/test_privacy.py -q` → FAIL.
- [ ] **Step 3: `privacy.py`, `public.py` 구현.**
- [ ] **Step 4: `scripts/record_fixtures.py` 구현 후 실행.** 실제 키로 위 파일들을 받아 `pseudonymize` 를 거쳐 저장한다. 응답 원본은 화면에 찍지 않는다. Run: `.venv/bin/python scripts/record_fixtures.py` → `tests/fixtures/` 에 6개 파일.
- [ ] **Step 5: 시험 통과 확인.** Run: `make test` → PASS. 추가로 `grep -rE "[가-힣]" tests/fixtures/fame_page.json` 결과의 캐릭터명이 모두 `가명` 으로 시작하는지 눈으로 확인.
- [ ] **Step 6: 커밋·push.** `feat: 공개 안전장치와 가명 처리한 응답 녹화 파일`

### Task 3: 직업 목록과 명성 전수 수집

**Files:**
- Create: `src/dnfi/collect/__init__.py`, `src/dnfi/collect/jobs.py`, `src/dnfi/collect/fame.py`
- Test: `tests/test_jobs.py`, `tests/test_fame.py`

**Interfaces:**
- Consumes: `NeopleClient.get`, `pmap`
- Produces:
  - `JobUnit`(frozen dataclass): `job_id`, `job_name`, `grow_id`, `grow_name`, `chain_ids: frozenset[str]`(각성 단계 고유 코드 전부), 속성 `unit_key -> str`(`f"{job_id}:{grow_id}"`), `buffer_capable -> bool`(`grow_name in BUFFER_CAPABLE`)
  - `BUFFER_CAPABLE = frozenset({"크루세이더", "패러메딕", "뮤즈", "인챈트리스"})`
  - `fetch_job_units(client) -> list[JobUnit]`
  - `CensusResult`(dataclass): `rows: list[dict]`, `stuck_values: list[int]`, `calls: int`
  - 행 모양(원본, 공개 금지): `{"server_id", "character_id", "character_name", "level", "unit_key", "job_name", "grow_name", "fame", "role"}`, `role` 은 `"buffer"`(isBuff=true 로 받은 행) 또는 `"dealer"`
  - `census_unit(client, unit: JobUnit, is_buff: bool | None) -> CensusResult`
  - `discover_buffer_units(client, units: list[JobUnit], probe_maxes: Sequence[int] = (130000, 110000, 90000, 70000, 50000)) -> set[str]` — 직업 없이 `isBuff=true` 로 부른 행의 `jobId`+`jobGrowId` 를 `chain_ids` 로 단위에 맞춰 unit_key 집합을 돌려준다.
  - `census_all(client, units, workers: int) -> tuple[pd.DataFrame, dict]` — 버퍼 가능 단위(이름 목록 ∪ 발견 집합)는 `True`·`False` 두 번, 나머지는 `None` 한 번. 통계 dict: `{"units": int, "rows": int, "calls": int, "stuck_values": list, "new_buffer_units": list[str]}`. 같은 `character_id` 가 두 번 나오면 하나만 남긴다(버퍼 쪽 우선).

수집 순서(코드로 쓸 것): 첫 호출은 명성 범위 없이 부른다. 응답 `fame.min`·`fame.max` 가 이번 구간이다. 행이 200개면 그 행들의 최저 명성 `m` 을 다음 `maxFame` 으로(동점은 `character_id` 로 중복 제거), `m` 이 구간 상한과 같아 더 못 내려가면 `stuck_values` 에 `m` 을 넣고 `maxFame = m - 1`. 200개 미만이면 `maxFame = fame.min - 1`. `maxFame < 0` 이면 끝. `minFame` 은 `max(0, maxFame - 2000)`.

- [ ] **Step 1: 시험 작성.** 가짜 클라이언트는 명성 목록으로 된 가상 인구를 들고, 실제 API 처럼 폭 2,000 으로 자르고 높은 순 200개를 돌려준다(범위 없으면 최고 명성 기준 2,000).

```python
def test_fetch_job_units_from_fixture():           # jobs.json → 71개, 웨펀마스터 chain_ids 에 眞 웨펀마스터 코드 포함
def test_unit_key_disambiguates_same_grow_id():    # 眞 웨펀마스터·眞 크루세이더 같은 grow 코드 → unit_key 다름
def test_census_collects_everyone():               # 인구 5,000명(밀집 구간 포함) → 행 수 5,000, 중복 없음
def test_census_stuck_value_terminates():          # 같은 명성 250명 → stuck_values == [그 값], 종료, 그 값 행 >= 200
def test_census_all_dedups_and_roles():            # 버퍼 가능 단위 → role 두 종류, character_id 중복 없음
```

- [ ] **Step 2: 실패 확인.** Run: `.venv/bin/pytest tests/test_jobs.py tests/test_fame.py -q` → FAIL.
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** Run: `make test` → PASS.
- [ ] **Step 5: 실제 한 단위로 확인.** 웨펀마스터 `census_unit` 을 실제 키로 돌려 행 수가 12-03 실측(56,717)과 같은 자릿수인지, 호출 수를 화면에 숫자만 찍어 확인한다.
- [ ] **Step 6: 커밋·push.** `feat: 직업 목록과 명성 전수 수집`

### Task 4: 세그먼트와 층화 표본

**Files:**
- Create: `src/dnfi/segments.py`
- Test: `tests/test_segments.py`

**Interfaces:**
- Consumes: 전수 DataFrame(Task 3 행 모양)
- Produces:
  - `add_segments(census: pd.DataFrame) -> pd.DataFrame` — 열 추가: `pct`(`unit_key`+`role` 안 명성 백분위, `rank(pct=True, method="max")`), `band10`(`min(9, int(pct * 10 - 1e-9))`, 0 이 가장 낮음), `segment`(`top`/`mid`/`other`, Global Constraints 기준), `global_pct`(`role` 안), `global_top`(`global_pct > 0.90`)
  - `stratified_sample(df: pd.DataFrame, by: list[str], n: int, seed: int) -> pd.DataFrame` — 칸마다 `n` 명, 모자라면 전부

- [ ] **Step 1: 시험 작성**

```python
def test_segments_on_1_to_100():        # 한 단위 명성 1..100 → top 은 91..100(10명), mid 는 41..60(20명), band10 각 10명
def test_global_top_by_role():          # 딜러 두 단위(명성 척도 다름) → global_top 이 높은 쪽 단위에 몰림, 버퍼는 따로
def test_stratified_sample_seeded():    # 같은 seed → 같은 결과, 작은 칸은 전부
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS → Step 5: 커밋·push** `feat: 세그먼트와 층화 표본`

### Task 5: 장비 수집과 직업 밸런스 집계(4.2)

**Files:**
- Create: `src/dnfi/collect/equipment.py`, `src/dnfi/analysis/__init__.py`, `src/dnfi/analysis/balance.py`
- Test: `tests/test_equipment.py`, `tests/test_balance.py`

**Interfaces:**
- Consumes: `add_segments`, `stratified_sample`, `JobUnit`, `pmap`
- Produces:
  - `parse_equipment(resp: dict) -> dict` → `{"reinforce_mean": float, "amp_share": float, "high_rarity_share": float, "rarity_counts": dict[str, int], "set_name": str | None}`. 칭호 슬롯(`slotId == "TITLE"` 또는 `slotName == "칭호"`)은 뺀다. `HIGH_RARITY = {"에픽", "신화", "태초"}`. `set_name` 은 슬롯 `setItemName` 중 가장 많은 값(동률이면 이름순 첫 값), 없으면 `None`.
  - `fetch_equipment(client, sample: pd.DataFrame, workers: int) -> pd.DataFrame` — 표본 행마다 `parse_equipment` 결과에 `unit_key`, `role`, `segment` 를 붙인 표. 고유 코드는 이 표에 남기지 않는다.
  - `build_balance(census: pd.DataFrame, equip: pd.DataFrame, units: list[JobUnit], as_of: date, min_n: int) -> dict` — 스키마:

```
{"date", "population": {"total", "dealer", "buffer"},
 "jobs": [{"unit_key", "job_name", "grow_name", "role", "active_count", "share",
           "fame_p10", "fame_p50", "fame_p90", "top_share_index"}],
 "segments": [{"unit_key", "role", "segment", "n", "insufficient", "reinforce_mean",
               "amp_share", "high_rarity_share", "top_set": {"name", "share"} | None, "set_diversity"}],
 "gaps": {"reinforce_mean" | "amp_share" | "high_rarity_share": [{"unit_key", "job_name", "grow_name", "role", "top", "mid", "diff"}]}}
```
  `share` 는 역할 안 비중, `top_share_index = (전체 상위권 안 그 단위 비중) / share`. `set_diversity` 는 `세트 없음` 을 한 값으로 넣은 정규화 엔트로피(값 1개면 0). `gaps` 는 지표마다 `|diff|` 큰 순 5개, `insufficient` 칸 제외. 숫자는 소수 넷째 자리 반올림.

- [ ] **Step 1: 시험 작성**

```python
def test_parse_equipment_fixture():      # equipment.json → 칭호 제외 슬롯 수 기준 평균, set_name None
def test_top_share_index():              # 딜러 100명 중 A 30명, 전체 상위권 10명 중 A 6명 → A 의 index == 2.0
def test_insufficient_segment():         # n=5 < min_n → insufficient True, gaps 에 없음
def test_balance_is_public_safe():       # build_balance 결과에 assert_public_safe(known_ids=표본 고유 코드) 통과
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS → Step 5: 커밋·push** `feat: 장비 수집과 직업 밸런스 집계`

### Task 6: 파이프라인 명령과 첫 실제 실행

**Files:**
- Create: `src/dnfi/pipeline.py`, `src/dnfi/__main__.py`
- Modify: `Makefile`(`all` 대상 추가: 수집부터 페이지까지 한 줄, 설계서 2장)
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: Task 1~5 전부
- Produces:
  - 단계 이름: `"collect"`, `"analyze"`, `"report"`(Task 10), `"site"`(Task 11). 단계 표 `STAGES: dict[str, Callable[[Context], None]]` 에 등록하는 방식이라 뒤 작업이 단계를 덧붙인다.
  - `Context`(dataclass): `as_of: date`, `settings: Settings`, `root: Path`, `client: NeopleClient | None`, `llm: Callable[[str, str], str] | None`, `raw_dir: Path`(=`root/data/raw/<날짜>`), `stage_dir: Path`(공개 전 임시 폴더), `meta: dict`, `known_ids: set[str]`, `known_names: set[str]`
  - `run(as_of: date, stages: Sequence[str], settings: Settings, *, root: Path = Path("."), client=None, llm=None, purge_raw: bool = False) -> dict` — 단계를 순서대로 돌리고, 모두 성공하면 `stage_dir` 의 파일을 `public/data/<날짜>/` 로 옮기고 `public/data/index.json` 을 갱신한다. 하나라도 실패하면 공개 폴더를 건드리지 않고 예외를 다시 던진다. `purge_raw` 면 성공·실패와 상관없이 `raw_dir` 을 지운다.
  - collect 산출(원본): `raw_dir/census.parquet`, `raw_dir/equipment.parquet`, `raw_dir/collect_stats.json`
  - analyze 산출(공개): `balance.json`, `meta.json`(`{"date", "started_at", "finished_at", "calls_by_stage", "seconds_by_stage", "census": collect 통계 중 수치만, "settings": 비밀값 뺀 설정}`)
  - `index.json`: `[{"date": "YYYY-MM-DD", "files": [...]}]` 날짜 내림차순
  - 명령: `python -m dnfi run [--date YYYY-MM-DD] [--stages collect,analyze] [--purge-raw]`, 날짜 기본값은 `now_kst().date()`

- [ ] **Step 1: 시험 작성** (녹화 파일 기반 가짜 클라이언트, `tmp_path` 를 root 로)

```python
def test_run_writes_public_and_index(tmp_path):   # balance.json, meta.json 생성, index.json 첫 항목 날짜
def test_failure_leaves_public_untouched(tmp_path):  # analyze 에서 예외 → public/data/<날짜> 없음, 예외 전파
def test_purge_raw_always(tmp_path):              # 실패해도 raw_dir 없음
def test_meta_has_no_secrets(tmp_path):           # meta.json 에 키 문자열 없음
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS**
- [ ] **Step 5: 첫 실제 실행.** Run: `.venv/bin/python -m dnfi run --stages collect,analyze` → `public/data/<오늘>/meta.json` 의 총 걸린 시간과 호출 수를 확인한다. 60분을 넘으면 `DNFI_WORKERS` 를 먼저 올리고, 그래도 넘으면 `DNFI_RATE` 를 50 까지 올린다(설계서 7장). 바꾼 기본값은 `config.py` 에 반영한다.
- [ ] **Step 6: 커밋·push.** 집계 결과(`public/data/<오늘>/`)도 함께 커밋한다. `feat: 파이프라인 명령과 첫 실제 집계`

### Task 7: GitHub Actions 일일 실행(집계 쌓기 먼저)

**Files:**
- Create: `.github/workflows/daily.yml`
- Test: `tests/test_workflow.py`

**Interfaces:**
- Consumes: `python -m dnfi run`

워크플로 내용: `schedule: cron "0 18 * * *"`(한국 시간 03:00)와 `workflow_dispatch`. `concurrency: daily`. `permissions: contents: write`. 단계: checkout → setup-python 3.11 → `pip install -e '.[dev]'` → `pytest -q` → `python -m dnfi run --stages collect,analyze --purge-raw`(env `NEOPLE_API_KEY: ${{ secrets.NEOPLE_API_KEY }}`) → `if: always()` 로 `rm -rf data/raw` → `public/data` 만 `git add` 해서 바뀐 게 있으면 `github-actions[bot]` 이름으로 커밋·push.

- [ ] **Step 1: 시험 작성** (PyYAML 로 읽어 검사)

```python
def test_schedule_and_manual_trigger()
def test_no_raw_artifacts():            # 어떤 단계도 data/raw 를 업로드하지 않음, upload-artifact 사용 없음
def test_raw_removed_always():          # if: always() 이고 run 에 "rm -rf data/raw"
def test_only_public_data_committed():  # git add 대상이 public/data 뿐
```

- [ ] **Step 2: 실패 확인 → Step 3: 작성 → Step 4: `make test` PASS**
- [ ] **Step 5: main 에 합치고 push.** 일일 실행은 기본 브랜치에서만 돌기 때문에 여기서 `feat/pipeline` 을 main 에 합친다(fast-forward). 사용자에게 요청: 저장소 Settings → Secrets and variables → Actions 에 `NEOPLE_API_KEY` 추가, Actions 탭에서 "Run workflow" 한 번 실행.
- [ ] **Step 6: 첫 Actions 실행 결과 확인.** 저장소에 `public/data/<날짜>/` 커밋이 생겼는지 `git fetch && git log origin/main -3` 로 확인. 이후 작업은 다시 `feat/pipeline` 에서 한다.

### Task 8: 타임라인 수집과 성장 구간별 참여율(4.1 가)

**Files:**
- Create: `src/dnfi/collect/timeline.py`, `src/dnfi/analysis/journey.py`
- Modify: `src/dnfi/pipeline.py`(collect·analyze 에 등록)
- Test: `tests/test_timeline.py`, `tests/test_participation.py`

**Interfaces:**
- Consumes: `windows_back`, `fmt_api`, `now_kst`, `stratified_sample`, `pmap`
- Produces:
  - `fetch_events(client, server_id: str, character_id: str, start: datetime, end: datetime, *, stage: str) -> list[dict]` — `next` 를 따라가며 `{"code": int, "at": "YYYY-MM-DD HH:MM", "rarity": str | None}` 목록(`rarity` 는 `data.itemRarity`).
  - `fetch_history(client, server_id, character_id, end: datetime, days: int, *, stage: str) -> list[dict]` — `windows_back` 구간마다 `fetch_events`.
  - 사건 묶음 상수(`journey.py`): `RAID = {201, 210}`, `LEGION = {209}`, `ACQUIRE = set(range(501, 522)) | set(range(550, 558))`, `ENHANCE = set(range(401, 500))`, `HIGH_RARITY`(Task 5 와 같은 값을 `balance.py` 에서 가져옴)
  - collect 산출(원본): `raw_dir/participation_events.parquet`(열 `pid`, `code`, `at`, `rarity`, `pid` 는 표본 안 순번), `raw_dir/participation_sample.parquet`(`pid`, `unit_key`, `role`, `band10`)
  - `participation(sample: pd.DataFrame, events: pd.DataFrame, as_of: datetime) -> dict` → `{"bands": [{"band10", "n", "insufficient", "d90": {"any", "legion", "raid", "high_item"}, "d30": {...}}], "by_role": {"dealer": [...], "buffer": [...]}}`. 비율은 0~1, 소수 넷째 자리. `high_item` 은 `ACQUIRE` 사건 중 `rarity in HIGH_RARITY`.
  - analyze 산출(공개): `journey.json` 의 `participation` 키

- [ ] **Step 1: 시험 작성**

```python
def test_fetch_events_follows_next():       # 두 쪽 가짜 응답 → 사건 합쳐짐, 두 번째 호출은 next 만 보냄
def test_fetch_history_windows_ok():        # 365일 → 5번 이하 구간 호출, 모두 90일 이하
def test_participation_rates():             # band 9 에 10명 중 레이드 4명 → raid 0.4, 30일 밖 사건은 d30 에서 빠짐
def test_participation_empty_timeline():    # 사건 0건 캐릭터도 n 에 들어가고 any 비율을 낮춤
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현(표본 크기 `participation_per_band` × 단위 × 10구간, 각 1구간 90일) → Step 4: `make test` PASS → Step 5: 커밋·push** `feat: 타임라인 수집과 성장 구간별 참여율`

### Task 9: 상위권 휴식·복귀(4.1 나)

**Files:**
- Create: `content/updates.yaml`
- Modify: `src/dnfi/analysis/journey.py`, `src/dnfi/pipeline.py`
- Test: `tests/test_rest_return.py`

**Interfaces:**
- Consumes: `fetch_history`, `stratified_sample`(상위권만, `rest_per_unit`)
- Produces:
  - `find_returns(days: Sequence[date], gap_days: int) -> list[date]` — 정렬된 활동일에서 앞 활동일과의 차이가 `gap_days` 이상인 날.
  - `load_updates(path: Path) -> list[dict]` — `[{"date": "YYYY-MM-DD", "name": str, "source": url}]`, 파일이 없거나 비면 `[]`.
  - `rest_return(events: pd.DataFrame, as_of: date, *, gap_days: int, sensitivity: Sequence[int], min_active_days: int, seed: int, updates: list[dict], min_n: int) -> dict` →

```
{"eligible", "excluded_low_activity",
 "returns": {"30": int, "14": int, "60": int}, "returning_share",
 "after_return": [{"window": 7 | 30, "group": "복귀" | "계속 활동", "n", "insufficient",
                   "raid_legion_mean", "high_item_mean", "enhance_mean"}],
 "status": {"active_30d_share", "no_record_30d_share"},
 "weekly_returns": [{"week_start", "returns"}], "updates": [...]}
```
  복귀 후 구간은 `[d, d + window)` 이고 `d + window <= as_of` 인 복귀만 넣는다. 계속 활동 쪽은 복귀가 없는 대상 캐릭터마다 활동일 중 `d + 30 <= as_of` 인 날 하나를 `numpy.random.default_rng(seed)` 로 고른다.
  - collect 산출(원본): `raw_dir/rest_events.parquet`(1년치, `pid` 로만)
  - `content/updates.yaml`: 최근 1년 큰 업데이트 날짜를 공식 공지에서 찾아 출처 링크와 함께 넣는다. 찾지 못하면 빈 목록으로 두고 페이지에 "업데이트 날짜 미입력"이 보이게 한다.

- [ ] **Step 1: 시험 작성**

```python
def test_find_returns_threshold_inclusive():   # [d, d+30, d+31] , 30 → [d+30]
def test_low_activity_excluded():              # 활동일 19일 → excluded_low_activity 1
def test_after_return_truncated_window():      # as_of 가 복귀 10일 뒤 → window 7 에만 들어가고 30 엔 없음
def test_sensitivity_counts_monotonic():       # returns["14"] >= returns["30"] >= returns["60"]
def test_baseline_seeded():                    # 같은 seed 두 번 → 같은 결과
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS**
- [ ] **Step 5: 실제 실행으로 시간 확인.** Run: `.venv/bin/python -m dnfi run --stages collect,analyze` → meta 의 총 시간이 설계서 7장 기준 안인지 확인하고, 넘으면 `rest_per_unit`·`participation_per_band` 를 줄인다(줄인 값과 이유를 커밋 메시지에).
- [ ] **Step 6: 커밋·push** `feat: 상위권 휴식·복귀 분석`

### Task 10: LLM 리포트와 숫자 검증

**Files:**
- Create: `src/dnfi/report/__init__.py`, `src/dnfi/report/payload.py`, `src/dnfi/report/verify.py`, `src/dnfi/report/generate.py`, `src/dnfi/report/claude.py`, `src/dnfi/report/prompt.md`
- Modify: `src/dnfi/pipeline.py`(report 단계), `.github/workflows/daily.yml`(단계에 report 추가, `ANTHROPIC_API_KEY` env)
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: 오늘·7일 전 `balance.json`, `journey.json`(7일 전은 `public/data/<날짜-7>/` 에 없으면 `None`)
- Produces:
  - `build_payload(today: dict, prev: dict | None) -> dict` — `{"today": {...요약 수치}, "prev_date": str | None, "changes": {...}}`. 변화량(직업 비중 변화 상위 3, 구간별 레이드 참여율 변화, 복귀 수 변화)은 여기서 미리 계산한다. LLM 이 직접 빼기를 하지 않게 하기 위해서다.
  - `extract_numbers(text: str) -> list[Decimal]` — `1,234`, `12.5%`, `+3.2%p`, `-4` 를 절댓값으로.
  - `allowed_numbers(payload: dict) -> set[Decimal]` — 수치 잎마다 소수 0~2자리 반올림, 0~1 사이 값은 ×100 의 0~1자리 반올림, 그리고 0~10 정수, 14, 30, 60, 90, 365, payload 안 날짜의 연·월·일.
  - `BANNED = ("강하다", "약하다", "강한 직업", "약한 직업", "세다", "강캐", "약캐", "사기", "OP", "성능이 좋", "성능이 나쁘", "너프가 필요", "상향이 필요")`
  - `verify_report(text: str, payload: dict) -> list[str]` — 문제 목록(모르는 숫자, 금지 표현).
  - `Report`(dataclass): `date`, `markdown`, `verified: bool`, `problems: list[str]`, `model: str | None`, `skipped: bool`
  - `generate_report(payload: dict, llm: Callable[[str, str], str] | None, *, model: str, date: str) -> Report` — `llm` 이 `None` 이거나 호출이 예외를 내면 `skipped=True`. 검증 실패면 문제 목록을 붙여 한 번 다시 쓰게 하고, 또 실패하면 `verified=False` 로 그대로 둔다.
  - `make_claude_llm(api_key: str, model: str, max_tokens: int = 2000) -> Callable[[str, str], str]` — (system, user) → 본문 텍스트. 구현 전에 claude-api 스킬을 읽고 모델 이름을 확인한다.
  - report 산출(공개): `report.json`(`Report` 를 dict 로)

- [ ] **Step 1: 시험 작성**

```python
def test_invented_number_flagged():      # payload 에 없는 "37.9%" → 문제 1개
def test_ratio_as_percent_allowed():     # payload 0.125 → "12.5%" 허용
def test_banned_phrase_flagged():        # "버서커가 강하다" → 문제
def test_retry_then_verified():          # 가짜 llm 이 틀린 글 → 맞는 글 → verified True, 호출 2번
def test_twice_bad_marks_unverified():   # 두 번 다 틀림 → verified False, problems 남음
def test_no_llm_skips():                 # llm None → skipped True, 예외 없음
def test_no_prev_day():                  # prev None → changes 비어 있고 정상 생성
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS**
- [ ] **Step 5: 실제 한 번 생성.** `ANTHROPIC_API_KEY` 가 `.env` 에 있으면 `--stages report` 로 오늘 리포트를 만들어 내용과 검증 결과를 확인한다. 없으면 사용자에게 키를 요청하고 건너뛴다.
- [ ] **Step 6: 커밋·push** `feat: LLM 요약 리포트와 숫자 검증`

### Task 11: 정적 페이지와 GitHub Pages

**Files:**
- Create: `src/dnfi/site/__init__.py`, `src/dnfi/site/build.py`, `src/dnfi/site/findings.py`, `src/dnfi/site/charts.py`, `src/dnfi/site/templates/{base,index,journey,balance,reports,method}.html`, `src/dnfi/site/static/style.css`
- Modify: `src/dnfi/pipeline.py`(site 단계), `.github/workflows/daily.yml`(Pages 배포 작업 추가)
- Test: `tests/test_site.py`

**Interfaces:**
- Consumes: `public/data/` 전체, `content/updates.yaml`, `content/hypotheses.yaml`(Task 12, 없으면 가설 칸 숨김)
- Produces:
  - `pick_findings(today: dict, prev: dict | None, k: int = 5) -> list[str]` — 규칙: 역할별 쏠림 지수 최고·최저 단위, 레이드 참여율이 가장 크게 꺾이는 이웃 구간, 7일 전 대비 비중 변화 최대 단위, 복귀 수 변화. `insufficient` 칸 제외, 성능 판단 표현 없음(`BANNED` 재사용 검사).
  - `build_site(public_dir: Path, out_dir: Path, *, content_dir: Path = Path("content")) -> None` — `out_dir`(=`site/_build`)에 `index.html`, `journey.html`, `balance.html`, `reports.html`, `method.html`, `data/`(공개 JSON 복사), `style.css`.
  - 모든 페이지 위에 `마지막 갱신: YYYY-MM-DD HH:MM (한국 시간)`(meta.json 의 finished_at), 아래에 Global Constraints 의 고정 문구.
  - 탭별 차트: 밸런스 탭은 직업 비중·쏠림 지수·상위/중위 차이와 `index.json` 의 모든 날짜로 그린 직업 비중 추이(패치 전후 변화), 성장 구간·복귀 탭은 구간별 단계 참여율과 주별 복귀 수에 `updates` 날짜 세로선.
  - 차트: `charts.py` 가 Altair 로 Vega-Lite JSON 을 만들고, 페이지는 jsdelivr 의 vega·vega-lite·vega-embed 고정 버전으로 그린다. 차트 코드를 쓰기 전에 dataviz 스킬을 읽는다. 라벨은 한국어.
  - 워크플로: build 작업 뒤 `actions/upload-pages-artifact`(path `site/_build`) → `actions/deploy-pages`(`permissions: pages: write, id-token: write`). 이 산출물에는 공개 JSON 과 HTML 만 들어간다.

- [ ] **Step 1: 시험 작성** (녹화 파일로 만든 작은 `public/data` 를 `tmp_path` 에)

```python
def test_all_pages_built()
def test_footer_and_updated_time_on_every_page()
def test_unverified_report_badge():       # verified False → "검증 실패" 표시
def test_skipped_report_message():        # skipped → "오늘은 리포트가 없습니다"
def test_findings_without_prev():         # prev None → 예외 없이 k 개 이하
def test_site_has_no_identifiers():       # out_dir 모든 파일 문자열에 known_ids·known_names 없음
def test_workflow_pages_artifact_path():  # upload-pages-artifact path == "site/_build"
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS**
- [ ] **Step 5: 로컬 미리보기.** `make site` 후 `python -m http.server -d site/_build 18100` 로 띄워 화면을 사진으로 찍어 확인한다(차트 렌더, 한국어 라벨, 표본 부족 표시).
- [ ] **Step 6: main 에 합치고 push.** 사용자에게 요청: Settings → Pages → Source 를 "GitHub Actions" 로, Secrets 에 `ANTHROPIC_API_KEY` 추가, Run workflow 한 번. 배포된 주소가 열리는지 확인한다.
- [ ] **Step 7: 커밋·push** `feat: 결과 페이지와 Pages 배포`

### Task 12: README, 개선 가설, 마무리

**Files:**
- Create: `README.md`, `content/hypotheses.yaml`, `src/dnfi/readme.py`
- Modify: `src/dnfi/__main__.py`(`readme` 하위 명령)
- Test: `tests/test_readme.py`

**Interfaces:**
- Produces:
  - `content/hypotheses.yaml`: `{"base_date": "YYYY-MM-DD", "items": [{"tab": "journey" | "balance", "title": str, "text": str, "metrics": {이름: "balance.jobs[unit_key=...].top_share_index" 같은 경로}}]}`. 글 속 `{이름}` 은 기준 날짜 집계에서 값을 끼워 넣는다.
  - `render_text(template: str, metrics: dict[str, str], data: dict) -> str` — 경로를 못 찾으면 `KeyError`(조용히 빈칸 금지).
  - `python -m dnfi readme --base-date YYYY-MM-DD` — README 의 `<!-- findings:start -->` ~ `<!-- findings:end -->` 사이를 기준 날짜 핵심 발견으로 다시 쓴다.
  - README 내용: 한 줄 소개, 페이지 주소, 구조 그림, 핵심 발견(자동 칸), 실행 방법, 정의와 한계, 약관 준수 방식, 출처 표기 문구.

- [ ] **Step 1: 시험 작성**

```python
def test_render_text_fills_from_data()
def test_render_text_missing_path_raises()
def test_readme_block_replaced_only_between_markers()
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: `make test` PASS**
- [ ] **Step 5: 가설 초안.** 실제 집계를 보고 탭마다 2~3개 초안을 쓴다(지표 경로와 함께). 사용자에게 고쳐 달라고 요청한다.
- [ ] **Step 6: 최종 점검.** `git grep -nE "characterName|characterId|adventureName"` 이 코드·시험 안 처리 구문 말고는 없어야 하고, `public/` 아래에는 하나도 없어야 한다. 페이지 화면 사진을 README 에 넣는다.
- [ ] **Step 7: 커밋, main 에 합치고 push** `docs: README 와 개선 가설 초안`
