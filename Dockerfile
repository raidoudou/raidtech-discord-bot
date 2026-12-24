FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt constraints.txt ./

RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt \
    && playwright install --with-deps chromium

COPY . .

# As PID 1, Python ignores Docker's default SIGTERM until it gets killed. It handles SIGINT.
STOPSIGNAL SIGINT

CMD ["python", "-u", "bot.py"]
