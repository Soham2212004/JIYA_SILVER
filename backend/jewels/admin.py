from django.contrib import admin
from django.utils.html import format_html
from .models import (
    PricingSettings,
    Category,
    Product,
    ProductImage,
    HomeSection,
    PromoCode,
    PromoCodeUsage,
    Order,
    OrderItem,
    Offer,
    OrderTrackingUpdate,
    ProductReview,
    ProductSpinImage,
    ReturnRequest,
)


@admin.register(PricingSettings)
class PricingSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "silver_rate_per_kg",
        "margin_percent",
        "commission_percent",
        "commission_flat",
        "updated_at",
    )

    def has_add_permission(self, request):
        return not PricingSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "order")
    list_editable = ("is_active", "order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ("image", "alt_text", "order", "preview")
    readonly_fields = ("preview",)

    def preview(self, obj):
        if obj.pk and obj.image:
            return format_html('<img src="{}" style="height:60px;" />', obj.image.url)
        return "-"


class ProductSpinImageInline(admin.TabularInline):
    model = ProductSpinImage
    extra = 0
    fields = ("image", "order")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sku",
        "category",
        "net_weight_grams",
        "manual_price",
        "live_price",
        "stock_quantity",
        "is_active",
    )
    list_filter = ("category", "is_active")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ProductImageInline, ProductSpinImageInline]

    def live_price(self, obj):
        return f"Rs.{obj.final_price}"

    live_price.short_description = "Live Price"


@admin.register(HomeSection)
class HomeSectionAdmin(admin.ModelAdmin):
    list_display = ("title", "section_type", "order", "is_active")
    list_editable = ("order", "is_active")
    filter_horizontal = ("products", "categories")


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("title", "is_active", "starts_at", "ends_at", "order")
    list_editable = ("is_active", "order")
    search_fields = ("title",)


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "discount_type",
        "discount_value",
        "min_bill_value",
        "max_uses",
        "used_count",
        "is_active",
        "valid_from",
        "valid_to",
    )
    search_fields = ("code",)


@admin.register(PromoCodeUsage)
class PromoCodeUsageAdmin(admin.ModelAdmin):
    list_display = ("promo_code", "customer_email", "used_at")
    search_fields = ("customer_email", "promo_code__code")


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("line_total",)


class OrderTrackingUpdateInline(admin.TabularInline):
    model = OrderTrackingUpdate
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer_name",
        "customer_email",
        "subtotal",
        "discount_amount",
        "total",
        "payment_status",
        "fulfillment_status",
        "carrier_name",
        "tracking_number",
        "created_at",
    )
    list_filter = ("payment_status", "fulfillment_status")
    readonly_fields = ("delivered_at",)
    inlines = [OrderItemInline, OrderTrackingUpdateInline]

    def save_model(self, request, obj, form, change):
        old_status = None
        if change:
            old_status = Order.objects.get(pk=obj.pk).fulfillment_status
        if obj.fulfillment_status == "delivered" and not obj.delivered_at:
            from django.utils import timezone

            obj.delivered_at = timezone.now()
        super().save_model(request, obj, form, change)
        if old_status != obj.fulfillment_status:
            OrderTrackingUpdate.objects.create(
                order=obj,
                status=obj.fulfillment_status,
                details=f"Order status updated to {obj.get_fulfillment_status_display()}.",
            )


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "customer", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("product__name", "customer__email", "comment")
    readonly_fields = ("product", "customer", "rating", "comment", "created_at")


@admin.register(ReturnRequest)
class ReturnRequestAdmin(admin.ModelAdmin):
    list_display = ("order_item", "customer", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("customer__email", "order_item__product__name", "reason")
    readonly_fields = ("order_item", "customer", "reason", "created_at")
