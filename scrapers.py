import re
import json
import logging
from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests
from config import PROXY_HTTP, PROXY_SOCKS, REQUESTS_PROXIES, MAX_JOBS_TO_PROCESS

logger = logging.getLogger(__name__)

# Формируем прокси для curl_cffi
CURL_PROXIES = None
if PROXY_HTTP:
    CURL_PROXIES = {
        "http": PROXY_HTTP,
        "https": PROXY_HTTP
    }

def clean_html(html_text: str) -> str:
    """Удаляет все HTML-теги и лишние пробелы из текста."""
    if not html_text:
        return ""
    # Удаляем скрипты и стили
    soup = BeautifulSoup(html_text, "html.parser")
    for element in soup(["script", "style"]):
        element.decompose()
    # Получаем чистый текст
    text = soup.get_text(separator=" ")
    # Нормализуем пробелы
    text = re.sub(r"\s+", " ", text).strip()
    return text

# =====================================================================
# 1. Скрапер HeadHunter (HH.ru)
# =====================================================================

def search_hh_vacancies(query: str, limit: int = 15) -> list:
    """
    Ищет вакансии на HH.ru с использованием парсинга HTML через curl_cffi.
    Возвращает список словарей с метаданными.
    """
    # search_period=3 (за последние 3 дня), employment=project (проектная работа), employment=part (частичная занятость)
    search_url = f"https://hh.ru/search/vacancy?text={curl_requests.utils.quote(query)}&items_on_page={limit}&search_period=3&employment=project&employment=part"
    logger.info(f"HH.ru: Поиск ПРОЕКТНЫХ вакансий по запросу '{query}'...")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    try:
        response = curl_requests.get(
            search_url,
            headers=headers,
            impersonate="chrome120",
            timeout=15
        )
        
        if response.status_code != 200:
            logger.error(f"HH.ru: Ошибка поиска (код {response.status_code}): {response.text[:200]}")
            return []
            
        soup = BeautifulSoup(response.text, "html.parser")
        
        cards = soup.find_all(attrs={"data-qa": "vacancy-serp__vacancy"})
        if not cards:
            cards = soup.select(".vacancy-search-item__card") or soup.select(".serp-item")
            
        vacancies = []
        for card in cards[:limit]:
            title_el = card.find(attrs={"data-qa": "vacancy-serp__vacancy-title"}) or card.select_one("a.bloko-link") or card.select_one("a[data-qa='serp-item__title']")
            if not title_el:
                continue
                
            href = title_el.get("href", "")
            if not href:
                continue
                
            job_url = href.split("?")[0]
            job_id_match = re.search(r'/vacancy/(\d+)', job_url)
            if not job_id_match:
                continue
            job_id = job_id_match.group(1)
            
            company_el = card.find(attrs={"data-qa": "vacancy-serp__vacancy-employer"}) or card.select_one(".vacancy-serp-item__meta-info-company")
            company_name = company_el.get_text(strip=True) if company_el else "Unknown Company"
            company_name = re.sub(r'\s+', ' ', company_name).strip()
            
            loc_el = card.find(attrs={"data-qa": "vacancy-serp__vacancy-address"})
            location = loc_el.get_text(strip=True) if loc_el else "Remote"
            
            vacancies.append({
                "job_id": f"hh_{job_id}",
                "url": job_url,
                "scrape_url": job_url,
                "title": title_el.get_text(strip=True),
                "company_name": company_name,
                "location": location,
                "posted_at": "",
                "source": "HEADHUNTER"
            })
        
        logger.info(f"HH.ru: Найдено {len(vacancies)} вакансий по запросу '{query}'")
        return vacancies
    except Exception as e:
        logger.error(f"HH.ru: Критическая ошибка поиска: {e}")
        return []

