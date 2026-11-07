#!/bin/bash

echo "Esperando a PostgreSQL en el puerto 5432..."

# nc (netcat) verifica si el puerto de la base de datos está abierto
while ! nc -z db 5432; do
  sleep 0.5
done

echo "PostgreSQL ha iniciado exitosamente."

# Ejecuta las migraciones pendientes automáticamente
python manage.py migrate

# Ejecuta el comando principal (ej. runserver)
exec "$@"