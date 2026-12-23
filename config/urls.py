"""
Root URL Configuration for Smart Wedding Engine.
"""
from django.contrib import admin
from django.http import HttpResponse
from django.urls import path, include
from core import pwa_views
from operations import views as operations_views
from vendors import directory_views


def google_site_verification_file(request):
    return HttpResponse(
        'google-site-verification: google10b8018b0dd3e1b2.html',
        content_type='text/html; charset=utf-8',
    )


urlpatterns = [
    path('admin/', admin.site.urls),
    path('google10b8018b0dd3e1b2.html', google_site_verification_file, name='google_site_verification'),
    path('manifest.webmanifest', pwa_views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', pwa_views.pwa_service_worker, name='pwa_service_worker'),
    path('offline/', pwa_views.pwa_offline, name='pwa_offline'),
    path('sitemap.xml', directory_views.sitemap_xml, name='sitemap_xml'),
    path('robots.txt', directory_views.robots_txt, name='robots_txt'),
    path('direktori/', directory_views.public_directory_home, name='public_directory_home'),
    path('direktori/claim/', directory_views.public_directory_claim, name='public_directory_claim'),
    path('direktori/<slug:city_slug>/', directory_views.public_directory_listing, name='public_directory_city'),
    path('direktori/<slug:city_slug>/<slug:category_slug>/', directory_views.public_directory_listing, name='public_directory_category'),
    path('', include('core.urls')),
    path('calendar/', operations_views.calendar_view, name='calendar'),
    path('notes/', operations_views.notes_view, name='notes'),
    path('notes/create/', operations_views.note_create_api, name='note_create'),
    path('notes/<int:pk>/save/', operations_views.note_save_api, name='note_save'),
    path('notes/<int:pk>/delete/', operations_views.note_delete_api, name='note_delete'),
    path('notes/toggle-all-visibility/', operations_views.notes_toggle_all_visibility_api, name='notes_toggle_all_visibility'),
    path('budgets/', include('finances.urls')),
    path('guests/', include('guests.urls')),
    path('vendors/', include('vendors.urls')),
    path('checklist/', include(('operations.urls', 'operations'), namespace='operations-checklist')),
    path('operations/', include(('operations.urls_ops', 'operations'), namespace='operations-hub')),
]
