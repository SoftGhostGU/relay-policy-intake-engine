FROM python:3.12-slim
WORKDIR /app
RUN useradd --uid 10001 --create-home relay
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py engine.py policies.json ./
USER relay
EXPOSE 8190
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8190"]
