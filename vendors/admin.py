from django.contrib import admin
from vendors.models import VendorCandidate, DirectoryVendor, DirectoryClaimRequest


@admin.register(VendorCandidate)
class VendorCandidateAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price_estimate', 'weighted_total_score', 'status']
    list_filter = ['category', 'status']
    search_fields = ['name']


@admin.register(DirectoryVendor)
class DirectoryVendorAdmin(admin.ModelAdmin):
    list_display = ['name', 'city_name', 'category', 'subsegment', 'rating', 'phone', 'instagram_handle', 'is_featured', 'is_active']
    list_filter = ['city_slug', 'category', 'is_featured', 'is_active']
    search_fields = ['name', 'subsegment', 'address', 'instagram_handle', 'phone']
    list_editable = ['is_featured', 'is_active']


@admin.register(DirectoryClaimRequest)
class DirectoryClaimRequestAdmin(admin.ModelAdmin):
    list_display = ['vendor_name_snapshot', 'request_type', 'requester_name', 'requester_phone', 'status', 'created_at']
    list_filter = ['request_type', 'status']
    search_fields = ['vendor_name_snapshot', 'requester_name', 'requester_phone', 'message']
    list_editable = ['status']
