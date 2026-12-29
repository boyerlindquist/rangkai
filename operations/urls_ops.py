"""Operations URL patterns — Operations Hub route (/operations/)."""
from django.urls import path
from operations import views
from operations import guidebook_views

app_name = 'operations'

urlpatterns = [
    path('', views.operations_hub, name='operations_hub'),
    path('rundown/print/', views.rundown_print_view, name='rundown_print'),
    path('rundown/add/', views.add_rundown_event, name='add_rundown'),
    path('rundown/<int:pk>/update/', views.update_rundown_event, name='update_rundown'),
    path('rundown/<int:pk>/delete/', views.delete_rundown_event, name='delete_rundown'),

    # Multi-Session Rundown
    path('session/add/', guidebook_views.add_rundown_session, name='add_session'),
    path('session/<int:pk>/update/', guidebook_views.update_rundown_session, name='update_session'),
    path('session/<int:pk>/delete/', guidebook_views.delete_rundown_session, name='delete_session'),

    # Buku Panduan Acara Pernikahan
    path('guidebook/profile/save/', guidebook_views.save_guide_profile, name='save_guide_profile'),
    path('guidebook/committee/add/', guidebook_views.add_committee_member, name='add_committee'),
    path('guidebook/committee/<int:pk>/delete/', guidebook_views.delete_committee_member, name='delete_committee'),
    path('guidebook/committee/import-vendors/', guidebook_views.import_booked_vendors_committee, name='import_booked_vendors'),
    path('guidebook/makeup/add/', guidebook_views.add_makeup_entry, name='add_makeup'),
    path('guidebook/makeup/<int:pk>/delete/', guidebook_views.delete_makeup_entry, name='delete_makeup'),
    path('guidebook/attire-photo/add/', guidebook_views.add_attire_photo, name='add_attire_photo'),
    path('guidebook/attire-photo/<int:pk>/', guidebook_views.attire_photo_view, name='attire_photo'),
    path('guidebook/attire-photo/<int:pk>/delete/', guidebook_views.delete_attire_photo, name='delete_attire_photo'),
    path('guidebook/meal/add/', guidebook_views.add_vendor_meal, name='add_vendor_meal'),
    path('guidebook/meal/<int:pk>/delete/', guidebook_views.delete_vendor_meal, name='delete_vendor_meal'),

    path('asset/add/', views.add_asset, name='add_asset'),
    path('asset/<int:pk>/update/', views.update_asset, name='update_asset'),
    path('asset/<int:pk>/delete/', views.delete_asset, name='delete_asset'),
    path('asset/<int:pk>/toggle/', views.toggle_asset_status, name='toggle_asset'),
    path('fabric/add/', views.add_fabric_entry, name='add_fabric'),
    path('fabric/<int:pk>/update/', views.update_fabric_entry, name='update_fabric'),
    path('fabric/<int:pk>/delete/', views.delete_fabric_entry, name='delete_fabric'),
]
