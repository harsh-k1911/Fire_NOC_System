"""
Versioned routes for the JSON API.

The version is in the path rather than in a header. A header is arguably
tidier, but a path is visible in a log, a browser address bar and a curl
command someone pastes into a support ticket — and the clients here are other
departments' systems, where being obvious beats being elegant.

Mounted at /api/v1/ from config/urls.py.
"""

from django.urls import path, re_path

from . import api

app_name = 'api'

urlpatterns = [
    path('', api.index, name='index'),

    path('certificates/', api.certificate_list, name='certificate_list'),
    path('certificates/<str:number>/', api.certificate_detail,
         name='certificate_detail'),

    # Last, so it only sees what nothing above matched. Keeps a mistyped URL
    # answering JSON instead of falling through to Django's HTML 404 page.
    re_path(r'^(?P<path>.*)$', api.unknown_endpoint, name='unknown'),
]
