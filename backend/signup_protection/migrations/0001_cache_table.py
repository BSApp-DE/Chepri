"""Create the shared database cache table (``CACHES['default']``, Issue #42).

``createcachetable`` is idempotent and creates only missing tables; running it as a migration
means no extra step in DEV, Docker (entrypoint runs ``migrate``) or CI.
"""

from django.core.management import call_command
from django.db import migrations


def create_cache_table(apps, schema_editor):
    call_command('createcachetable', database=schema_editor.connection.alias, verbosity=0)


class Migration(migrations.Migration):
    dependencies = []

    operations = [
        migrations.RunPython(create_cache_table, migrations.RunPython.noop),
    ]