def fetch_hh_job_detail(scrape_url: str) -> str:
    """Загружает детальное описание вакансии с HH.ru из HTML."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    try:
        response = curl_requests.get(
            scrape_url,
            headers=headers,
            impersonate="chrome120",
            timeout=10
        )
        if response.status_code != 200:
            return ""
            
        soup = BeautifulSoup(response.text, "html.parser")
        desc_el = soup.find(attrs={"data-qa": "vacancy-description"}) or soup.select_one(".vacancy-description")
        if desc_el:
            return clean_html(desc_el.decode_contents())
        return ""
    except Exception as e:
        logger.error(f"HH.ru: Ошибка детального сбора для {scrape_url}: {e}")
        return ""

# =====================================================================
# 2. Скрапер Хабр Карьера (career.habr.com)
# =====================================================================

def search_habr_vacancies(query: str, limit: int = 15) -> list:
    """Парсит HTML выдачу Хабр Карьеры с использованием curl_cffi."""
    # Добавляем фильтры для частичной занятости (part_time) и фриланса (freelance)
    search_url = f"https://career.habr.com/vacancies?q={curl_requests.utils.quote(query)}&type=all&employment_type=part_time&schedule=freelance"
    logger.info(f"Хабр: Поиск ПРОЕКТНЫХ вакансий по запросу '{query}'...")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    try:
        response = curl_requests.get(
            search_url,
            headers=headers,
            impersonate="chrome120",
            timeout=15
        )
        
        if response.status_code != 200:
            logger.error(f"Хабр: Ошибка поиска (код {response.status_code})")
            return []
            
        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select(".vacancy-card")
        
        vacancies = []
        for card in cards[:limit]:
            title_el = card.select_one(".vacancy-card__title-link")
            if not title_el:
                continue
                
            path = title_el.get("href", "")
            job_id = path.split("/")[-1] if "/" in path else ""
            if not job_id:
                continue
                
            # Извлекаем компанию
            company_el = card.select_one(".link-comp")
            company_name = company_el.get_text(strip=True) if company_el else "Unknown Company"
            
            # Извлекаем дату
            date_el = card.select_one(".basic-date")
            posted_at = date_el.get("datetime") if date_el else ""
            
            # Извлекаем геолокацию и теги
            chips = [chip.get_text(strip=True) for chip in card.select(".chip-with-icon__text")]
            location = " • ".join(chips) if chips else "Можно удалённо"
            
            vacancies.append({
                "job_id": f"habr_{job_id}",
                "url": f"https://career.habr.com{path}",
                "scrape_url": f"https://career.habr.com{path}",
                "title": title_el.get_text(strip=True),
                "company_name": company_name,
                "location": location,
                "posted_at": posted_at,
                "source": "HABR_CAREER"
            })
            
        logger.info(f"Хабр: Найдено {len(vacancies)} вакансий по запросу '{query}'")
        return vacancies
    except Exception as e:
        logger.error(f"Хабр: Критическая ошибка поиска: {e}")
        return []

def fetch_habr_job_detail(url: str) -> str:
    """Скачивает детальное описание вакансии с Хабр Карьеры."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        response = curl_requests.get(
            url,
            headers=headers,
            impersonate="chrome120",
            timeout=10
        )
        if response.status_code != 200:
            return ""
            
        soup = BeautifulSoup(response.text, "html.parser")
        # Ищем блок с описанием вакансии
        desc_el = soup.select_one(".vacancy-description__text") or soup.select_one(".style-ugc")
        if desc_el:
            return clean_html(desc_el.decode_contents())
        return ""
    except Exception as e:
        logger.error(f"Хабр: Ошибка детального сбора для {url}: {e}")
        return ""

# =====================================================================
# 3. Скрапер FL.ru
# =====================================================================

