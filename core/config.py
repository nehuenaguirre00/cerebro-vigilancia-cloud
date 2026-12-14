import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Repo #1: Scrapers
REPO1_OWNER = os.getenv("REPO1_OWNER", "").strip()
REPO1_NAME = os.getenv("REPO1_NAME", "scraper-normalizador-cloud-test").strip()
REPO1_TOKEN = os.getenv("REPO1_TOKEN", "").strip()

# Repo #2: Auditor y Normalizador
REPO2_OWNER = os.getenv("REPO2_OWNER", "nehuenaguirre1998").strip()
REPO2_NAME = os.getenv("REPO2_NAME", "auditor-normalizador-cloud").strip()
REPO2_TOKEN = os.getenv("REPO2_TOKEN", "").strip()

# Supabase #1 (Scrapers) y Supabase #2 (Maestro)
SUPABASE_SCRAPERS_URL = os.getenv("SUPABASE_SCRAPERS_URL", "").strip().rstrip("/")
SUPABASE_SCRAPERS_KEY = os.getenv("SUPABASE_SCRAPERS_KEY", "").strip()
SUPABASE_MAESTRO_URL = os.getenv("SUPABASE_MAESTRO_URL", "").strip().rstrip("/")
SUPABASE_MAESTRO_KEY = os.getenv("SUPABASE_MAESTRO_KEY", "").strip()

# Telegram
TELEGRAM_TOKEN = (os.getenv("TELEGRAM_TOKEN", "") or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Opcional: si es "true", además de avisar por Telegram crea una rama + Pull Request con el parche
CREAR_PR_AUTOMATICO = os.getenv("CREAR_PR_AUTOMATICO", "true").strip().lower() in ("1", "true", "si", "yes")

# Modelos Gemini (prioriza 3.1-flash-lite para razonamiento cruzado de logs + código)
MODELOS_OPERATIVOS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
]
TIMEOUT_GEMINI_SEG = 65

# Horas de enfriamiento para no repetir la misma propuesta si ya fue enviada
COOLDOWN_ALERTA_HORAS = int(os.getenv("COOLDOWN_ALERTA_HORAS", "6"))
