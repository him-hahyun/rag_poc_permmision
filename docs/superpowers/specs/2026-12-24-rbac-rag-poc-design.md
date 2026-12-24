# 권한 기반 RAG Streamlit PoC 설계

작성일: 2026-12-24 / 상태: 승인 대기

## 1. 의도와 이유
JWT 로그인으로 사용자를 식별하고, 토큰의 권한 정보로 RAG 검색 범위를 제한한다.
같은 질문을 해도 사용자마다 접근 가능한 문서 안에서만 답이 나온다는 것을 시연하는 PoC.

## 2. 목표 / 비목표 / 안티골
**목표**
- JWT(HS256) 로그인, 새로고침 후에도 유지
- 요청마다 토큰 검증 → 역할·부서 권한 조회
- 권한 밖 문서는 검색 결과에 아예 나오지 않음(LLM에도 전달되지 않음)
- 사용자 3명(admin, 팀원 A, 팀원 B)으로 시연 가능

**비목표**
- 회원가입, 비밀번호 재설정, 리프레시 토큰, SSO
- 운영 수준 배포, 대용량 문서, 문서 업로드 UI
- Row Level Security (확장 방안으로 문서에만 기록)

**안티골**: 권한 필터가 LLM 답변 후나 프롬프트 지시로 처리되는 것. 필터는 반드시 검색 쿼리 단계에서 적용한다.

## 3. 제약 / 기술 선택
- Streamlit + LangGraph + Claude(`claude-haiku-5-5`, `snomed-rag-poc`와 동일 설정)
- 벡터 DB: 로컬 PostgreSQL 18 + pgvector, 새 DB `rbac_rag_poc` (기존 `snomed_rag*` DB는 건드리지 않음)
- 임베딩: OpenAI `text-embedding-3-small` (1536차원, 정규화). Anthropic은 임베딩 모델이 없음. `snomed-rag-poc`의 `.env`/`config.py` 설정(`OPENAI_API_KEY`, `EMBED_MODEL`, `EMBED_DIM`)을 그대로 따른다. 문서·질문 텍스트가 OpenAI로 전송됨(샘플 가상 문서만 사용). `embed.py`의 함수 하나로 분리해 교체 가능하게 하며, 모델을 바꾸면 컬럼 차원 변경과 재임베딩 필요.
- 권한 모델: 역할(`admin`/`member`) × 부서(`hr`/`dev`/`sales`). 문서마다 `min_role`, `dept`(또는 전사 공개)를 가짐. (제 기본값)
- 샘플 문서: 부서별 가상 문서 10~15개를 직접 작성. (제 기본값)

## 4. 접근 방식 (검토 결과)
- **A. 앱 레벨 `WHERE` 필터 — 선택**: 검증된 JWT로 `AccessContext`를 만들어 검색 SQL에 조건을 붙임. 단순하고 시연에 적합. 필터 누락 위험은 검색 함수 단일 진입점과 필터 필수 시그니처로 완화.
- B. Postgres RLS: DB가 강제하므로 안전하지만 세션 변수·커넥션 풀·롤 설정이 복잡해 PoC에 과함. 운영 전환 시 강화 방안으로 문서화.

## 5. 설계
```
rbac-rag-poc/
  app.py     Streamlit UI: 로그인 / 채팅 / 사이드바에 내 권한
  auth.py    bcrypt 검증, JWT 발급·검증, 쿠키 저장
  access.py  토큰 → AccessContext(user, role, dept)
  db.py      Postgres 연결, 스키마
  embed.py   OpenAI text-embedding-3-small
  ingest.py  샘플 문서 → 청크 → 임베딩 → 저장
  rag.py     권한 필터 검색 → Claude 답변 (LangGraph: 검색 → 답변)
  tests/
```
- **인증**: `users`(username, bcrypt 해시, role, dept). 로그인 성공 시 JWT 발급(만료 30분, 클레임 `sub`/`role`/`dept`). 쿠키에 저장해 새로고침 후에도 유지. 서명키는 `.env`의 `JWT_SECRET`.
- **권한 조회**: 모든 요청에서 서명·만료 검증 실패 시 로그인 화면으로. 클레임으로만 `AccessContext` 생성(클라이언트가 보낸 다른 값은 사용하지 않음).
- **저장**: `documents`(id, title, dept, min_role) / `chunks`(doc_id, content, embedding vector(1536)).
- **검색**: `rag.search(ctx, query)` 하나만 DB에 접근. SQL: `WHERE (dept IS NULL OR dept = ANY(:depts)) AND role_rank >= :min` 후 코사인 거리 순 top-k. admin은 전 부서 허용.
- **답변**: 검색된 청크만 Claude에 전달, 출처 문서명 표시. 근거가 없으면 "접근 가능한 문서에서 찾을 수 없습니다"라고 답함(권한 밖 문서의 존재 여부는 알리지 않음).

