import json
import logging
import requests
import httpx
from openai import OpenAI
from config import OPENAI_API_KEY, PROXY_HTTP, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, REQUESTS_PROXIES
from pitch_config import VACANCY, PRODUCT, SENDER

# =====================================================================
# Настройка логгера
# =====================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger(__name__)

# =====================================================================
# OpenAI клиент (с прокси, как в оригинальном ai_agent.py)
# =====================================================================
# Для OpenAI используем прямое соединение (прокси блокирует api.openai.com)
# Прокси нужен только для заблокированных ресурсов (LinkedIn, HH API и т.д.)
client = OpenAI(api_key=OPENAI_API_KEY)


# =====================================================================
# 1. Генерация питча через OpenAI
# =====================================================================
def generate_pitch(vacancy: dict, product: dict, sender: dict) -> str:
    """
    Генерирует персонализированный B2B-питч для Альпины на основе
    задач из вакансии и описания нашего продукта.
    """
    logger.info("🤖 ИИ: Генерирую питч для Альпины...")

    tasks_text = "\n".join(f"  - {t}" for t in vacancy["tasks"])

    system_prompt = """Ты — опытный B2B-продавец и технический предприниматель. 
Твоя задача: написать короткое, убедительное коммерческое предложение от имени разработчика ИИ-системы.

ПРАВИЛА:
- Пиши на русском языке
- Тон: профессиональный, но живой. Без корпоративного буллшита
- Длина: 6–9 абзацев, не больше
- Структура:
  1. Зацепка (1–2 предложения): покажи, что ты изучил их вакансию и понимаешь боль
  2. Что мы предлагаем: конкретно под их задачи (Ozon/WB ставки, VK/TG реклама, аналитика ДРР, A/B тесты)
  3. Почему это лучше, чем нанять сотрудника: готово сейчас, работает 24/7, не болеет, не уходит в отпуск
  4. Конкретный пример результата (можно гипотетический, но реалистичный)
  5. Призыв к действию: предложи демо или бесплатный пилот
- НЕ пиши списки с буллетами — только живой текст абзацами
- НЕ используй слова: «синергия», «экосистема», «инновационный»
- Подпись в конце: имя, роль, email отправителя"""

    user_content = f"""Данные вакансии:
- Компания: {vacancy['company']}
- Должность: {vacancy['title']}
- Задачи из вакансии:
{tasks_text}

Наш продукт:
- Название: {product['name']}
- Описание: {product['description']}
- Технологии: {product['tech_stack']}
- Условия: {product['offer']}

Отправитель:
- Имя: {sender['name']}
- Роль: {sender['role']}
- Email: {sender['email']}
"""

    try:
        completion = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            temperature=0.7,
            max_tokens=1200,
        )
        pitch = completion.choices[0].message.content.strip()
        logger.info("✅ Питч успешно сгенерирован!")
        return pitch
    except Exception as e:
        logger.error(f"❌ Ошибка генерации питча: {e}")
        raise


# =====================================================================
# 2. Отправка питча в Telegram (в стиле job_search агента)
# =====================================================================
def send_pitch_to_telegram(pitch: str, vacancy: dict, product: dict) -> bool:
    """
    Отправляет карточку с питчем в Telegram — в том же формате,
    что и оригинальный job_search агент.
    """
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("⚠️ TELEGRAM_BOT_TOKEN не задан. Пропускаем Telegram.")
        return False

    logger.info("📤 Telegram: Отправляю питч...")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    # --- Заголовочное сообщение (как intro в job_search) ---
    intro_text = (
        f"🤖 <b>AI Pitch Agent — Готов питч для Альпины</b>\n\n"
        f"Сгенерировал персонализированное коммерческое предложение "
        f"под вакансию <b>{vacancy['title']}</b> в <b>{vacancy['company']}</b> 👇"
    )
    # Telegram отправляем без прокси (прямое соединение)
    requests.post(
        url,
        json={"chat_id": TELEGRAM_CHAT_ID, "text": intro_text, "parse_mode": "HTML"},
        timeout=15,
    )

    # --- Карточка с питчем (как job card в job_search) ---
    # Telegram лимит — 4096 символов. Режем если длиннее.
    max_pitch_len = 3200
    pitch_display = pitch if len(pitch) <= max_pitch_len else pitch[:max_pitch_len] + "...\n\n[сокращено]"

    card = (
        f"🎯 <b>ПИТЧ ДЛЯ {vacancy['company'].upper()}</b>\n"
        f"📋 Вакансия: <b>{vacancy['title']}</b>\n"
        f"💰 Зарплата: <code>{vacancy['salary']}</code>\n"
        f"📅 Опубликована: <code>{vacancy['published']}</code>\n"
        f"⚙️ Продукт: <b>{product['name']}</b>\n\n"
        f"✉️ <b>Коммерческое предложение:</b>\n\n"
        f"{pitch_display}"
    )

    reply_markup = {
        "inline_keyboard": [
            [{"text": "🔗 Открыть вакансию", "url": vacancy["url"]}]
        ]
    }

    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": card,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": reply_markup,
    }

    try:
        response = requests.post(url, json=payload, timeout=15)
        if response.status_code == 200:
            logger.info("✅ Telegram: Питч успешно отправлен!")
            return True
        else:
            logger.error(f"❌ Telegram: Ошибка (код {response.status_code}): {response.text}")
            return False
    except Exception as e:
        logger.error(f"❌ Telegram: Исключение при отправке: {e}")
        return False


# =====================================================================
# 3. Точка входа
# =====================================================================
def main():
    logger.info("=" * 60)
    logger.info("🚀 AI Pitch Agent — Старт")
    logger.info(f"🏢 Цель: {VACANCY['company']} | {VACANCY['title']}")
    logger.info("=" * 60)

    # Шаг 1: Генерируем питч
    pitch = generate_pitch(VACANCY, PRODUCT, SENDER)

    # Шаг 2: Выводим в консоль
    print("\n" + "=" * 60)
    print("📝 СГЕНЕРИРОВАННЫЙ ПИТЧ:")
    print("=" * 60)
    print(pitch)
    print("=" * 60 + "\n")

    # Шаг 3: Отправляем в Telegram
    success = send_pitch_to_telegram(pitch, VACANCY, PRODUCT)

    if success:
        logger.info("🎉 Готово! Питч отправлен в Telegram.")
    else:
        logger.warning("⚠️ Питч сгенерирован, но в Telegram не отправлен (проверь токен в .env).")


if __name__ == "__main__":
    main()
