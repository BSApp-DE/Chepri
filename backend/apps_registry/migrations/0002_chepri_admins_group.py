from django.db import migrations


def create_admin_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    ContentType = apps.get_model('contenttypes', 'ContentType')
    ct, _ = ContentType.objects.get_or_create(app_label='apps_registry', model='clientprofile')
    perm, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename='manage_all_clients',
        defaults={'name': 'Can manage all apps (OIDC clients)'},
    )
    group, _ = Group.objects.get_or_create(name='Chepri-Admins')
    group.permissions.add(perm)


class Migration(migrations.Migration):
    dependencies = [
        ('apps_registry', '0001_initial'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [migrations.RunPython(create_admin_group, migrations.RunPython.noop)]