### 5.1 도식

**전체 구성**
```mermaid
flowchart LR
    U[사용자 브라우저] -->|로그인 / 질문| ST[Streamlit app.py]
    ST --> AU[auth.py<br/>bcrypt · JWT 발급/검증]
    ST --> AC[access.py<br/>토큰 → AccessContext]
    ST --> RG[rag.py<br/>LangGraph: 검색 → 답변]
    AU --> PG[(PostgreSQL 18<br/>rbac_rag_poc)]
    RG -->|권한 필터 검색 단일 진입점| PG
    RG --> EM[embed.py<br/>OpenAI text-embedding-3-small]
    RG -->|허용된 청크만| CL[Claude API<br/>claude-haiku-5-5]
    IN[ingest.py] --> EM
    IN --> PG
    subgraph PG_T[PostgreSQL 테이블]
        T1[users]
        T2[documents<br/>dept · min_role]
        T3[chunks<br/>embedding vector 1536]
    end
    PG --- PG_T
```

**로그인 흐름**
```mermaid
sequenceDiagram
    actor U as 사용자
    participant S as Streamlit
    participant A as auth.py
    participant D as PostgreSQL
    U->>S: username / password
    S->>A: 로그인 요청
    A->>D: users 조회
    D-->>A: bcrypt 해시, role, dept
    A->>A: 비밀번호 검증 후 JWT 발급 (30분, sub/role/dept)
    A-->>S: JWT
    S->>U: 쿠키에 저장 (새로고침 후에도 유지)
```

**질문 처리 흐름 (권한 필터 강제)**
```mermaid
sequenceDiagram
    actor U as 사용자
    participant S as Streamlit
    participant X as access.py
    participant R as rag.py
    participant E as embed.py
    participant D as PostgreSQL
    participant C as Claude
    U->>S: 질문
    S->>X: 쿠키의 JWT
    X->>X: 서명·만료 검증
    alt 검증 실패
        X-->>S: 거부
        S-->>U: 로그인 화면
    else 검증 성공
        X-->>S: AccessContext(user, role, dept)
        S->>R: search(ctx, query)
        R->>E: 질문 임베딩
        R->>D: WHERE 권한 조건 + 코사인 거리 top-k
        D-->>R: 허용된 청크만
        R->>C: 질문 + 허용된 청크
        C-->>R: 답변
        R-->>S: 답변 + 출처
        S-->>U: 표시
    end
```

**문서 접근 판정**
```mermaid
flowchart TD
    Q[검색 요청] --> V{JWT 유효?}
    V -- 아니오 --> L[로그인 화면]
    V -- 예 --> AD{role = admin?}
    AD -- 예 --> ALL[전 부서 문서 대상]
    AD -- 아니오 --> F[dept가 전사 공개이거나<br/>내 부서와 같고<br/>min_role 충족한 문서만]
    ALL --> VS[벡터 유사도 top-k]
    F --> VS
    VS --> LLM[Claude에 전달]
```

## 6. 검증
pytest: 위조 서명 토큰 거부, 만료 토큰 거부, member A는 타 부서 문서가 검색 결과에 없음, admin은 전체 접근, 권한 밖 문서 내용이 LLM 프롬프트에 포함되지 않음. 수동 시연: 같은 질문을 세 사용자로 비교.

## 7. 빌더에게 맡기는 것
청크 크기·top-k 값, UI 세부 배치, 샘플 문서 내용, 비밀번호 초기값(`.env` 또는 시드 스크립트).
