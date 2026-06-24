from bs4 import BeautifulSoup
from curl_cffi import requests
import urllib.parse

def test_fl():
    url = "https://www.fl.ru/search/?type=projects&action=search&search_string=python"
    response = requests.get(url, impersonate="chrome120")
    soup = BeautifulSoup(response.text, "html.parser")
    projects = soup.select('div.b-post')
    print("FL.ru projects:", len(projects))

def test_freelance():
    url = "https://freelance.ru/project/search/pro?c=&q=python"
    response = requests.get(url, impersonate="chrome120")
    soup = BeautifulSoup(response.text, "html.parser")
    projects = soup.select('div.project') or soup.select('.proj') or soup.select('div.box-shadow')
    print("Freelance.ru projects:", len(projects))

test_fl()
test_freelance()
