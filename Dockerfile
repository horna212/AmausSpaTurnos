# Usar imagen ligera de Python 3.12
FROM python:3.12-slim

# Evitar que Python genere archivos .pyc y forzar la salida estándar
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Instalar dependencias del sistema (gcc y libpq-dev para PostgreSQL, netcat para el entrypoint)
RUN apt-get update && apt-get install -y \
    gcc \
    python3-dev \
    libpq-dev \
    netcat-traditional \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependencias de Python
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copiar y dar permisos de ejecución al entrypoint
COPY entrypoint.sh .
RUN chmod +x /app/entrypoint.sh

# Copiar el resto del código del proyecto
COPY . .

ENTRYPOINT ["/app/entrypoint.sh"]