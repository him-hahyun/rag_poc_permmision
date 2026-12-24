"""OpenAI text-embedding-3-small embeddings (normalized), with bounded retries.

Modeled on snomed-rag-poc/embed.py. The only place that calls the embedding API.
"""
import time

import numpy as np
import openai

import config

_client: openai.OpenAI | None = None
BATCH = 100


def _get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        if not config.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY가 설정되지 않았습니다 (.env 확인).")
        _client = openai.OpenAI(api_key=config.OPENAI_API_KEY, max_retries=0)
    return _client


def _request(texts: list[str]) -> list[list[float]]:
    for attempt in range(6):
        try:
            resp = _get_client().embeddings.create(
                model=config.EMBED_MODEL, input=texts, dimensions=config.EMBED_DIM)
            rows = sorted(resp.data, key=lambda r: r.index)
            vecs = np.asarray([r.embedding for r in rows], dtype=np.float32)
            if vecs.shape != (len(texts), config.EMBED_DIM) or not np.isfinite(vecs).all():
                raise ValueError("임베딩 응답의 개수/차원 또는 값이 잘못되었습니다.")
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            if np.any(norms == 0):
                raise ValueError("0 벡터 임베딩을 받았습니다.")
            return (vecs / norms).tolist()
        except openai.AuthenticationError as exc:
            raise RuntimeError("OpenAI 인증 실패: OPENAI_API_KEY를 확인하세요.") from exc
        except (openai.RateLimitError, openai.APIConnectionError, openai.APIStatusError) as exc:
            if isinstance(exc, openai.APIStatusError) and exc.status_code != 429 and exc.status_code < 500:
                raise
            if attempt == 5:
                raise RuntimeError("OpenAI 임베딩 요청이 6회 시도 후 실패했습니다.") from exc
            time.sleep(2 ** attempt)


def embed_texts(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        out.extend(_request(texts[i:i + BATCH]))
    return out


def embed_query(text: str) -> list[float]:
    # Empty input is rejected by the API; a single space keeps odd queries from crashing.
    return _request([text.strip()[:2000] or " "])[0]
