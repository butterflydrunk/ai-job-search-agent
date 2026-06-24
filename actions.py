import logging
import json
import requests
import smtplib
import gspread
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from google.oauth2.service_account import Credentials
from config import (
    GOOGLE_SHEET_ID, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
    SMTP_SERVER, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
    CANDIDATE_NAME, CANDIDATE_EMAIL, REQUESTS_PROXIES
)

logger = logging.getLogger(__name__)

# =====================================================================
# 1. Интеграция с Telegram
# =====================================================================

def send_telegram_summary(jobs: list) -> bool:
    """Отправляет сводку по новым вакансиям в Telegram отдельными сообщениями с кнопками."""
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN не задан в .env. Пропускаем отправку в Telegram.")
        return False
        
    logger.info(f"Telegram: Подготовка отправки сводки для {len(jobs)} вакансий...")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    if len(jobs) == 0:
        text = "🤖 <b>AI Job Search Agent — Сегодня без совпадений</b>\n\nНовых подходящих проектных/фриланс вакансий не найдено. Попробуем завтра!"
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}, proxies=REQUESTS_PROXIES, timeout=15)
        return True

    # Отправляем приветственное сообщение
    intro_text = f"🤖 <b>AI Job Search Agent — Найдено совпадений: {len(jobs)}</b>\n\nПодготовил для вас свежие фриланс-контракты и Cover Letters 👇"
    requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": intro_text, "parse_mode": "HTML"}, proxies=REQUESTS_PROXIES, timeout=15)
    
    # Отправляем каждую вакансию отдельным сообщением с кнопками
    success_count = 0
    for i, job in enumerate(jobs):
        source = str(job.get("source", "JOB")).upper()
        title = job.get("title")
        company = job.get("company_name")
        job_url = job.get("url")
        score = job.get("score", 0)
        cover_letter = job.get("cover_letter", job.get("cold_email", ""))
        
        card = (
            f"🔹 <b>{title}</b>\n"
            f"🏢 Компания: <b>{company}</b>\n"
            f"📊 Оценка ИИ: <b>{score}/100</b>\n"
            f"🌐 Источник: <code>{source}</code>\n\n"
            f"✉️ <b>Сопроводительное письмо:</b>\n"
            f"<code>{cover_letter}</code>\n"
        )
        
        reply_markup = {
            "inline_keyboard": [
                [{"text": "🔗 Открыть вакансию", "url": job_url}]
            ]
        }
        
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": card,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": reply_markup
        }
        
        try:
            response = requests.post(url, json=payload, proxies=REQUESTS_PROXIES, timeout=15)
            if response.status_code == 200:
                success_count += 1
            else:
                logger.error(f"Telegram: Ошибка отправки карточки (код {response.status_code}): {response.text}")
        except Exception as e:
            logger.error(f"Telegram: Ошибка при отправке карточки: {e}")
            
    logger.info(f"Telegram: Успешно отправлено {success_count} из {len(jobs)} карточек!")
    return success_count > 0

# =====================================================================
# 2. Интеграция с Google Sheets
# =====================================================================

def add_jobs_to_google_sheet(jobs: list) -> bool:
    """
    Добавляет подходящие вакансии в Google Sheets.
    Автоматически определяет тип авторизации (Сервисный аккаунт или OAuth2 Client).
    """
    if not GOOGLE_SHEET_ID:
        logger.warning("GOOGLE_SHEET_ID не задан в .env. Пропускаем Google Sheets.")
        return False
        
    logger.info(f"Google Sheets: Синхронизация {len(jobs)} вакансий с таблицей...")
    
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    
    try:
        # Загружаем credentials.json для автоматического выбора типа авторизации
        try:
            with open("credentials.json", encoding="utf-8") as f:
                creds_data = json.load(f)
        except Exception as file_err:
            logger.error(f"Google Sheets: Не удалось прочитать 'credentials.json': {file_err}")
            return False
            
        # 1. Если это сервисный аккаунт
        if "type" in creds_data and creds_data["type"] == "service_account":
            logger.info("Google Sheets: Обнаружен сервисный аккаунт Google. Авторизация...")
            creds = Credentials.from_service_account_file("credentials.json", scopes=scopes)
            gc = gspread.authorize(creds)
        # 2. Если это клиентский файл OAuth2 (Web/Desktop Client)
        else:
            logger.info("Google Sheets: Обнаружен Google OAuth2 клиент. Авторизация...")
            # gspread.oauth автоматически обработает авторизацию в браузере при первом запуске
            # и сохранит токен в локальный файл authorized_user.json в текущей папке
            from functools import partial
            from gspread.auth import local_server_flow
            
            # Используем порт 8080, так как он разрешен в Google Cloud Console (credentials.json)
            flow = partial(local_server_flow, port=8080)
            
            gc = gspread.oauth(
                authorized_user_filename='authorized_user.json',
                credentials_filename='credentials.json',
                flow=flow
            )
            
        sheet = gc.open_by_key(GOOGLE_SHEET_ID).sheet1
        
        # Получаем заголовки таблицы или создаем их, если пусто
        existing_values = sheet.get_all_values()
        if not existing_values:
            headers = [
                "JOB_ID", "JOB_SCORE", "JOB_RECOMMENDATION", "JOB_TITLE", 
                "COMPANY_NAME", "JOB_URL", "POSTED_AT", "COLD_EMAIL", "JOB_MATCH_REASON"
            ]
            sheet.append_row(headers)
            
        # Добавляем вакансии построчно
        for job in jobs:
            row = [
                job.get("job_id"),
                job.get("score"),
                job.get("recommendation"),
                job.get("title"),
                job.get("company_name"),
                job.get("url"),
                job.get("posted_at"),
                job.get("cover_letter", job.get("cold_email", "")),
                job.get("score_reason")
            ]
            sheet.append_row(row)
            
        logger.info(f"Google Sheets: Успешно добавлено {len(jobs)} строк в таблицу!")
        return True
    except Exception as e:
        logger.error(f"Google Sheets: Ошибка записи в таблицу: {e}")
        return False

