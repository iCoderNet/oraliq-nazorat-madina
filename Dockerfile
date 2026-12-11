FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Tashkent
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY config/employees.example.yaml ./config/
RUN useradd -m bot && mkdir -p data secrets && chown -R bot /app
USER bot
EXPOSE 8080
CMD ["python", "-m", "app.main"]
