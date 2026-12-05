from django.contrib import admin
from .models import Banner, Cart, Coupon, Customer, OrderPlaced, Product, Review, Wishlist


@admin.register(Banner)
class BannerModelAdmin(admin.ModelAdmin):
    list_display = ['id', 'title', 'badge_text', 'link_url', 'display_order', 'is_active', 'created_at']
    list_editable = ['display_order', 'is_active']
    list_filter = ['is_active']
    search_fields = ['title', 'subtitle', 'badge_text']


@admin.register(Customer)
class CustomerModelAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'name', 'phone', 'division', 'district', 'thana', 'zipcode', 'is_default']
    list_filter = ['division', 'is_default']
    search_fields = ['name', 'phone', 'district', 'user__username']


@admin.register(Product)
class ProductModelAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'title', 'category', 'brand', 'selling_price',
        'discounted_price', 'stock', 'is_active', 'is_featured',
    ]
    list_filter = ['category', 'brand', 'is_active', 'is_featured']
    list_editable = ['discounted_price', 'stock', 'is_active', 'is_featured']
    search_fields = ['title', 'brand', 'description']


@admin.register(Cart)
class CartModelAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'product', 'quantity', 'updated_at']
    search_fields = ['user__username', 'product__title']


@admin.register(OrderPlaced)
class OrderPlacedModelAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'order_number', 'user', 'customer', 'product',
        'quantity', 'unit_price', 'payment_method', 'payment_status',
        'status', 'ordered_date',
    ]
    list_filter = ['status', 'payment_method', 'payment_status', 'ordered_date']
    list_editable = ['status', 'payment_status']
    search_fields = ['order_number', 'user__username', 'customer__name', 'transaction_id']
    date_hierarchy = 'ordered_date'


@admin.register(Wishlist)
class WishlistModelAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'product', 'created_at']


@admin.register(Review)
class ReviewModelAdmin(admin.ModelAdmin):
    list_display = ['id', 'product', 'user', 'rating', 'created_at']
    list_filter = ['rating']


@admin.register(Coupon)
class CouponModelAdmin(admin.ModelAdmin):
    list_display = ['code', 'discount_percent', 'min_amount', 'active', 'valid_until']
    list_filter = ['active']
    search_fields = ['code']
