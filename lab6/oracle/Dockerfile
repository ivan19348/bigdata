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

# Запускаем консьюмер (не веб-сервер, а обработчик очереди)
CMD ["python", "main.py"]