def search_fl_vacancies(query: str, limit: int = 15) -> list:
    """Ищет проектные заказы на FL.ru"""
    search_url = f"https://www.fl.ru/search/?type=projects&action=search&search_string={curl_requests.utils.quote(query)}"
    logger.info(f"FL.ru: Поиск по запросу '{query}'...")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    try:
        response = curl_requests.get(search_url, headers=headers, impersonate="chrome120", timeout=15)
        if response.status_code != 200:
            return []
            
        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select('div.b-post')
        
        vacancies = []
        for card in cards[:limit]:
            title_el = card.select_one('a[href^="/projects/"]') or card.select_one('a')
            if not title_el:
                continue
                
            href = title_el.get("href", "")
            job_url = f"https://www.fl.ru{href}" if href.startswith('/') else href
            
            job_id_match = re.search(r'/projects/(\d+)/', job_url)
            job_id = f"fl_{job_id_match.group(1)}" if job_id_match else f"fl_{hash(job_url)}"
            
            desc_el = card.select_one('.b-post__txt')
            desc_text = desc_el.get_text(strip=True) if desc_el else ""
            
            price_el = card.select_one('.b-post__price')
            price = price_el.get_text(strip=True) if price_el else ""
            if price:
                desc_text = f"Бюджет: {price}\n" + desc_text
            
            vacancies.append({
                "job_id": job_id,
                "url": job_url,
                "scrape_url": job_url,
                "title": title_el.get_text(strip=True),
                "company_name": "FL.ru Client",
                "location": "Remote",
                "posted_at": "",
                "source": "FL_RU",
                "description": desc_text
            })
            
        return vacancies
    except Exception as e:
        logger.error(f"FL.ru: Ошибка поиска: {e}")
        return []

def fetch_fl_job_detail(scrape_url: str) -> str:
    """Детальное описание для FL.ru"""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        response = curl_requests.get(scrape_url, headers=headers, impersonate="chrome120", timeout=10)
        if response.status_code != 200:
            return ""
        soup = BeautifulSoup(response.text, "html.parser")
        desc_el = soup.select_one('.b-layout__txt')
        if desc_el:
            return clean_html(desc_el.decode_contents())
        return clean_html(response.text)
    except Exception:
        return ""

# =====================================================================
# 4. Скрапер Freelance.ru
# =====================================================================

def search_freelanceru_vacancies(query: str, limit: int = 15) -> list:
    """Ищет проектные заказы на Freelance.ru"""
    search_url = f"https://freelance.ru/project/search/pro?c=&q={curl_requests.utils.quote(query)}"
    logger.info(f"Freelance.ru: Поиск по запросу '{query}'...")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    try:
        response = curl_requests.get(search_url, headers=headers, impersonate="chrome120", timeout=15)
        if response.status_code != 200:
            return []
            
        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select('div.project') or soup.select('.proj') or soup.select('div.box-shadow')
        
        vacancies = []
        for card in cards[:limit]:
            title_el = card.select_one('a.title') or card.select_one('a')
            if not title_el:
                continue
                
            href = title_el.get("href", "")
            job_url = f"https://freelance.ru{href}" if href.startswith('/') else href
            job_id = f"fru_{href.split('-')[-1].split('.')[0]}" if '-' in href else f"fru_{hash(job_url)}"
            
            desc_el = card.select_one('.description') or card.select_one('.text')
            desc_text = desc_el.get_text(strip=True) if desc_el else ""
            
            price_el = card.select_one('.cost') or card.select_one('.price')
            price = price_el.get_text(strip=True) if price_el else ""
            if price:
                desc_text = f"Бюджет: {price}\n" + desc_text
                
            vacancies.append({
                "job_id": job_id,
                "url": job_url,
                "scrape_url": job_url,
                "title": title_el.get_text(strip=True),
                "company_name": "Freelance.ru Client",
                "location": "Remote",
                "posted_at": "",
                "source": "FREELANCE_RU",
                "description": desc_text
            })
            
        return vacancies
    except Exception as e:
        logger.error(f"Freelance.ru: Ошибка поиска: {e}")
        return []

