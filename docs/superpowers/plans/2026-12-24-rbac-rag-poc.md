# 권한 기반 RAG Streamlit PoC Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** JWT 로그인으로 사용자 권한(역할·부서)을 확인하고, 그 권한 안의 문서만 검색해 Claude가 답하는 Streamlit PoC를 만든다.

**Architecture:** 검증된 JWT → `AccessContext` → `rag.search()` 단일 진입점이 SQL `WHERE`로 권한 필터를 강제한 뒤 pgvector 유사도 검색. 허용된 청크만 LangGraph(검색→답변)로 Claude에 전달한다.

**Tech Stack:** Python 3.11+, Streamlit, PyJWT, bcrypt, psycopg 3 + pgvector, openai(`text-embedding-3-small`), LangGraph + langchain-anthropic(`claude-haiku-5-5`), pytest, PostgreSQL 18 (Homebrew, localhost:5432).

**Spec:** `/Users/hahyun/orca/workspaces/회의록-어플-개발/docs/superpowers/specs/2026-12-24-rbac-rag-poc-design.md`

## Global Constraints

- 프로젝트 디렉터리: `/Users/hahyun/orca/workspaces/회의록-어플-개발/rbac-rag-poc/` (Task 1에서 `git init`)
- DB: 새 DB `rbac_rag_poc`(테스트는 `rbac_rag_poc_test`). 기존 `snomed_rag*` DB는 건드리지 않는다.
- JWT: HS256, 만료 30분, 클레임 `sub`/`role`/`dept`/`exp`, 서명키는 `.env`의 `JWT_SECRET`.
- 역할 `admin`/`member`, 부서 `hr`/`dev`/`sales`. 문서는 `dept`(NULL=전사 공개)와 `min_role`을 가진다.
- 임베딩 OpenAI `text-embedding-3-small`, 1536차원(`dimensions=1536`), 정규화, 코사인 거리(`<=>`). 임베딩 호출은 `embed.py` 함수로만 한다.
- 설정은 `snomed-rag-poc`를 따른다: `~/Documents/실습/snomed-rag-poc/config.py`의 `EMBED_MODEL`/`EMBED_DIM`/`CLAUDE_MODEL` 기본값과 같은 이름을 쓰고, `OPENAI_API_KEY`·`ANTHROPIC_API_KEY` 값은 그 프로젝트 `.env`에서 새 `.env`로 복사한다(값을 출력·커밋하지 않는다). `DATABASE_URL`은 복사하지 않고 새 DB를 쓴다.
- 문서·질문 텍스트가 OpenAI로 전송되므로 샘플 가상 문서만 적재한다.
- 권한 필터는 검색 SQL 단계에서만 적용한다(답변 후 필터·프롬프트 지시 금지). DB에 접근하는 검색 함수는 `rag.search` 하나.
- 권한 밖 문서의 존재 여부는 답변에 드러내지 않는다. 근거 없을 때 문구: `접근 가능한 문서에서 찾을 수 없습니다.`
- 비목표: 회원가입, 비밀번호 재설정, 리프레시 토큰, SSO, 업로드 UI, RLS.
- 구현 결정(스펙의 `role_rank` 표현을 구체화): `rank(member)=1`, `rank(admin)=2`. 문서 `min_rank`가 사용자 rank 이하이면 접근 가능.

## Review Focus

1. `alg=none` 토큰 또는 다른 키로 서명한 토큰 → 거부 (Task 2)
2. 알 수 없는 `role`/`dept` 클레임(예: `superadmin`) → 거부 (Task 3)
3. 접근 가능한 문서가 하나도 없는 질문 → LLM을 호출하지 않고 고정 문구로 답함 (Task 5)
4. 빈 질문·아주 긴 질문·SQL 특수문자가 든 질문 → 오류 없이 처리, 파라미터 바인딩 사용 (Task 5)
5. 빈 아이디/비밀번호, 아이디에 SQL 특수문자 → 로그인 실패, 서버 오류 아님 (Task 2)

---

### Task 1: 프로젝트 스캐폴드와 DB 스키마

**Files:**
- Create: `rbac-rag-poc/requirements.txt`, `.env.example`, `.gitignore`, `config.py`, `db.py`, `tests/conftest.py`, `tests/test_db.py`

