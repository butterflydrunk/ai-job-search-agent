import psycopg2
import logging
from config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD

# Настраиваем логирование
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

def get_connection():
    """Создает и возвращает подключение к базе данных Supabase PostgreSQL."""
    if not DB_PASSWORD:
        logger.warning("DB_PASSWORD не задан в .env! Подключение к базе данных может не удаться.")
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD
    )

def is_job_processed(job_id: str) -> bool:
    """Проверяет, была ли вакансия уже обработана (сохранена в базе данных)."""
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        query = "SELECT 1 FROM public.jobs WHERE job_id = %s LIMIT 1;"
        cursor.execute(query, (job_id,))
        res = cursor.fetchone()
        return res is not None
    except Exception as e:
        logger.error(f"Ошибка при проверке дубликата вакансии {job_id} в БД: {e}")
        return False
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def save_job(job_data: dict) -> bool:
    """
    Сохраняет вакансию в базу данных или обновляет оценки при конфликте ID.
    
    Ожидает словарь со следующими ключами:
    - job_id, url, title, company_name, location, posted_at, description,
      score, score_reason, recommendation, source
    """
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        query = """
        INSERT INTO public.jobs (
            job_id,
            url,
            title,
            company_name,
            location,
            posted_at,
            description,
            score,
            score_reason,
            recommendation,
            source,
            cover_letter
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (job_id) DO UPDATE SET
            score = EXCLUDED.score,
            score_reason = EXCLUDED.score_reason,
            recommendation = EXCLUDED.recommendation,
            cover_letter = EXCLUDED.cover_letter
        RETURNING job_id;
        """
        
        values = (
            job_data.get("job_id"),
            job_data.get("url"),
            job_data.get("title"),
            job_data.get("company_name"),
            job_data.get("location"),
            job_data.get("posted_at"),
            job_data.get("description"),
            job_data.get("score"),
            job_data.get("score_reason"),
            job_data.get("recommendation"),
            job_data.get("source", "LINKEDIN"),
            job_data.get("cover_letter", "")
        )
        
        cursor.execute(query, values)
        conn.commit()
        logger.info(f"Вакансия успешно сохранена в БД: {job_data.get('job_id')} - {job_data.get('title')} ({job_data.get('company_name')})")
        return True
    except Exception as e:
        logger.error(f"Ошибка при сохранении вакансии {job_data.get('job_id')} в БД: {e}")
        if conn:
            conn.rollback()
        return False
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
