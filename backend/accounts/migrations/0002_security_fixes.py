"""
Security fixes:
- MFAChallenge: add failed_attempts counter (brute-force protection)
- MFAConfig: migrate totp_secret plaintext → totp_secret_enc (Fernet-encrypted)
"""

import base64
import hashlib

from django.db import migrations, models


def encrypt_existing_secrets(apps, schema_editor):
    """Encrypt any existing plaintext TOTP secrets in-place."""
    from cryptography.fernet import Fernet
    from django.conf import settings

    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    f = Fernet(key)

    MFAConfig = apps.get_model('accounts', 'MFAConfig')
    to_update = []
    for cfg in MFAConfig.objects.exclude(totp_secret=''):
        cfg.totp_secret_enc = f.encrypt(cfg.totp_secret.encode())
        to_update.append(cfg)
    if to_update:
        MFAConfig.objects.bulk_update(to_update, ['totp_secret_enc'])


def decrypt_to_plaintext(apps, schema_editor):
    """Reverse: decrypt back to plaintext (for rollback only)."""
    from cryptography.fernet import Fernet
    from django.conf import settings

    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    f = Fernet(key)

    MFAConfig = apps.get_model('accounts', 'MFAConfig')
    to_update = []
    for cfg in MFAConfig.objects.all():
        raw = bytes(cfg.totp_secret_enc or b'')
        if raw:
            cfg.totp_secret = f.decrypt(raw).decode()
            to_update.append(cfg)
    if to_update:
        MFAConfig.objects.bulk_update(to_update, ['totp_secret'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
    ]

    operations = [
        # ── 1. Add failed_attempts to MFAChallenge ────────────────────────────
        migrations.AddField(
            model_name='mfachallenge',
            name='failed_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        # ── 2. Add encrypted TOTP secret field ───────────────────────────────
        migrations.AddField(
            model_name='mfaconfig',
            name='totp_secret_enc',
            field=models.BinaryField(blank=True, default=b''),
        ),
        # ── 3. Migrate existing plaintext secrets → encrypted ─────────────────
        migrations.RunPython(encrypt_existing_secrets, reverse_code=decrypt_to_plaintext),
        # ── 4. Remove the plaintext field ────────────────────────────────────
        migrations.RemoveField(
            model_name='mfaconfig',
            name='totp_secret',
        ),
    ]
