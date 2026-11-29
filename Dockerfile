FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py bot.py config.py handlers.py models.py niches.py search.py site_audit.py ui.py yandex_maps.py ./

CMD ["python", "bot.py"]
