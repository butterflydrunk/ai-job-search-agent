import logging
import time
from config import (
    CANDIDATE_NAME, CANDIDATE_EMAIL, CANDIDATE_MOBILE,
    MAX_JOBS_TO_PROCESS
)
from scrapers import (
    search_hh_vacancies, fetch_hh_job_detail,
    search_habr_vacancies, fetch_habr_job_detail,
    search_linkedin_vacancies, fetch_linkedin_job_detail,
    search_fl_vacancies, fetch_fl_job_detail,
    search_freelanceru_vacancies, fetch_freelanceru_job_detail
)
import asyncio
from ai_agent import fetch_cv_content, generate_profile_strategy, score_job_vacancy, score_job_vacancy_async
from database import is_job_processed, save_job
from actions import add_jobs_to_google_sheet, send_telegram_summary, send_daily_email_summary

# Настройка глобального логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("job_search.log", encoding="utf-8")
    ]
)
logger = logging.getLogger("Orchestrator")

def build_cold_email(job: dict) -> str:
    """Генерирует сопроводительное письмо для вакансии по шаблону из n8n."""
    title = job.get("title", "")
    company = job.get("company_name", "")
    
    email_body = (
        f"Subject: Application for {title} role\n\n"
        f"Hi Team,\n\n"
        f"I came across the job posting for {title} at {company} and believe my background aligns well. "
        f"I'm confident that I can contribute effectively to the team.\n\n"
        f"I have attached my resume for review and look forward to hearing from you.\n\n"
        f"Thanks,\n"
        f"{CANDIDATE_NAME}\n"
        f"{CANDIDATE_MOBILE}"
    )
    return email_body

