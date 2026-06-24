import urllib.parse
from bs4 import BeautifulSoup
from curl_cffi import requests

def test_habr_freelance():
    url = "https://freelance.habr.com/tasks?q=python"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    response = requests.get(url, headers=headers, impersonate="chrome120")
    print("Status:", response.status_code)
    
    soup = BeautifulSoup(response.text, "html.parser")
    tasks = soup.select("li.content-list__item")
    print(f"Found {len(tasks)} tasks")
    
    for task in tasks[:2]:
        title_el = task.select_one("div.task__title a")
        price_el = task.select_one("div.task__price")
        if title_el:
            print("Title:", title_el.text.strip())
            print("URL:", "https://freelance.habr.com" + title_el.get("href"))
            print("Price:", price_el.text.strip() if price_el else "N/A")

test_habr_freelance()