# =====================================================================
# 3. Интеграция с Gmail SMTP
# =====================================================================

def send_daily_email_summary(jobs: list) -> bool:
    """Отправляет красивый HTML-отчет на почту через Gmail SMTP."""
    if not SMTP_PASSWORD:
        logger.warning("SMTP_PASSWORD не задан в .env. Пропускаем отправку почты.")
        return False
        
    logger.info(f"Gmail: Формирование HTML-отчета для {len(jobs)} вакансий...")
    
    msg = MIMEMultipart()
    msg['From'] = SMTP_USER
    msg['To'] = CANDIDATE_EMAIL
    
    if len(jobs) == 0:
        msg['Subject'] = "AI Job Search Agent — No matches today"
        body_html = """
        <div style="font-family:Arial,sans-serif;max-width:700px;margin:auto;">
          <h1 style="color:#0a66c2;">AI Job Search Agent</h1>
          <p>No matching jobs found today. Will try again tomorrow.</p>
        </div>
        """
    else:
        msg['Subject'] = f"AI Job Search Agent — {len(jobs)} matches found"
        
        job_cards = []
        for i, job in enumerate(jobs):
            source = str(job.get("source", "JOB")).upper()
            badge_color = "#0a66c2" if source == "LINKEDIN" else ("#e11d48" if source == "HEADHUNTER" else "#2563eb")
            
            card = f"""
            <div style="margin-bottom:30px;padding:20px;border:1px solid #e0e0e0;border-radius:8px;background:#ffffff;">
              <span style="background:{badge_color};color:#ffffff;padding:4px 8px;border-radius:4px;font-size:12px;font-weight:bold;text-transform:uppercase;font-family:sans-serif;">{source}</span>
              <h2 style="margin:10px 0 4px;font-family:sans-serif;font-size:18px;color:#111827;">{i + 1}. {job.get('title')}</h2>
              <p style="margin:0 0 8px;color:#666;font-family:sans-serif;">🏢 {job.get('company_name')} — <a href="{job.get('url')}" style="color:#2563eb;text-decoration:none;">{job.get('url')}</a></p>
              <p style="margin:0 0 12px;font-family:sans-serif;color:#374151;">📊 Оценка соответствия: <b>{job.get('score')}/100</b> ({job.get('recommendation')})</p>
              <h3 style="margin:12px 0 6px;font-family:sans-serif;font-size:14px;color:#4b5563;">Сопроводительное письмо</h3>
              <pre style="background:#f5f5f5;padding:12px;border-radius:6px;white-space:pre-wrap;font-size:13px;font-family:monospace;color:#1f2937;border:1px solid #e5e7eb;">{job.get('cold_email')}</pre>
            </div>
            """
            job_cards.append(card)
            
        job_cards_joined = "".join(job_cards)
        body_html = f"""
        <div style="font-family:Arial,sans-serif;max-width:700px;margin:auto;background:#f9fafb;padding:20px;border-radius:12px;">
          <h1 style="color:#0a66c2;font-family:sans-serif;font-size:24px;margin-bottom:20px;">AI Job Search Agent — {len(jobs)} matches today</h1>
          <p style="color:#4b5563;font-size:16px;">Here are today's matched jobs from all sources with cold emails ready to send:</p>
          {job_cards_joined}
          <hr style="border:0;border-top:1px solid #e5e7eb;margin:30px 0;">
          <p style="color:#999999;font-size:12px;text-align:center;">Generated by your AI Job Search Agent • Mekan Mammedov</p>
        </div>
        """
        
    msg.attach(MIMEText(body_html, 'html'))
    
    try:
        if SMTP_PORT == 465:
            try:
                server = smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, timeout=15)
            except Exception as ssl_e:
                logger.warning(f"Gmail: Ошибка SMTP_SSL на порту 465 ({ssl_e}). Пробуем порт 587 с STARTTLS...")
                server = smtplib.SMTP(SMTP_SERVER, 587, timeout=15)
                server.starttls()
        else:
            server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15)
            server.starttls()
            
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, CANDIDATE_EMAIL, msg.as_string())
        server.quit()
        logger.info("Gmail: HTML-отчет успешно отправлен на вашу почту!")
        return True
    except Exception as e:
        logger.error(f"Gmail: Ошибка отправки HTML-отчета: {e}")
        return False
