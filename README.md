# 권한 기반 RAG PoC

JWT 로그인으로 사용자의 역할·부서를 확인하고, 그 권한 안의 문서만 검색해 Claude가 답하는 Streamlit 앱입니다.
설계: [`docs/superpowers/specs/2026-12-24-rbac-rag-poc-design.md`](docs/superpowers/specs/2026-12-24-rbac-rag-poc-design.md) · 구현 계획: [`docs/superpowers/plans/2026-12-24-rbac-rag-poc.md`](docs/superpowers/plans/2026-12-24-rbac-rag-poc.md)

> 요구사항: Python 3.11+, PostgreSQL + pgvector, Anthropic·OpenAI API 키. LLM은 Claude(`claude-haiku-5-5`), 임베딩은 OpenAI `text-embedding-3-small`입니다.

## 실행
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env     # DATABASE_URL, JWT_SECRET, SEED_PASSWORD, ADMIN_PASSWORD, ANTHROPIC_API_KEY, OPENAI_API_KEY 입력
createdb rbac_rag_poc && createdb rbac_rag_poc_test   # PostgreSQL + pgvector 필요
.venv/bin/python ingest.py        # 스키마 생성 + 샘플 문서 12개 적재 + 사용자 시드
.venv/bin/streamlit run app.py
```
시드 사용자(비밀번호는 `.env`: member는 `SEED_PASSWORD`, admin은 별도 `ADMIN_PASSWORD`): `admin`(admin/hr), `alice`(member/hr), `bob`(member/dev), `carol`(member/sales)

테스트: `.venv/bin/pytest -m "not slow"` (OpenAI 실제 호출 테스트는 `-m slow`)

## 샘플 문서
`sample_docs/`의 `.md` 12개(인사·개발·영업 부서 문서, 전사 공개 문서, 관리자 전용 문서)가 저장소에 포함돼 있습니다.
각 파일 맨 위 `title` / `dept`(`hr`·`dev`·`sales`·`all`=전사 공개) / `min_role`(`member`·`admin`) 이 접근 권한이 됩니다.
문서를 더 시험하려면 같은 형식의 `.md`를 `sample_docs/`에 넣고 `ingest.py`를 다시 실행하세요(다시 실행하면 DB의 문서 목록이 파일 기준으로 초기화되고, 화면에서 바꾼 문서 권한도 파일 값으로 돌아갑니다).
뉴스 기사 같은 외부 저작물 문서는 저장소에 올리지 않습니다. `sample_docs/*-news-*.md`는 `.gitignore`에 들어 있습니다.

## 구조
| 파일 | 역할 |
|---|---|
| `app.py` | Streamlit UI (로그인 / 채팅 / 사이드바 권한), JWT를 쿠키에 저장 |
| `auth.py` | bcrypt, JWT 발급·검증 (HS256, 30분) |
| `access.py` | 검증된 토큰 → `AccessContext(username, role, dept)` |
| `admin.py` | 관리자 전용 권한 관리(사용자 역할·부서, 문서 부서·필요 역할). 모든 함수가 actor를 다시 확인 |
| `session.py` | 신원에 묶인 채팅 기록, 오류 메시지 은닉 |
| `rag.py` | `search()`가 유일한 DB 검색 경로. 권한 필터를 SQL `WHERE`에서 강제 → Claude 답변 (LangGraph) |
| `embed.py`, `ingest.py` | OpenAI `text-embedding-3-small`(1536차원), 문서 적재 |

## 권한 규칙
역할 rank: member=1, admin=2. 문서는 `dept`(NULL=전사 공개)와 `min_rank`를 가집니다.
admin은 모든 부서, member는 전사 공개 + 자기 부서 문서 중 `min_rank <= rank`인 것만 검색됩니다.
권한 밖 문서는 검색 결과·LLM 프롬프트에 들어가지 않습니다.

## 수동 시연 결과 (2026-12-24, ego-browser)
- 잘못된 비밀번호 → 오류 표시 / 로그인 후 새로고침해도 유지 / 로그아웃 후 새로고침 → 로그인 화면
- 같은 질문 "연봉 기준이 뭐야?": alice·bob은 "접근 가능한 문서에서 찾을 수 없습니다.", admin은 연봉 밴드 답변
- 쿠키 값을 임의 문자열로 바꾸면 → "세션이 만료되었거나 유효하지 않습니다" + 로그인 화면

## 권한 관리 화면
admin으로 로그인하면 사이드바 메뉴에 `🛠 권한 관리`가 보입니다(member에게는 보이지 않고 서버에서도 거부).
사용자 탭에서 역할·부서를, 문서 탭에서 문서의 부서(전사 공개 포함)와 필요 역할을 바꾸고 저장하면 즉시 적용됩니다.
요청마다 토큰으로 사용자를 식별한 뒤 역할·부서는 **DB의 현재 값**을 읽으므로 재로그인이 필요 없습니다. 자기 자신의 admin 권한은 내릴 수 없습니다.
수동 확인(2026-12-24): alice를 hr→dev로 바꾸자 dev 배포 문서만 답하고 hr 연차 문서는 답하지 못함 / 로그인 상태에서 권한을 바꿔도 재로그인 없이 반영.

## 한계 (PoC)
- 쿠키가 HttpOnly가 아니고(Streamlit 컴포넌트가 JS로 저장), 토큰은 서버에서 폐기할 수 없고 만료(30분)까지 유효합니다(권한은 매 요청 DB에서 읽음).
- 리프레시 토큰·회원가입·비밀번호 재설정 없음. 문서·질문 텍스트가 OpenAI로 전송됩니다.
- 운영 전환 시 Postgres Row Level Security로 DB 레벨 강제를 추가하는 것을 권장합니다.
