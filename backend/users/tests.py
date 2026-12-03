import io
import tempfile
import uuid
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from ninja_jwt.tokens import RefreshToken
from PIL import Image

User = get_user_model()
_MEDIA = tempfile.mkdtemp(prefix='chepri-test-media-')


def _img(fmt='PNG', size=(300, 200), exif=False):
    buf = io.BytesIO()
    im = Image.new('RGB', size, (200, 30, 30))
    kwargs = {}
    if exif and fmt in ('JPEG', 'WEBP'):
        e = Image.Exif()
        e[0x010F] = 'SecretCamera'
        kwargs['exif'] = e
    im.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


@override_settings(MEDIA_ROOT=_MEDIA)
class UserModelTests(TestCase):
    def test_sub_is_uuid_unique_and_not_editable(self):
        a = User.objects.create_user('a', 'a@x.de', 'pw')
        b = User.objects.create_user('b', 'b@x.de', 'pw')
        self.assertIsInstance(a.sub, uuid.UUID)
        self.assertNotEqual(a.sub, b.sub)
        self.assertFalse(User._meta.get_field('sub').editable)

    def test_email_unique_case_insensitive(self):
        User.objects.create_user('a', 'Foo@X.de', 'pw')
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('b', 'foo@x.de', 'pw')

    def test_multiple_empty_emails_allowed(self):
        User.objects.create_user('a', '', 'pw')
        User.objects.create_user('b', '', 'pw')

    def test_sub_not_changeable_via_profile_api(self):
        u = User.objects.create_user('a', 'a@x.de', 'pw')
        old = u.sub
        tok = str(RefreshToken.for_user(u).access_token)
        self.client.patch(
            '/api/auth/profile', data={'sub': str(uuid.uuid4())},
            content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {tok}',
        )
        u.refresh_from_db()
        self.assertEqual(u.sub, old)


@override_settings(MEDIA_ROOT=_MEDIA)
class AvatarTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('a', 'a@x.de', 'pw')
        self.auth = {'HTTP_AUTHORIZATION': f'Bearer {RefreshToken.for_user(self.user).access_token}'}

    def _post(self, data, name='a.png', ctype='image/png'):
        return self.client.post(
            '/api/me/avatar', {'file': SimpleUploadedFile(name, data, ctype)}, **self.auth
        )

    def test_requires_auth(self):
        r = self.client.post('/api/me/avatar', {'file': SimpleUploadedFile('a.png', _img())})
        self.assertEqual(r.status_code, 401)

    def test_upload_reencodes_to_256_webp_random_name_no_exif(self):
        r = self._post(_img('JPEG', (500, 300), exif=True), 'evil name.jpg', 'image/jpeg')
        self.assertEqual(r.status_code, 200, r.content)
        self.user.refresh_from_db()
        name = Path(self.user.avatar.name).name
        self.assertRegex(name, r'^[0-9a-f]{32}\.webp$')
        self.assertNotIn('evil', name)
        with Image.open(self.user.avatar.path) as im:
            self.assertEqual(im.format, 'WEBP')
            self.assertEqual(im.size, (256, 256))
            self.assertFalse(im.getexif())
            self.assertNotIn('exif', im.info)

    def test_accepts_png_and_webp(self):
        self.assertEqual(self._post(_img('PNG')).status_code, 200)
        self.assertEqual(self._post(_img('WEBP'), 'a.webp', 'image/webp').status_code, 200)

    def test_rejects_too_large(self):
        big = _img('PNG') + b'\0' * (2 * 1024 * 1024)
        self.assertEqual(self._post(big).status_code, 400)

    def test_rejects_huge_content_length_early(self):
        r = self.client.post(
            '/api/me/avatar', b'x', content_type='multipart/form-data; boundary=x',
            CONTENT_LENGTH=str(50 * 1024 * 1024), **self.auth,
        )
        self.assertEqual(r.status_code, 413)

    def test_rejects_non_image(self):
        self.assertEqual(self._post(b'not an image at all').status_code, 400)

    def test_rejects_svg_even_with_image_mime(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        self.assertEqual(self._post(svg, 'a.png', 'image/png').status_code, 400)
        self.assertEqual(self._post(svg, 'a.svg', 'image/svg+xml').status_code, 400)

    def test_rejects_gif(self):
        self.assertEqual(self._post(_img('GIF'), 'a.png', 'image/png').status_code, 400)

    def test_rejects_polyglot(self):
        poly = b'GIF89a/*' + b'\0' * 20 + b'*/=1;alert(1);'
        self.assertEqual(self._post(poly).status_code, 400)
        html = b'<html><script>alert(1)</script></html>' + _img('PNG')
        self.assertEqual(self._post(html).status_code, 400)

    def test_rejects_oversized_dimensions(self):
        self.assertEqual(self._post(_img('PNG', (4097, 10))).status_code, 400)

    def test_rejects_truncated_image(self):
        self.assertEqual(self._post(_img('PNG', (200, 200))[:-30]).status_code, 400)

    def test_serve_headers_and_404(self):
        self._post(_img('PNG'))
        self.user.refresh_from_db()
        r = self.client.get(f'/api/users/{self.user.sub}/avatar')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/webp')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(r['Content-Disposition'], 'inline')
        self.assertIn('max-age', r['Cache-Control'])
        self.assertEqual(self.client.get(f'/api/users/{uuid.uuid4()}/avatar').status_code, 404)
        self.assertEqual(self.client.get('/api/users/not-a-uuid/avatar').status_code, 404)

    def test_delete_removes_file(self):
        self._post(_img('PNG'))
        self.user.refresh_from_db()
        path = Path(self.user.avatar.path)
        self.assertTrue(path.exists())
        r = self.client.delete('/api/me/avatar', **self.auth)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(path.exists())
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertEqual(self.client.get(f'/api/users/{self.user.sub}/avatar').status_code, 404)

    def test_replace_removes_old_file(self):
        self._post(_img('PNG'))
        self.user.refresh_from_db()
        old = Path(self.user.avatar.path)
        self._post(_img('PNG', (100, 100)))
        self.assertFalse(old.exists())

    def test_me_returns_sub_and_avatar_url(self):
        self._post(_img('PNG'))
        r = self.client.get('/api/auth/me', **self.auth)
        body = r.json()
        self.user.refresh_from_db()
        self.assertEqual(body['sub'], str(self.user.sub))
        self.assertEqual(body['avatar_url'], f'/api/users/{self.user.sub}/avatar')
        self.assertEqual(body['locale'], 'de')
