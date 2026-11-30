@echo off
chcp 65001 > nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Создание окружения .venv...
    python -m venv .venv
    .\.venv\Scripts\pip.exe install -r requirements.txt
)

echo =====================================================
echo  GhostLens: Скрытый AI-ассистент для тестов
echo  Двойной клик ЛКМ / Клавиша G — Снимок экрана и ответ
echo  F8                           — Переключить модель (Flash / Decision 1)
echo  Esc                          — Убрать ответ с экрана
echo  Ctrl+Shift+Q                 — Закрыть программу
echo =====================================================
echo.
echo Программа работает в фоне.
.\.venv\Scripts\python.exe main.py
