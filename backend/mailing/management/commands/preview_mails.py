from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import translation

from mailing import registry, service


class Command(BaseCommand):
    help = 'Render every registered mail type with dummy data to .html/.txt files (nothing is sent).'

    def add_arguments(self, parser):
        parser.add_argument('--output', required=True, help='Target directory')
        parser.add_argument('--locale', choices=['de', 'en'], help='Only this language (default: both)')

    def handle(self, *args, output, locale=None, **options):
        out = Path(output)
        out.mkdir(parents=True, exist_ok=True)
        for lang in [locale] if locale else ['de', 'en']:
            for name, builder in sorted(registry.load_all().items()):
                with translation.override(lang):
                    subject, text, html = service.render_parts(builder(), lang=lang, host='chepri.example.com')
                (out / f'{name}.{lang}.html').write_text(html, encoding='utf-8')
                (out / f'{name}.{lang}.txt').write_text(f'Subject: {subject}\n\n{text}', encoding='utf-8')
                self.stdout.write(f'{name}.{lang}')
