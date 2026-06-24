import os
from dotenv import load_dotenv

# Загружаем переменные окружения из .env
load_dotenv()

# === OpenAI & Proxy ===
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
PROXY_HTTP = os.getenv("PROXY_HTTP")
PROXY_SOCKS = os.getenv("PROXY_SOCKS")

# === Database (PostgreSQL) ===
DB_HOST = os.getenv("DB_HOST", "db.pmnuksurtdyunvahxmvy.supabase.co")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_NAME = os.getenv("DB_NAME", "postgres")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD")

# === Google Sheets & Telegram ===
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "1sx7VGjv70k5gx1VRBJTEbY1XKN34ypg0hB3j6ZaMrNA")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8537554878")

# === Gmail SMTP ===
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 465))
SMTP_USER = os.getenv("SMTP_USER", "mikhailmammeedov@gmail.com")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")

# === Candidate Profile Settings ===
CANDIDATE_NAME = "Mekan Mammedov"
CANDIDATE_EMAIL = "mikhailmammeedov@gmail.com"
CANDIDATE_MOBILE = "+91-9555444384"
YEARS_OF_EXPERIENCE = 5.1
LINKEDIN_URL = "https://www.linkedin.com/in/mekan-мammedov-154444411"
CV_URL = "https://gist.githubusercontent.com/7byjbp6x9d-pixel/73e5534c53f452197cf8d3d4003932fb/raw/resume.md"
TARGET_LOCATION = "Russia, CIS (СНГ), Remote"
REMOTE_PREFERENCE = "remote"
MAX_JOBS_TO_PROCESS = 20
JOBS_MAX_AGE_SECONDS = 86400

# Создаем словарь прокси для библиотеки requests
REQUESTS_PROXIES = None
if PROXY_HTTP:
    REQUESTS_PROXIES = {
        "http": PROXY_HTTP,
        "https": PROXY_HTTP
    }