def fetch_freelanceru_job_detail(scrape_url: str) -> str:
    """Детальное описание для Freelance.ru"""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        response = curl_requests.get(scrape_url, headers=headers, impersonate="chrome120", timeout=10)
        if response.status_code != 200:
            return ""
        soup = BeautifulSoup(response.text, "html.parser")
        desc_el = soup.select_one('.txt') or soup.select_one('.description')
        if desc_el:
            return clean_html(desc_el.decode_contents())
        return clean_html(response.text)
    except Exception:
        return ""

# =====================================================================
# 5. Скрапер LinkedIn
# =====================================================================

def search_linkedin_vacancies(query: str, limit: int = 15) -> list:
    """Анонимный поиск вакансий на LinkedIn с помощью curl_cffi."""
    # Используем публичный поисковый эндпоинт для гостевого поиска LinkedIn
    search_url = f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={curl_requests.utils.quote(query)}&location=Worldwide&f_TPR=r86400&start=0"
    logger.info(f"LinkedIn: Поиск вакансий по запросу '{query}'...")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9"
    }
    
    try:
        response = curl_requests.get(
            search_url,
            headers=headers,
            impersonate="chrome120",
            proxies=CURL_PROXIES,
            timeout=15
        )
        
        if response.status_code != 200:
            logger.error(f"LinkedIn: Ошибка поиска (код {response.status_code})")
            return []
            
        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select("li")
        
        vacancies = []
        for card in cards[:limit]:
            title_el = card.select_one(".base-search-card__title")
            company_el = card.select_one(".base-search-card__subtitle a") or card.select_one(".base-search-card__subtitle")
            link_el = card.select_one("a.base-card__full-link")
            loc_el = card.select_one(".job-search-card__location")
            time_el = card.select_one("time")
            
            if not title_el or not link_el:
                continue
                
            job_url = link_el.get("href", "").split("?")[0]
            job_id = job_url.split("-")[-1].split("/")[-1] if "-" in job_url else ""
            if not job_id:
                continue
                
            vacancies.append({
                "job_id": job_id,
                "url": job_url,
                "scrape_url": f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
                "title": title_el.get_text(strip=True),
                "company_name": company_el.get_text(strip=True) if company_el else "Unknown Company",
                "location": loc_el.get_text(strip=True) if loc_el else "Worldwide",
                "posted_at": time_el.get("datetime") if time_el else "",
                "source": "LINKEDIN"
            })
            
        logger.info(f"LinkedIn: Найдено {len(vacancies)} вакансий по запросу '{query}'")
        return vacancies
    except Exception as e:
        logger.error(f"LinkedIn: Критическая ошибка поиска: {e}")
        return []

def fetch_linkedin_job_detail(scrape_url: str) -> str:
    """Скачивает детальное описание вакансии с LinkedIn (гостевой API)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        response = curl_requests.get(
            scrape_url,
            headers=headers,
            impersonate="chrome120",
            proxies=CURL_PROXIES,
            timeout=10
        )
        if response.status_code != 200:
            return ""
            
        soup = BeautifulSoup(response.text, "html.parser")
        desc_el = soup.select_one("div.show-more-less-html__markup")
        if desc_el:
            return clean_html(desc_el.decode_contents())
        return clean_html(response.text)
    except Exception as e:
        logger.error(f"LinkedIn: Ошибка детального сбора для {scrape_url}: {e}")
        return ""


# Тестовый блок при запуске напрямую
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("HH.ru Test:")
    hh_jobs = search_hh_vacancies("Python", limit=2)
    if hh_jobs:
        print("Meta:", hh_jobs[0])
        print("Detail:", fetch_hh_job_detail(hh_jobs[0]["scrape_url"])[:150])
        
    print("\nHabr Test:")
    habr_jobs = search_habr_vacancies("Python", limit=2)
    if habr_jobs:
        print("Meta:", habr_jobs[0])
        print("Detail:", fetch_habr_job_detail(habr_jobs[0]["scrape_url"])[:150])
