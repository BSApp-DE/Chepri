from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, HttpResponse
from django.urls import path, re_path

from backend.api import api


def spa_index(request):
    index_file = settings.FRONTEND_BUILD_DIR / 'index.html'
    if index_file.exists():
        return FileResponse(open(index_file, 'rb'), content_type='text/html')
    return HttpResponse('Frontend not built. Run: cd frontend && npm run build', status=503)


urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('api/', api.urls),
    re_path(r'^.*$', spa_index),
]
