#!/bin/bash

# Переходим в папку скрипта
cd "$(dirname "$0")"

echo "=== Инициализация ИИ-поисковика вакансий ==="

# 1. Проверяем наличие виртуального окружения
if [ ! -d "venv" ]; then
    echo "Создаем виртуальное окружение (venv) для обхода защиты macOS..."
    python3 -m venv venv
fi

# 2. Активируем виртуальное окружение
echo "Активация venv..."
source venv/bin/activate

# 3. Устанавливаем зависимости
echo "Установка и обновление зависимостей из requirements.txt..."
pip install --upgrade pip
pip install -r requirements.txt

# 4. Запускаем проект!
echo "=== Запуск ИИ-Агента ==="
python3 main.py
