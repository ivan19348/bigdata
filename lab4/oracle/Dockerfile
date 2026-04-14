# Используем официальный образ Python 3.12 slim как базовый
FROM python:3.12-slim

# Устанавливаем рабочую директорию внутри контейнера
WORKDIR /app

# Копируем файл зависимостей в контейнер
COPY requirements.txt .

# Устанавливаем зависимости Python
RUN pip install --no-cache-dir -r requirements.txt

# Копируем исходный код приложения в контейнер
COPY . .

# Указываем порт, на котором будет работать приложение
EXPOSE 8001

# Запускаем FastAPI-приложение через uvicorn на порту 8001
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