def main():
    logger.info("=== Запуск AI-Агента Поиска Работы ===")
    start_time = time.time()
    
    # Шаг 1: Загрузка резюме и генерация стратегии
    cv_content = fetch_cv_content()
    strategy = generate_profile_strategy(cv_content)
    
    logger.info(f"Сгенерированные роли: {strategy.primaryRoles}")
    logger.info(f"Поисковые запросы: {strategy.searchQueries}")
    logger.info(f"Исключения в названиях: {strategy.exclusions}")
    
    # Шаг 2: Параллельный сбор вакансий по всем запросам со всех платформ
    raw_vacancies = []
    
    for query in strategy.searchQueries:
        logger.info(f"--- Запуск сбора по запросу: '{query}' ---")
        
        # 2.1 Сбор с HH.ru
        try:
            hh_list = search_hh_vacancies(query, limit=10)
            raw_vacancies.extend(hh_list)
        except Exception as e:
            logger.error(f"Ошибка при поиске на HH.ru по запросу '{query}': {e}")
            
        # 2.2 Сбор с Хабр Карьеры
        try:
            habr_list = search_habr_vacancies(query, limit=10)
            raw_vacancies.extend(habr_list)
        except Exception as e:
            logger.error(f"Ошибка при поиске на Хабре по запросу '{query}': {e}")
            
        # 2.3 Сбор с LinkedIn
        try:
            li_list = search_linkedin_vacancies(query, limit=10)
            raw_vacancies.extend(li_list)
        except Exception as e:
            logger.error(f"Ошибка при поиске на LinkedIn по запросу '{query}': {e}")
            
        # 2.4 Сбор с FL.ru
        try:
            fl_list = search_fl_vacancies(query, limit=10)
            raw_vacancies.extend(fl_list)
        except Exception as e:
            logger.error(f"Ошибка при поиске на FL.ru по запросу '{query}': {e}")
            
        # 2.5 Сбор с Freelance.ru
        try:
            fru_list = search_freelanceru_vacancies(query, limit=10)
            raw_vacancies.extend(fru_list)
        except Exception as e:
            logger.error(f"Ошибка при поиске на Freelance.ru по запросу '{query}': {e}")
            
        time.sleep(1.0) # Небольшая пауза между запросами для обхода лимитов
        
    # Дедупликация сырого списка по job_id
    seen_ids = set()
    unique_raw_vacancies = []
    for v in raw_vacancies:
        if v["job_id"] not in seen_ids:
            seen_ids.add(v["job_id"])
            unique_raw_vacancies.append(v)
            
    logger.info(f"Всего собрано уникальных вакансий со всех платформ: {len(unique_raw_vacancies)}")
    
    # Шаг 3: Отсечение уже обработанных в Postgres БД
    new_vacancies = []
    for v in unique_raw_vacancies:
        if not is_job_processed(v["job_id"]):
            new_vacancies.append(v)
            
    logger.info(f"Новых вакансий для обработки (после сверки с БД): {len(new_vacancies)}")
    
    # Ограничиваем максимальное количество обрабатываемых вакансий для экономии API LLM
    new_vacancies = new_vacancies[:MAX_JOBS_TO_PROCESS]
    logger.info(f"Лимит на обработку новых вакансий: {len(new_vacancies)}")
    
    matched_jobs = []
    
    # Шаг 4: Детальный сбор описаний (Синхронно)
    valid_vacancies = []
    for i, v in enumerate(new_vacancies):
        logger.info(f"Сбор описания [{i+1}/{len(new_vacancies)}]: {v['title']}")
        
        # 4.1 Скачиваем полное описание
        desc = ""
        source = v["source"]
        if source == "HEADHUNTER":
            desc = fetch_hh_job_detail(v["scrape_url"])
        elif source == "HABR_CAREER":
            desc = fetch_habr_job_detail(v["scrape_url"])
        elif source == "LINKEDIN":
            desc = fetch_linkedin_job_detail(v["scrape_url"])
        elif source == "FL_RU":
            desc = fetch_fl_job_detail(v["scrape_url"])
        elif source == "FREELANCE_RU":
            desc = fetch_freelanceru_job_detail(v["scrape_url"])
            
        if not desc:
            logger.warning(f"Не удалось получить детальное описание вакансии {v['job_id']}. Пропускаем скоринг.")
            continue
            
        v["description"] = desc
        valid_vacancies.append(v)
        time.sleep(0.2)

    # 4.2 Асинхронный ИИ-скоринг
    if valid_vacancies:
        logger.info(f"Запуск асинхронного ИИ-скоринга для {len(valid_vacancies)} вакансий...")
        async def process_all_scores(vacancies):
            tasks = [score_job_vacancy_async(v, strategy) for v in vacancies]
            return await asyncio.gather(*tasks)
            
        scores = asyncio.run(process_all_scores(valid_vacancies))
        
        # 4.3 Обработка результатов
        for v, score_res in zip(valid_vacancies, scores):
            v["score"] = score_res.score
            v["recommendation"] = score_res.recommendation
            v["score_reason"] = score_res.reason
            v["cover_letter"] = getattr(score_res, "generatedCoverLetter", "")
            
            if score_res.recommendation != "SKIP" and score_res.score >= 55:
                logger.info(f"🎯 Найдено совпадение! Скор: {score_res.score}/100, Рекомендация: {score_res.recommendation}")
                if not v.get("cover_letter"):
                    v["cover_letter"] = build_cold_email(v)
                matched_jobs.append(v)
            else:
                logger.info(f"⏭️ Пропуск вакансии. Скор: {score_res.score}/100, Причина: {score_res.reason[:100]}...")
                
            # Сохраняем в БД
            save_job(v)
        
    logger.info(f"=== Скоринг завершен. Найдено подходящих вакансий сегодня: {len(matched_jobs)} ===")
    
    # Шаг 5: Доставка результатов (Google Sheets, Telegram, Email)
    if len(matched_jobs) > 0:
        # 5.1 Записываем в Google Sheets
        add_jobs_to_google_sheet(matched_jobs)
        
        # 5.2 Отправляем сводку в Telegram
        send_telegram_summary(matched_jobs)
        
        # 5.3 Отправляем красивый HTML-отчет на почту
        send_daily_email_summary(matched_jobs)
    else:
        # Если совпадений нет, всё равно отправляем пустую сводку в Telegram/Email
        send_telegram_summary([])
        send_daily_email_summary([])
        
    elapsed = time.time() - start_time
    logger.info(f"=== Работа скрипта успешно завершена за {elapsed:.2f} сек. ===")

if __name__ == "__main__":
    main()
