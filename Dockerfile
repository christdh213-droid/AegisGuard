FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aegisgate ./aegisgate
COPY backend ./backend
COPY gateway ./gateway
COPY benchmarks ./benchmarks
COPY policies ./policies
COPY cli ./cli
RUN useradd --create-home --uid 10001 aegis && mkdir /data && chown aegis:aegis /data
USER aegis