**Interfaces:**
- Produces: `config.DATABASE_URL: str`, `config.JWT_SECRET: str`, `config.ANTHROPIC_API_KEY`, `config.OPENAI_API_KEY`, `config.EMBED_MODEL="text-embedding-3-small"`, `config.EMBED_DIM=1536`, `config.CLAUDE_MODEL="claude-haiku-5-5"`. `db.connect() -> psycopg.Connection`, `db.init_schema(conn) -> None`(멱등, `vector` 확장·테이블 생성). pytest fixture `conn`(테스트 DB, 테스트마다 초기화).
- 스키마: `users(username PK, password_hash, role, dept)`, `documents(id serial PK, title, dept NULL, min_rank int)`, `chunks(id serial PK, doc_id FK, content, embedding vector(1536))`.

- [ ] **Step 1:** `rbac-rag-poc/`에서 `git init`, `.venv` 생성, `requirements.txt`(streamlit, extra-streamlit-components, pyjwt, bcrypt, psycopg[binary], pgvector, openai, langgraph, langchain-anthropic, python-dotenv, pytest) 설치. `.gitignore`에 `.env`, `.venv`, `__pycache__`.
- [ ] **Step 2:** `createdb rbac_rag_poc`, `createdb rbac_rag_poc_test` (postgresql@18 바이너리 사용). `.env.example`에 `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `SEED_PASSWORD` 키 이름만 작성하고, `~/Documents/실습/snomed-rag-poc/.env`에서 두 API 키 값만 새 `.env`로 복사(값은 화면에 출력하지 않는다).
- [ ] **Step 3: 실패 테스트** `tests/test_db.py::test_init_schema_creates_tables_and_is_idempotent`: `init_schema`를 두 번 호출해도 오류 없고, `information_schema`에 `users`/`documents`/`chunks`가 있으며 `pg_extension`에 `vector`가 있음을 assert. `conftest.py`의 `conn` fixture는 테스트 DB에 연결해 세 테이블을 DROP 후 `init_schema`.
- [ ] **Step 4:** `pytest tests/test_db.py -v` → FAIL (`db` 없음).
- [ ] **Step 5:** `config.py`(dotenv 로드)와 `db.py` 구현. `register_vector`로 pgvector 타입 등록.
- [ ] **Step 6:** `pytest tests/test_db.py -v` → PASS.
- [ ] **Step 7:** 커밋 `scaffold project and db schema`.

---

### Task 2: 인증 (`auth.py`)

**Files:** Create `auth.py`, `tests/test_auth.py`

**Interfaces:**
- Consumes: `db.connect`, `config.JWT_SECRET`.
- Produces:
  - `hash_password(pw: str) -> str`, `create_user(conn, username: str, password: str, role: str, dept: str) -> None`
  - `authenticate(conn, username: str, password: str) -> dict | None` (`{"username","role","dept"}`, 실패 시 None)
  - `issue_token(user: dict, secret: str | None = None, ttl_minutes: int = 30) -> str`
  - `decode_token(token: str, secret: str | None = None) -> dict` — 실패 시 `AuthError` 발생. `algorithms=["HS256"]`로 고정하고 `exp`/`sub` 필수.
  - `class AuthError(Exception)`

- [ ] **Step 1: 실패 테스트** (`tests/test_auth.py`):
  - `test_authenticate_success_and_wrong_password`: 올바르면 사용자 dict, 틀리면 None
  - `test_token_roundtrip_has_claims`: `sub`/`role`/`dept` 일치
  - `test_expired_token_rejected`: `ttl_minutes=-1` → `AuthError`
  - `test_wrong_secret_token_rejected`: 다른 secret으로 서명 → `AuthError`
  - `test_alg_none_token_rejected`: 서명 없는 `alg=none` 토큰(직접 base64 조립) → `AuthError`
  - `test_empty_and_sql_chars_login_fails_cleanly`: `("", "")`, `("' OR 1=1 --", "x")` → None, 예외 없음
- [ ] **Step 2:** `pytest tests/test_auth.py -v` → FAIL.
- [ ] **Step 3:** `auth.py` 구현. 비밀번호는 bcrypt, 쿼리는 파라미터 바인딩. 존재하지 않는 사용자도 더미 해시와 비교해 타이밍을 비슷하게 한다.
- [ ] **Step 4:** `pytest tests/test_auth.py -v` → PASS.
- [ ] **Step 5:** 커밋 `add jwt authentication`.

---

### Task 3: 접근 컨텍스트 (`access.py`)

**Files:** Create `access.py`, `tests/test_access.py`

**Interfaces:**
- Consumes: `auth.decode_token`, `auth.AuthError`.
- Produces: `@dataclass(frozen=True) AccessContext(username: str, role: str, dept: str)` with property `rank: int`(member=1, admin=2); `context_from_token(token: str, secret: str | None = None) -> AccessContext` — 검증 실패·알 수 없는 role/dept면 `AuthError`. `ROLES = {"member":1,"admin":2}`, `DEPTS = {"hr","dev","sales"}`.

- [ ] **Step 1: 실패 테스트**: `test_context_from_valid_token`(rank 값 포함), `test_unknown_role_rejected`(`role="superadmin"`으로 정상 서명한 토큰 → `AuthError`), `test_unknown_dept_rejected`, `test_invalid_token_rejected`.
- [ ] **Step 2:** `pytest tests/test_access.py -v` → FAIL.
- [ ] **Step 3:** 구현. 토큰의 클레임만 사용하고 다른 입력은 받지 않는다.
- [ ] **Step 4:** `pytest tests/test_access.py -v` → PASS.
- [ ] **Step 5:** 커밋 `add access context from token`.

---

### Task 4: 임베딩과 문서 수집 (`embed.py`, `ingest.py`, 샘플 문서)

**Files:** Create `embed.py`, `ingest.py`, `sample_docs/*.md`(10~15개), `tests/test_ingest.py`

**Interfaces:**
- Consumes: `db.connect`, `db.init_schema`.
- Produces:
  - `embed.embed_texts(texts: list[str]) -> list[list[float]]`, `embed.embed_query(text: str) -> list[float]` — OpenAI `text-embedding-3-small`, `dimensions=1536`, 정규화, 길이 1536. 클라이언트는 지연 생성, 429/5xx는 재시도(최대 6회, 지수 대기), 인증 실패는 `OPENAI_API_KEY`를 확인하라는 오류로 즉시 발생. 참고 구현: `snomed-rag-poc/embed.py`.
  - `ingest.chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[str]`
  - `ingest.ingest_document(conn, title: str, dept: str | None, min_role: str, text: str, embed=embed.embed_texts) -> int` (doc id)
  - `ingest.main()`: `sample_docs/`를 읽어 적재. 파일 첫 줄 프런트매터 `dept: hr|dev|sales|all`, `min_role: member|admin`, `title: ...`.
  - `ingest.seed_users(conn) -> None`: admin(`admin`/dept `hr`), member `alice`(hr), `bob`(dev), `carol`(sales), 초기 비밀번호는 `.env`의 `SEED_PASSWORD`.
- 샘플 문서 구성: 부서별 member용 2~3개씩(hr 인사규정·휴가, dev 배포 가이드, sales 단가표), 전사 공개 2개, admin 전용 2개(연봉 밴드, 비공개 계약 조건). 부서 간 키워드가 겹치도록 작성해 같은 질문의 답이 갈리게 한다.

- [ ] **Step 1: 실패 테스트** (`tests/test_ingest.py`, 가짜 임베더 `lambda ts: [[0.0]*1536 for _ in ts]` 주입):
  - `test_chunk_text_respects_size_and_overlap`
  - `test_ingest_document_stores_metadata`: `dept=None`·`min_rank=1` 등 컬럼값 확인, 청크 수 > 0
  - `test_ingest_admin_doc_has_min_rank_2`
  - `@pytest.mark.slow test_embed_dimension_is_1536`: 실제 OpenAI 호출로 `len(embed_query("안녕")) == 1536`이고 노름이 1에 가까움 (네트워크·키 필요, 샘플 비용 극소)
- [ ] **Step 2:** `pytest tests/test_ingest.py -v -m "not slow"` → FAIL.
- [ ] **Step 3:** `chunk_text`, `ingest_document`, `embed.py` 구현. `min_role` 문자열은 `access.ROLES`로 rank 변환.
- [ ] **Step 4:** 샘플 문서 작성, `seed_users`와 `main` 작성.
- [ ] **Step 5:** `pytest -m "not slow" -v` PASS, 이어서 `pytest -m slow -v` PASS(OpenAI 호출).
- [ ] **Step 6:** 실제 DB에 `python -c "import db; db.init_schema(db.connect())"` 후 `python ingest.py` 실행, `psql rbac_rag_poc -c "select dept,min_rank,count(*) from documents group by 1,2"`로 분포 확인.
- [ ] **Step 7:** 커밋 `add embedding, ingest, sample docs`.

---

### Task 5: 권한 필터 검색과 답변 (`rag.py`)

**Files:** Create `rag.py`, `tests/test_rag.py`

**Interfaces:**
- Consumes: `access.AccessContext`, `embed.embed_query`, `db` 연결.
- Produces:
  - `@dataclass Chunk(doc_title: str, content: str, distance: float)`
  - `search(conn, ctx: AccessContext, query: str, k: int = 4, embed=embed.embed_query) -> list[Chunk]` — 유일한 DB 검색 경로. 조건: admin은 부서 무관, 그 외는 `(d.dept IS NULL OR d.dept = %s)`; 공통으로 `d.min_rank <= %s`(= `ctx.rank`). `ORDER BY embedding <=> %s LIMIT k`.
  - `build_prompt(query: str, chunks: list[Chunk]) -> str`
  - `answer(conn, ctx, query: str, llm=None, embed=embed.embed_query) -> tuple[str, list[str]]` (답변, 출처 제목 목록). `llm`은 `.invoke(prompt) -> obj.content`를 가진 객체, 기본값은 `ChatAnthropic(model="claude-haiku-5-5")`. LangGraph `StateGraph`로 노드 `retrieve` → `generate` 구성, 청크가 없으면 `generate`에서 LLM을 호출하지 않고 `접근 가능한 문서에서 찾을 수 없습니다.` 반환.

- [ ] **Step 1: 실패 테스트** (`tests/test_rag.py`). 가짜 임베더는 문서 문구를 기반으로 한 결정적 벡터(예: 키워드별 원-핫을 1536차원에 배치)를 쓰고, 문서는 `ingest_document`로 적재(hr/dev/sales/전사/admin 전용 각 1개 이상):
  - `test_member_sees_only_own_dept_and_public`: alice(hr)의 검색 결과 제목 집합에 dev·sales·admin 전용 문서 없음
  - `test_other_member_sees_different_docs`: bob(dev)과 alice의 결과가 다름
  - `test_admin_sees_all_depts_and_admin_docs`
  - `test_forbidden_content_never_in_prompt`: 가짜 LLM이 받은 프롬프트에 권한 밖 문서의 고유 문구가 없음
  - `test_no_accessible_docs_does_not_call_llm`: 문서가 없는 부서 사용자 → 고정 문구, 가짜 LLM 호출 0회
  - `test_odd_queries_do_not_crash`: `""`, 5,000자, `"'; DROP TABLE chunks; --"` → 예외 없음, 이후 `chunks` 테이블 존재
- [ ] **Step 2:** `pytest tests/test_rag.py -v` → FAIL.
- [ ] **Step 3:** 구현. 모든 값은 psycopg 파라미터 바인딩. `build_prompt`는 "아래 문서에 근거해서만 답하고, 근거가 없으면 모른다고 답하라"를 포함.
- [ ] **Step 4:** `pytest tests/test_rag.py -v` → PASS.
- [ ] **Step 5:** 실제 키로 수동 확인: `python -c`로 alice/bob/admin에게 같은 질문(예: "연봉 기준이 뭐야?")을 던져 답이 다름을 확인.
- [ ] **Step 6:** 커밋 `add permission-filtered rag`.

---

### Task 6: Streamlit UI (`app.py`)와 마무리

**Files:** Create `app.py`, `README.md`

**Interfaces:**
- Consumes: `auth.authenticate/issue_token`, `access.context_from_token`, `rag.answer`, `db.connect`.
- Produces: 실행 가능한 앱 `streamlit run app.py`.

- [ ] **Step 1:** `app.py` 구현.
  - 쿠키 이름 `access_token`, `extra_streamlit_components.CookieManager`로 읽고 쓴다.
  - 매 렌더마다 쿠키 토큰을 `context_from_token`으로 검증. 실패/없음이면 로그인 폼만 표시, 만료 시 쿠키 삭제 후 "세션이 만료되었습니다" 안내.
  - 로그인 성공 시 토큰을 쿠키에 저장(만료 30분), 실패 시 "아이디 또는 비밀번호가 올바르지 않습니다" (어느 쪽이 틀렸는지 알리지 않음).
  - 로그인 후: 사이드바에 사용자명·역할·부서와 로그아웃 버튼, 본문은 `st.chat_input` 채팅. 답변 아래에 출처 문서명 표시.
- [ ] **Step 2:** 수동 시연(ego-browser 스킬로 브라우저 사용): ① 잘못된 비밀번호 거부 ② alice 로그인 후 새로고침해도 유지 ③ alice/bob/admin이 같은 질문에 서로 다른 답과 출처 ④ 로그아웃 후 채팅 화면 접근 불가 ⑤ 쿠키 값을 임의 문자열로 바꾸면 로그인 화면으로 돌아감. 결과를 README에 기록.
- [ ] **Step 3:** `README.md`: 실행 방법(venv, `.env`, `init_schema`, `ingest.py`, 시드 사용자), 구조, 한계(쿠키가 HttpOnly가 아님, 토큰의 role을 DB 재조회 없이 신뢰, RLS는 운영 전환 시 강화 방안).
- [ ] **Step 4:** 전체 `pytest -v` 통과 확인.
- [ ] **Step 5:** 커밋 `add streamlit ui and readme`.
