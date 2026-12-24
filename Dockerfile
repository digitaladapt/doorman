FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

ENV DOORMAN_HOST=0.0.0.0 DOORMAN_PORT=9140 DOORMAN_DATA_DIR=/data
EXPOSE 9140
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:9140/health', timeout=4)"
CMD ["python", "-m", "doorman.cli", "serve"]
