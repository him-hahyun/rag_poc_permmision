"""Runtime settings, mirroring snomed-rag-poc names. Secrets come from .env."""
import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql:///rbac_rag_poc")
JWT_SECRET = os.getenv("JWT_SECRET", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")
EMBED_DIM = int(os.getenv("EMBED_DIM", "1536"))
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
