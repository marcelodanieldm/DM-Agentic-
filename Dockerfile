FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY llms.txt .
COPY src ./src

# El contenedor no publica puertos: solo recibe tráfico de Traefik, por eso se confía en sus headers de reenvío.
ENV FORWARDED_ALLOW_IPS="*"

EXPOSE 8000

CMD ["uvicorn", "src.gateway:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
