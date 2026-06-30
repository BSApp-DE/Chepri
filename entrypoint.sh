#!/bin/sh
set -e

export DEBUG="${DEBUG:-False}"

if [ -z "$SECRET_KEY" ]; then
    echo "ERROR: SECRET_KEY environment variable is not set. Refusing to start." >&2
    exit 1
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec gunicorn backend.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --access-logfile -