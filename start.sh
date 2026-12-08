#!/bin/sh
set -eu

echo "Recolectando archivos estáticos..."
python manage.py collectstatic --noinput --upload-unhashed-files

echo "Aplicando migraciones..."
python manage.py migrate --noinput

echo "Iniciando servidor ASGI..."
exec daphne -b 0.0.0.0 -p "${PORT:-8000}" ludix.asgi:application
