"""Finance URL patterns."""
from django.urls import path
from finances import views
from finances import invoice_views

app_name = 'finances'

urlpatterns = [
    path('', views.budget_dashboard, name='dashboard'),
    path('tracker/', views.payment_tracker_view, name='payment_tracker'),
    path('invoices/', invoice_views.wo_invoices_view, name='wo_invoices'),
    path('invoices/preview/', invoice_views.wo_invoice_preview_view, name='wo_invoice_preview'),
    path('invoices/save/', invoice_views.wo_invoice_save_view, name='wo_invoice_create'),
    path('invoices/<int:pk>/save/', invoice_views.wo_invoice_save_view, name='wo_invoice_update'),
    path('invoices/<int:pk>/delete/', invoice_views.wo_invoice_delete_view, name='wo_invoice_delete'),
    path('invoices/<int:pk>/print/', invoice_views.wo_invoice_print_view, name='wo_invoice_print'),
    path('invoices/presets/save/', invoice_views.wo_invoice_preset_save_view, name='wo_invoice_preset_save'),
    path('invoices/presets/<int:pk>/delete/', invoice_views.wo_invoice_preset_delete_view, name='wo_invoice_preset_delete'),
    path('update-total-budget/', views.update_total_budget, name='update_total_budget'),
    path('add/', views.add_budget_item, name='add_item'),
    path('category/<int:category_pk>/add-item/', views.add_item_to_category, name='add_item_to_category'),
    path('<int:pk>/update/', views.update_budget_item, name='update_item'),
    path('<int:pk>/delete/', views.delete_budget_item, name='delete_item'),
    path('<int:pk>/toggle-status/', views.toggle_payment_status, name='toggle_status'),
    path('<int:pk>/record-payment/', views.record_payment, name='record_payment'),
    path('<int:pk>/toggle-privacy/', views.toggle_item_privacy, name='toggle_privacy'),
    path('category/add/', views.add_budget_category, name='add_category'),
    path('category/config/', views.config_allocations, name='config_allocations'),
    path('category/<int:pk>/update/', views.update_budget_category, name='update_category'),
    path('category/<int:pk>/delete/', views.delete_budget_category, name='delete_category'),
    
    # Savings Tracker
    path('savings/', views.savings_tracker_view, name='savings_tracker'),
    path('savings/update-goal/', views.update_savings_goal, name='update_savings_goal'),
    path('savings/add-deposit/', views.add_savings_deposit, name='add_savings_deposit'),
    path('savings/add-deposits-bulk/', views.add_savings_deposits_bulk, name='add_savings_deposits_bulk'),
    path('savings/deposit/<int:pk>/update/', views.update_savings_deposit, name='update_savings_deposit'),
    path('savings/deposit/<int:pk>/delete/', views.delete_savings_deposit, name='delete_savings_deposit'),
]
