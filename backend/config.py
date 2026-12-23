import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))
DATA_DIR = Path(os.getenv("DATA_DIR", str(Path(__file__).with_name("data"))))
DATA_DIR.mkdir(parents=True, exist_ok=True)
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
APP_ACCESS_TOKEN = os.getenv("APP_ACCESS_TOKEN", "")
CORS_ORIGINS = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()]
EMBEDDING_MODE = os.getenv("EMBEDDING_MODE", "semantic")
if EMBEDDING_MODE not in {"semantic", "hash"}:
    raise ValueError("EMBEDDING_MODE must be semantic or hash")
