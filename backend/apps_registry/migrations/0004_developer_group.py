from django.db import migrations


def create_developer_group(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    ContentType = apps.get_model('contenttypes', 'ContentType')
    ct, _ = ContentType.objects.get_or_create(app_label='apps_registry', model='clientprofile')
    perm, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename='create_clients',
        defaults={'name': 'Can register new apps (OIDC clients) and manage own apps'},
    )
    group, _ = Group.objects.get_or_create(name='Chepri-Entwickler')
    group.permissions.add(perm)


class Migration(migrations.Migration):
    dependencies = [
        ('apps_registry', '0003_clientprofile_backchannel_logout_session_required'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='clientprofile',
            options={
                'permissions': [
                    ('manage_all_clients', 'Can manage all apps (OIDC clients)'),
                    ('create_clients', 'Can register new apps (OIDC clients) and manage own apps'),
                ]
            },
        ),
        migrations.RunPython(create_developer_group, migrations.RunPython.noop),
    ]
