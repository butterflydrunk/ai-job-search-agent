import gspread
from functools import partial
from gspread.auth import local_server_flow

print("🔄 Запуск авторизации Google Sheets на порту 8080...")
flow = partial(local_server_flow, port=8080)

try:
    gc = gspread.oauth(
        authorized_user_filename='authorized_user.json',
        credentials_filename='credentials.json',
        flow=flow
    )
    print("✅ Успешная авторизация! Файл authorized_user.json создан.")
except Exception as e:
    print(f"❌ Ошибка авторизации: {e}")
