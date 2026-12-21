#!/bin/sh
set -e

export DEBUG="${DEBUG:-False}"

if [ -z "$SECRET_KEY" ]; then
    echo "ERROR: SECRET_KEY environment variable is not set. Refusing to start." >&2
    exit 1
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

# Back-channel logout retries (first attempt runs in the web process)
python manage.py process_backchannel_logouts --loop &

# Outbound mail retries (first attempt runs in the web process)
python manage.py process_outbound_mails --loop &

# Delete abandoned self-registrations (unverified, older than SIGNUP_UNVERIFIED_MAX_AGE_HOURS)
python manage.py prune_unverified_users --loop &

exec gunicorn backend.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --no-control-socket \
    --access-logfile -