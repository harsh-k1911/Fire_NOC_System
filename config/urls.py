"""
URL configuration for FireNOC-Management-System project.
"""

from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from .views import home
from adminpanel.api import unknown_endpoint as api_unknown_endpoint
from applicants.views import (
    register, login_view, logout_view, my_applications, application_details,
    document_upload, my_documents, inspection_details, application_timeline,
    my_deficiencies, my_nocs, profile
)

urlpatterns = [
    # Admin Interface
    path('admin/', admin.site.urls),

    # Home Landing Page
    path('', home, name='home'),

    # Applicant Authentication Routes
    path('register/', register, name='register'),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),

    # Applicant Module Routes
    path('applicant/', include('applicants.urls')),

    # Officer Module Routes
    path('officer/', include('officers.urls')),

    # Admin Module Routes (Admin + Database + NOC)
    path('admin-panel/', include('adminpanel.urls')),

    # JSON API for other systems (Admin + Database + NOC module).
    # Versioned in the path, so a future v2 can live alongside v1 rather
    # than breaking every client that already integrated.
    path('api/v1/', include('adminpanel.api_urls')),

    # Public certificate verification (Admin + Database + NOC module).
    # Deliberately outside /admin-panel/: this is the one part of the system
    # reachable without an account, because the people who need to check a
    # Fire NOC are holding the paper, not an account in this system.
    path('verify/', include('adminpanel.public_urls')),

    # Top-level My Applications route: /applications/
    path('applications/', my_applications, name='my_applications_root'),
    path('applications/<int:application_id>/', application_details, name='application_details_root'),
    path('applications/<int:application_id>/documents/', document_upload, name='document_upload_root'),

    # Top-level Documents Listing route: /documents/
    path('documents/', my_documents, name='my_documents_root'),

    # Top-level Inspection Details route: /applications/<id>/inspections/
    path('applications/<int:application_id>/inspections/', inspection_details, name='inspection_details_root'),

    # Top-level Timeline route: /applications/<id>/timeline/
    path('applications/<int:application_id>/timeline/', application_timeline, name='application_timeline_root'),

    # Top-level Deficiencies, NOCs, Profile routes
    path('deficiencies/', my_deficiencies, name='my_deficiencies_root'),
    path('my-nocs/', my_nocs, name='my_nocs_root'),
    path('profile/', profile, name='profile_root'),
]

# Anything under /api/ that is not a known version still answers JSON, so a
# client that mistypes a URL never receives a page of HTML it cannot parse.
urlpatterns += [
    re_path(r'^api/(?P<path>.*)$', api_unknown_endpoint),
]

# Serve media files in development environment
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
