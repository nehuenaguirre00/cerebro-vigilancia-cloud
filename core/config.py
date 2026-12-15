import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Repo #1: Scrapers
REPO1_OWNER = os.getenv("REPO1_OWNER", "nehuenaguirre1997-blip").strip()
REPO1_NAME = os.getenv("REPO1_NAME", "scraper-normalizador-cloud-test").strip()
REPO1_TOKEN = os.getenv("REPO1_TOKEN", "").strip()

# Repo #2: Auditor y Normalizador
REPO2_OWNER = os.getenv("REPO2_OWNER", "nehuenaguirre1998").strip()
REPO2_NAME = os.getenv("REPO2_NAME", "auditor-normalizador-cloud").strip()
REPO2_TOKEN = os.getenv("REPO2_TOKEN", "").strip()

# Repo #3 (Opcional): Extractor de URLs por EAN
REPO3_OWNER = os.getenv("REPO3_OWNER", "").strip()
REPO3_NAME = os.getenv("REPO3_NAME", "").strip()
REPO3_TOKEN = os.getenv("REPO3_TOKEN", "").strip()

# Supabase #1 (Scrapers) y Supabase #2 (Maestro)
SUPABASE_SCRAPERS_URL = os.getenv("SUPABASE_SCRAPERS_URL", "").strip().rstrip("/")
SUPABASE_SCRAPERS_KEY = os.getenv("SUPABASE_SCRAPERS_KEY", "").strip()
SUPABASE_MAESTRO_URL = os.getenv("SUPABASE_MAESTRO_URL", "").strip().rstrip("/")
SUPABASE_MAESTRO_KEY = os.getenv("SUPABASE_MAESTRO_KEY", "").strip()

# Telegram
TELEGRAM_TOKEN = (os.getenv("TELEGRAM_TOKEN", "") or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Pull Requests automáticos
CREAR_PR_AUTOMATICO = os.getenv("CREAR_PR_AUTOMATICO", "true").strip().lower() in ("1", "true", "si", "yes")

# Modelos Gemini
MODELOS_OPERATIVOS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
]
TIMEOUT_GEMINI_SEG = 65

# Umbrales de vigilancia y alertas
COOLDOWN_ALERTA_HORAS = int(os.getenv("COOLDOWN_ALERTA_HORAS", "4"))
MAX_MINUTOS_SIN_CORRIDA = int(os.getenv("MAX_MINUTOS_SIN_CORRIDA", "45"))
MAX_CICLOS_SIN_PRODUCTOS_NUEVOS = int(os.getenv("MAX_CICLOS_SIN_PRODUCTOS_NUEVOS", "3"))
