"""Vendor URL patterns."""
from django.urls import path
from vendors import views
from vendors import directory_views

app_name = 'vendors'

urlpatterns = [
    path('', views.vendor_compare, name='compare'),
    path('explore/', directory_views.directory_explore, name='directory_explore'),
    path('add/', views.add_vendor, name='add'),
    path('weights/', views.update_vendor_weights, name='update_weights'),
    path('directory/', directory_views.directory_picker, name='directory_picker'),
    path('directory/<int:pk>/shortlist/', directory_views.shortlist_directory_vendor, name='directory_shortlist'),
    path('<int:pk>/update/', views.update_vendor, name='update'),
    path('<int:pk>/delete/', views.delete_vendor, name='delete'),
    path('<int:pk>/toggle-status/', views.update_vendor_status, name='toggle_status'),
    path('<int:pk>/photo/', views.vendor_photo_view, name='photo'),
]
