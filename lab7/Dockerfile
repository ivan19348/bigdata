# Используем образ Python 3.12 slim
FROM python:3.12-slim

# Рабочая директория
WORKDIR /app

# Копируем скрипт бенчмарка
COPY benchmark.py .

# Запускаем бенчмарк
CMD ["python", "benchmark.py", "http://nexus:8000"]
