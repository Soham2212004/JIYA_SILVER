#!/usr/bin/env bash
# ============================================================================
# Jiya Silver Jewels — setup2.sh
# Legacy one-time demo migration. Do not rerun after the advanced storefront is installed.
#   Adds, on top of the existing scaffold:
#     - Live silver-rate pricing (margin % + commission %/flat), all
#       adjustable from the Django admin
#     - Categories, Products (with multiple images), Home "sections"
#       fully manageable (add/edit/remove) from the Django admin
#     - Promo codes: percent/flat discount, min bill value, max uses,
#       one-use-per-customer enforcement — all admin-editable
#     - Dummy checkout (no real payment gateway)
#     - A small demo React storefront wired to the API
#
# Run this from the project root (same place you ran setup.sh), e.g.:
#   ~/Desktop/JIYA_SILVER/JIYA_SILVER
#
# Usage:
#   chmod +x setup2.sh
#   ./setup2.sh
# ============================================================================

set -euo pipefail

PROJECT_ROOT="$(pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend"

if [ ! -f "$BACKEND_DIR/manage.py" ] || [ ! -f "$FRONTEND_DIR/package.json" ]; then
  echo "ERROR: Run this from the project root that already has backend/manage.py"
  echo "       and frontend/package.json (i.e. where you ran setup.sh)."
  exit 1
fi

if docker compose version &> /dev/null; then
  DC="docker compose"
elif command -v docker-compose &> /dev/null; then
  DC="docker-compose"
else
  echo "ERROR: Neither 'docker compose' nor 'docker-compose' found."
  exit 1
fi

echo "==> Updating Jiya Silver Jewels in: $PROJECT_ROOT (using: $DC)"

# This one-time demo migration writes over the backend and storefront source.
if grep -q 'auth/register/' "$BACKEND_DIR/jewels/urls.py" 2>/dev/null; then
  echo "==> The current storefront is already installed; setup2.sh would overwrite it."
  echo "==> No changes made. Use docker-compose up -d to restart the existing project."
  exit 0
fi

# ---------------------------------------------------------------------------
# 1. backend/jewels/models.py
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jewels/models.py" <<'PYEOF'
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator
from django.utils.text import slugify
from django.utils import timezone


class PricingSettings(models.Model):
    """
    Singleton model (always pk=1). Controls the live silver rate and the
    markup applied on top of it for every product. Edit from the Django
    admin to change pricing across the whole site, instantly.
    """
    silver_rate_per_kg = models.DecimalField(
        max_digits=10, decimal_places=2,
        help_text="Live silver rate in INR per kilogram (e.g. 95000.00)",
    )
    margin_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("5.00"),
        help_text="Margin/tax percent added on top of base metal price (e.g. 5 for 5%)",
    )
    commission_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00"),
        help_text="Additional commission percent added after margin (e.g. 2 for 2%)",
    )
    commission_flat = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"),
        help_text="Flat commission amount (INR) added per product, on top of percentages",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Pricing Settings"
        verbose_name_plural = "Pricing Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1, defaults={"silver_rate_per_kg": Decimal("95000.00")}
        )
        return obj

    def __str__(self):
        return (
            f"Pricing Settings (Rs.{self.silver_rate_per_kg}/kg, "
            f"+{self.margin_percent}% margin, +{self.commission_percent}% commission)"
        )


class Category(models.Model):
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "Categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    sku = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    net_weight_grams = models.DecimalField(
        max_digits=8, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Net silver weight of this product, in grams",
    )
    making_charges_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00"),
        help_text="Optional extra making-charge percent specific to this product",
    )
    stock_quantity = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(f"{self.name}-{self.sku}")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def get_price_breakdown(self):
        """
        Live price calculation. Recomputed on every call from the current
        PricingSettings row and this product's own weight/making charge —
        nothing here is cached or stored statically.
        """
        settings_obj = PricingSettings.load()
        rate_per_gram = settings_obj.silver_rate_per_kg / Decimal("1000")
        base_price = self.net_weight_grams * rate_per_gram
        price_after_margin = base_price * (
            Decimal("1") + settings_obj.margin_percent / Decimal("100")
        )
        price_after_making = price_after_margin * (
            Decimal("1") + self.making_charges_percent / Decimal("100")
        )
        price_after_commission_percent = price_after_making * (
            Decimal("1") + settings_obj.commission_percent / Decimal("100")
        )
        final_price = price_after_commission_percent + settings_obj.commission_flat

        return {
            "silver_rate_per_kg": settings_obj.silver_rate_per_kg,
            "rate_per_gram": rate_per_gram.quantize(Decimal("0.01")),
            "net_weight_grams": self.net_weight_grams,
            "base_price": base_price.quantize(Decimal("0.01")),
            "margin_percent": settings_obj.margin_percent,
            "making_charges_percent": self.making_charges_percent,
            "commission_percent": settings_obj.commission_percent,
            "commission_flat": settings_obj.commission_flat,
            "final_price": final_price.quantize(Decimal("0.01")),
        }

    @property
    def final_price(self):
        return self.get_price_breakdown()["final_price"]


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/")
    alt_text = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"Image for {self.product.name} (#{self.order})"


class HomeSection(models.Model):
    SECTION_TYPES = [
        ("banner", "Banner"),
        ("featured_products", "Featured Products"),
        ("category_grid", "Category Grid"),
        ("text_block", "Text Block"),
    ]

    title = models.CharField(max_length=200)
    section_type = models.CharField(max_length=30, choices=SECTION_TYPES, default="text_block")
    subtitle = models.CharField(max_length=300, blank=True)
    content = models.TextField(blank=True, help_text="Free text for text_block / banner sections")
    image = models.ImageField(upload_to="sections/", blank=True, null=True)
    products = models.ManyToManyField(Product, blank=True, related_name="featured_in_sections")
    categories = models.ManyToManyField(Category, blank=True, related_name="featured_in_sections")
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"{self.title} ({self.get_section_type_display()})"


class PromoCode(models.Model):
    DISCOUNT_TYPES = [
        ("percent", "Percentage"),
        ("flat", "Flat Amount"),
    ]

    code = models.CharField(max_length=40, unique=True)
    discount_type = models.CharField(max_length=10, choices=DISCOUNT_TYPES, default="percent")
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    min_bill_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    max_uses = models.PositiveIntegerField(
        null=True, blank=True, help_text="Leave blank for unlimited total uses"
    )
    used_count = models.PositiveIntegerField(default=0)
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_to = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        self.code = self.code.upper().strip()
        super().save(*args, **kwargs)

    def is_valid_now(self):
        now = timezone.now()
        if not self.is_active:
            return False, "Promo code is not active."
        if self.valid_from and now < self.valid_from:
            return False, "Promo code is not yet valid."
        if self.valid_to and now > self.valid_to:
            return False, "Promo code has expired."
        if self.max_uses is not None and self.used_count >= self.max_uses:
            return False, "Promo code usage limit reached."
        return True, ""

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        if self.discount_type == "percent":
            return (subtotal * self.discount_value / Decimal("100")).quantize(Decimal("0.01"))
        return min(self.discount_value, subtotal)


class PromoCodeUsage(models.Model):
    promo_code = models.ForeignKey(PromoCode, on_delete=models.CASCADE, related_name="usages")
    customer_email = models.EmailField()
    used_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("promo_code", "customer_email")

    def __str__(self):
        return f"{self.customer_email} used {self.promo_code.code}"


class Order(models.Model):
    PAYMENT_STATUS = [
        ("pending", "Pending"),
        ("paid", "Paid (Dummy)"),
        ("failed", "Failed"),
    ]

    customer_name = models.CharField(max_length=150)
    customer_email = models.EmailField()
    promo_code = models.ForeignKey(
        PromoCode, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=10, choices=PAYMENT_STATUS, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.pk} - {self.customer_email} - Rs.{self.total}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(
        max_digits=10, decimal_places=2, help_text="Price captured at time of order"
    )

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.quantity} x {self.product.name}"
PYEOF
echo "==> wrote backend/jewels/models.py"

# ---------------------------------------------------------------------------
# 2. backend/jewels/admin.py
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jewels/admin.py" <<'PYEOF'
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


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sku",
        "category",
        "net_weight_grams",
        "live_price",
        "stock_quantity",
        "is_active",
    )
    list_filter = ("category", "is_active")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ProductImageInline]

    def live_price(self, obj):
        return f"Rs.{obj.final_price}"

    live_price.short_description = "Live Price"


@admin.register(HomeSection)
class HomeSectionAdmin(admin.ModelAdmin):
    list_display = ("title", "section_type", "order", "is_active")
    list_editable = ("order", "is_active")
    filter_horizontal = ("products", "categories")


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
        "created_at",
    )
    list_filter = ("payment_status",)
    inlines = [OrderItemInline]
PYEOF
echo "==> wrote backend/jewels/admin.py"

# ---------------------------------------------------------------------------
# 3. backend/jewels/serializers.py
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jewels/serializers.py" <<'PYEOF'
from rest_framework import serializers
from .models import Category, Product, ProductImage, HomeSection, PromoCode


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt_text", "order"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "description", "image", "is_active", "order"]


class ProductSerializer(serializers.ModelSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    price_breakdown = serializers.SerializerMethodField()
    final_price = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "sku",
            "description",
            "category",
            "category_name",
            "net_weight_grams",
            "stock_quantity",
            "is_active",
            "images",
            "final_price",
            "price_breakdown",
        ]

    def get_price_breakdown(self, obj):
        return obj.get_price_breakdown()

    def get_final_price(self, obj):
        return obj.get_price_breakdown()["final_price"]


class HomeSectionSerializer(serializers.ModelSerializer):
    products = ProductSerializer(many=True, read_only=True)
    categories = CategorySerializer(many=True, read_only=True)

    class Meta:
        model = HomeSection
        fields = [
            "id",
            "title",
            "section_type",
            "subtitle",
            "content",
            "image",
            "products",
            "categories",
            "order",
        ]


class ApplyPromoSerializer(serializers.Serializer):
    code = serializers.CharField()
    customer_email = serializers.EmailField()
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)

    def validate(self, data):
        try:
            promo = PromoCode.objects.get(code=data["code"].upper().strip())
        except PromoCode.DoesNotExist:
            raise serializers.ValidationError("Invalid promo code.")

        valid, message = promo.is_valid_now()
        if not valid:
            raise serializers.ValidationError(message)

        if data["subtotal"] < promo.min_bill_value:
            raise serializers.ValidationError(
                f"Minimum bill value of Rs.{promo.min_bill_value} required for this promo code."
            )

        if promo.usages.filter(customer_email__iexact=data["customer_email"]).exists():
            raise serializers.ValidationError("You have already used this promo code.")

        data["promo"] = promo
        return data
PYEOF
echo "==> wrote backend/jewels/serializers.py"

# ---------------------------------------------------------------------------
# 4. backend/jewels/views.py
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jewels/views.py" <<'PYEOF'
from decimal import Decimal

from django.db import transaction
from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response

from .models import Category, Product, HomeSection, PromoCode, PromoCodeUsage, Order, OrderItem
from .serializers import (
    CategorySerializer,
    ProductSerializer,
    HomeSectionSerializer,
    ApplyPromoSerializer,
)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.filter(is_active=True)
    serializer_class = CategorySerializer
    lookup_field = "slug"


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.filter(is_active=True).select_related("category").prefetch_related("images")
    serializer_class = ProductSerializer
    lookup_field = "slug"

    def get_queryset(self):
        qs = super().get_queryset()
        category_slug = self.request.query_params.get("category")
        if category_slug:
            qs = qs.filter(category__slug=category_slug)
        return qs


class HomeSectionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = HomeSection.objects.filter(is_active=True)
    serializer_class = HomeSectionSerializer


class ApplyPromoCodeView(APIView):
    def post(self, request):
        serializer = ApplyPromoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        promo = serializer.validated_data["promo"]
        subtotal = serializer.validated_data["subtotal"]
        discount = promo.calculate_discount(subtotal)
        return Response(
            {
                "valid": True,
                "code": promo.code,
                "discount_amount": discount,
                "total_after_discount": (subtotal - discount).quantize(Decimal("0.01")),
            }
        )


class DummyCheckoutView(APIView):
    """
    Demo checkout — no real payment gateway. Accepts a list of
    {product_id, quantity}, an optional promo code, recomputes the live
    price for each item server-side, and marks the order 'paid' instantly.
    """

    @transaction.atomic
    def post(self, request):
        items_data = request.data.get("items", [])
        customer_name = request.data.get("customer_name", "")
        customer_email = request.data.get("customer_email", "")
        promo_code_str = (request.data.get("promo_code") or "").strip()

        if not items_data:
            return Response({"error": "No items provided."}, status=status.HTTP_400_BAD_REQUEST)

        order = Order.objects.create(
            customer_name=customer_name,
            customer_email=customer_email,
            payment_status="pending",
        )

        subtotal = Decimal("0.00")
        for item in items_data:
            product = Product.objects.get(pk=item["product_id"])
            qty = int(item.get("quantity", 1))
            unit_price = product.final_price
            OrderItem.objects.create(order=order, product=product, quantity=qty, unit_price=unit_price)
            subtotal += unit_price * qty

        discount_amount = Decimal("0.00")
        promo = None
        if promo_code_str:
            try:
                candidate = PromoCode.objects.get(code=promo_code_str.upper())
                valid, _ = candidate.is_valid_now()
                already_used = candidate.usages.filter(customer_email__iexact=customer_email).exists()
                if valid and subtotal >= candidate.min_bill_value and not already_used:
                    promo = candidate
                    discount_amount = promo.calculate_discount(subtotal)
                    PromoCodeUsage.objects.create(promo_code=promo, customer_email=customer_email)
                    promo.used_count += 1
                    promo.save(update_fields=["used_count"])
            except PromoCode.DoesNotExist:
                promo = None

        order.subtotal = subtotal
        order.discount_amount = discount_amount
        order.total = (subtotal - discount_amount).quantize(Decimal("0.01"))
        order.promo_code = promo
        order.payment_status = "paid"  # dummy payment gateway — always succeeds
        order.save()

        return Response(
            {
                "order_id": order.id,
                "subtotal": subtotal,
                "discount_amount": discount_amount,
                "total": order.total,
                "payment_status": order.payment_status,
            },
            status=status.HTTP_201_CREATED,
        )
PYEOF
echo "==> wrote backend/jewels/views.py"

# ---------------------------------------------------------------------------
# 5. backend/jewels/urls.py
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jewels/urls.py" <<'PYEOF'
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    CategoryViewSet,
    ProductViewSet,
    HomeSectionViewSet,
    ApplyPromoCodeView,
    DummyCheckoutView,
)

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("products", ProductViewSet, basename="product")
router.register("sections", HomeSectionViewSet, basename="section")

urlpatterns = [
    path("", include(router.urls)),
    path("apply-promo/", ApplyPromoCodeView.as_view(), name="apply-promo"),
    path("checkout/", DummyCheckoutView.as_view(), name="checkout"),
]
PYEOF
echo "==> wrote backend/jewels/urls.py"

# ---------------------------------------------------------------------------
# 6. backend/jiya_silver/urls.py (project-level)
# ---------------------------------------------------------------------------
cat > "$BACKEND_DIR/jiya_silver/urls.py" <<'PYEOF'
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("jewels.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
PYEOF
echo "==> wrote backend/jiya_silver/urls.py"

# ---------------------------------------------------------------------------
# 7. Patch settings.py: MEDIA_URL/MEDIA_ROOT + DRF config (idempotent)
# ---------------------------------------------------------------------------
SETTINGS_FILE="$BACKEND_DIR/jiya_silver/settings.py"
python3 - "$SETTINGS_FILE" <<'PYEOF'
import sys
path = sys.argv[1]
s = open(path).read()

if "MEDIA_URL" not in s:
    s += (
        "\n# Media files (user-uploaded images) — served locally for now.\n"
        "# To move to S3 later: pip install django-storages boto3, then set\n"
        "# DEFAULT_FILE_STORAGE = 'storages.backends.s3boto3.S3Boto3Storage'\n"
        "# plus the AWS_* settings. No model changes needed — ImageField\n"
        "# paths are already stored relative to whatever storage backend is active.\n"
        "MEDIA_URL = '/media/'\n"
        "MEDIA_ROOT = BASE_DIR / 'media'\n"
    )

if "REST_FRAMEWORK" not in s:
    s += (
        "\nREST_FRAMEWORK = {\n"
        "    'DEFAULT_PERMISSION_CLASSES': [\n"
        "        'rest_framework.permissions.AllowAny',\n"
        "    ],\n"
        "}\n"
    )

open(path, "w").write(s)
PYEOF
echo "==> patched backend/jiya_silver/settings.py (media + DRF config)"

# ---------------------------------------------------------------------------
# 8. requirements.txt: add Pillow (needed for ImageField)
# ---------------------------------------------------------------------------
if ! grep -qi "^Pillow" "$BACKEND_DIR/requirements.txt" 2>/dev/null; then
  echo "Pillow" >> "$BACKEND_DIR/requirements.txt"
  echo "==> added Pillow to requirements.txt"
fi

# ---------------------------------------------------------------------------
# 9. Frontend: api.js + App.js (small demo storefront)
# ---------------------------------------------------------------------------
mkdir -p "$FRONTEND_DIR/src"

cat > "$FRONTEND_DIR/src/api.js" <<'JSEOF'
const API_BASE = process.env.REACT_APP_API_BASE || "http://localhost:8010/api";

export async function getCategories() {
  const res = await fetch(`${API_BASE}/categories/`);
  return res.json();
}

export async function getProducts(categorySlug) {
  const url = categorySlug
    ? `${API_BASE}/products/?category=${encodeURIComponent(categorySlug)}`
    : `${API_BASE}/products/`;
  const res = await fetch(url);
  return res.json();
}

export async function getSections() {
  const res = await fetch(`${API_BASE}/sections/`);
  return res.json();
}

export async function applyPromoCode(code, customerEmail, subtotal) {
  const res = await fetch(`${API_BASE}/apply-promo/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, customer_email: customerEmail, subtotal }),
  });
  const data = await res.json();
  return { ok: res.ok, data };
}

export async function checkout(payload) {
  const res = await fetch(`${API_BASE}/checkout/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  return { ok: res.ok, data };
}
JSEOF
echo "==> wrote frontend/src/api.js"

cat > "$FRONTEND_DIR/src/App.js" <<'JSEOF'
import React, { useEffect, useState } from "react";
import "./App.css";
import { getCategories, getProducts, applyPromoCode, checkout } from "./api";

function Money({ value }) {
  return <span>₹{Number(value).toLocaleString("en-IN")}</span>;
}

function App() {
  const [categories, setCategories] = useState([]);
  const [activeCategory, setActiveCategory] = useState("");
  const [products, setProducts] = useState([]);
  const [cart, setCart] = useState({}); // { productId: quantity }

  const [customerName, setCustomerName] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [promoCode, setPromoCode] = useState("");
  const [promoMessage, setPromoMessage] = useState("");
  const [discountAmount, setDiscountAmount] = useState(0);
  const [orderResult, setOrderResult] = useState(null);

  useEffect(() => {
    getCategories().then(setCategories);
  }, []);

  useEffect(() => {
    getProducts(activeCategory).then(setProducts);
  }, [activeCategory]);

  const addToCart = (productId) => {
    setCart((prev) => ({ ...prev, [productId]: (prev[productId] || 0) + 1 }));
  };

  const removeFromCart = (productId) => {
    setCart((prev) => {
      const next = { ...prev };
      delete next[productId];
      return next;
    });
  };

  const cartItems = Object.entries(cart)
    .map(([productId, quantity]) => {
      const product = products.find((p) => String(p.id) === String(productId));
      return { product, quantity };
    })
    .filter((item) => item.product);

  const subtotal = cartItems.reduce(
    (sum, item) => sum + Number(item.product.final_price) * item.quantity,
    0
  );
  const total = Math.max(subtotal - discountAmount, 0);

  const handleApplyPromo = async () => {
    setPromoMessage("");
    setDiscountAmount(0);
    if (!promoCode || !customerEmail) {
      setPromoMessage("Enter your email and a promo code first.");
      return;
    }
    const { ok, data } = await applyPromoCode(promoCode, customerEmail, subtotal.toFixed(2));
    if (ok) {
      setDiscountAmount(Number(data.discount_amount));
      setPromoMessage(`Promo applied: -₹${data.discount_amount}`);
    } else {
      setPromoMessage(
        data.non_field_errors ? data.non_field_errors[0] : "Could not apply promo code."
      );
    }
  };

  const handleCheckout = async () => {
    const payload = {
      customer_name: customerName,
      customer_email: customerEmail,
      promo_code: promoCode,
      items: cartItems.map((item) => ({ product_id: item.product.id, quantity: item.quantity })),
    };
    const { ok, data } = await checkout(payload);
    if (ok) {
      setOrderResult(data);
      setCart({});
    } else {
      setPromoMessage(data.error || "Checkout failed.");
    }
  };

  return (
    <div className="App">
      <header className="App-header">
        <h1>Jiya Silver Jewels</h1>
        <p>Live-priced silver jewellery — demo storefront</p>
      </header>

      <nav className="categories">
        <button onClick={() => setActiveCategory("")} className={activeCategory === "" ? "active" : ""}>
          All
        </button>
        {categories.map((cat) => (
          <button
            key={cat.id}
            onClick={() => setActiveCategory(cat.slug)}
            className={activeCategory === cat.slug ? "active" : ""}
          >
            {cat.name}
          </button>
        ))}
      </nav>

      <main className="product-grid">
        {products.map((product) => (
          <div className="product-card" key={product.id}>
            {product.images && product.images[0] && (
              <img src={product.images[0].image} alt={product.name} />
            )}
            <h3>{product.name}</h3>
            <p>{product.net_weight_grams} g</p>
            <p className="price">
              <Money value={product.final_price} />
            </p>
            <button onClick={() => addToCart(product.id)}>Add to cart</button>
          </div>
        ))}
        {products.length === 0 && <p>No products yet — add some from the Django admin.</p>}
      </main>

      <aside className="cart">
        <h2>Cart</h2>
        {cartItems.length === 0 && <p>Your cart is empty.</p>}
        {cartItems.map((item) => (
          <div className="cart-row" key={item.product.id}>
            <span>
              {item.product.name} × {item.quantity}
            </span>
            <span>
              <Money value={item.product.final_price * item.quantity} />
            </span>
            <button onClick={() => removeFromCart(item.product.id)}>Remove</button>
          </div>
        ))}

        <div className="totals">
          <div>
            Subtotal: <Money value={subtotal} />
          </div>
          <div>
            Discount: -<Money value={discountAmount} />
          </div>
          <div>
            <strong>
              Total: <Money value={total} />
            </strong>
          </div>
        </div>

        <input
          placeholder="Your name"
          value={customerName}
          onChange={(e) => setCustomerName(e.target.value)}
        />
        <input
          placeholder="Your email"
          value={customerEmail}
          onChange={(e) => setCustomerEmail(e.target.value)}
        />
        <input
          placeholder="Promo code"
          value={promoCode}
          onChange={(e) => setPromoCode(e.target.value)}
        />
        <button onClick={handleApplyPromo}>Apply promo</button>
        {promoMessage && <p className="promo-message">{promoMessage}</p>}

        <button className="checkout-btn" disabled={cartItems.length === 0} onClick={handleCheckout}>
          Checkout (dummy payment)
        </button>

        {orderResult && (
          <div className="order-result">
            <p>Order #{orderResult.order_id} placed!</p>
            <p>Status: {orderResult.payment_status}</p>
            <p>
              Total paid: <Money value={orderResult.total} />
            </p>
          </div>
        )}
      </aside>
    </div>
  );
}

export default App;
JSEOF
echo "==> wrote frontend/src/App.js"

if [ -f "$FRONTEND_DIR/src/App.css" ] && ! grep -q "jiya-demo-styles" "$FRONTEND_DIR/src/App.css"; then
  cat >> "$FRONTEND_DIR/src/App.css" <<'CSSEOF'

/* jiya-demo-styles */
.categories { display: flex; gap: 8px; padding: 12px; flex-wrap: wrap; }
.categories button.active { font-weight: bold; text-decoration: underline; }
.product-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 16px; padding: 16px; }
.product-card { border: 1px solid #ddd; border-radius: 8px; padding: 12px; text-align: center; }
.product-card img { max-width: 100%; border-radius: 6px; }
.cart { border-top: 1px solid #ddd; padding: 16px; max-width: 400px; margin: 0 auto; text-align: left; }
.cart-row { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 4px; }
.cart input { display: block; width: 100%; margin: 6px 0; padding: 6px; }
.totals { margin: 10px 0; }
.order-result { margin-top: 12px; padding: 10px; border: 1px solid #4caf50; border-radius: 6px; }
CSSEOF
  echo "==> appended demo styles to frontend/src/App.css"
fi

# ---------------------------------------------------------------------------
# 10. Rebuild backend (new deps), bring stack up, migrate, chown, seed
# ---------------------------------------------------------------------------
echo "==> Rebuilding and restarting containers..."
$DC up -d --build

echo "==> Waiting for the database to be ready..."
sleep 3

echo "==> Making and applying migrations for 'jewels'..."
$DC exec -T backend python manage.py makemigrations jewels
$DC exec -T backend python manage.py migrate

echo "==> Reclaiming file ownership (migration files are created as root in the container)..."
HOST_UID="$(id -u)"
HOST_GID="$(id -g)"
$DC exec -T backend chown -R "$HOST_UID:$HOST_GID" /app || true

echo "==> Seeding demo data (pricing settings, a category, two products, a section, a promo code)..."
cat <<'PYEOF' | $DC exec -T backend python manage.py shell
from decimal import Decimal
from jewels.models import PricingSettings, Category, Product, HomeSection, PromoCode

pricing, _ = PricingSettings.objects.get_or_create(
    pk=1,
    defaults={
        "silver_rate_per_kg": Decimal("95000.00"),
        "margin_percent": Decimal("5.00"),
        "commission_percent": Decimal("0.00"),
        "commission_flat": Decimal("0.00"),
    },
)
print("Pricing settings ready:", pricing)

category, _ = Category.objects.get_or_create(
    name="Rings",
    defaults={"description": "Silver rings collection", "is_active": True, "order": 1},
)

Product.objects.get_or_create(
    sku="RING-001",
    defaults={
        "category": category,
        "name": "Classic Silver Band Ring",
        "description": "A simple, elegant silver band ring.",
        "net_weight_grams": Decimal("8.50"),
        "making_charges_percent": Decimal("3.00"),
        "stock_quantity": 25,
        "is_active": True,
    },
)
Product.objects.get_or_create(
    sku="RING-002",
    defaults={
        "category": category,
        "name": "Oxidised Silver Statement Ring",
        "description": "Bold oxidised silver ring with intricate design.",
        "net_weight_grams": Decimal("12.00"),
        "making_charges_percent": Decimal("5.00"),
        "stock_quantity": 15,
        "is_active": True,
    },
)
print("Demo products ready.")

section, _ = HomeSection.objects.get_or_create(
    title="Featured Rings",
    defaults={
        "section_type": "featured_products",
        "subtitle": "Hand-picked silver rings for you",
        "order": 1,
        "is_active": True,
    },
)
section.products.set(Product.objects.filter(category=category))
print("Demo home section ready.")

PromoCode.objects.get_or_create(
    code="WELCOME10",
    defaults={
        "discount_type": "percent",
        "discount_value": Decimal("10.00"),
        "min_bill_value": Decimal("1000.00"),
        "max_uses": 100,
        "is_active": True,
    },
)
print("Demo promo code ready: WELCOME10")
PYEOF

echo ""
echo "============================================================"
echo " Jiya Silver Jewels — catalog, pricing & promo codes ready!"
echo ""
echo "   Admin panel : http://localhost:8010/admin  (admin@jiya.com / 1234)"
echo "     -> Pricing Settings : edit the live silver rate, margin %,"
echo "                           commission % and flat commission"
echo "     -> Categories       : add/edit/remove product categories"
echo "     -> Products         : add products with up to several images each"
echo "     -> Home Sections    : add/edit/remove homepage sections"
echo "     -> Promo Codes      : discount %, flat, min bill value, max uses"
echo ""
echo "   API          : http://localhost:8010/api/products/"
echo "                  http://localhost:8010/api/categories/"
echo "                  http://localhost:8010/api/sections/"
echo "                  POST http://localhost:8010/api/apply-promo/"
echo "                  POST http://localhost:8010/api/checkout/  (dummy payment)"
echo ""
echo "   Demo storefront : http://localhost:3000"
echo "   Demo promo code : WELCOME10 (10% off, min bill Rs.1000)"
echo ""
echo " Restart the frontend if it was already running, so it picks up"
echo " the new App.js:"
echo "   $DC restart frontend"
echo "============================================================"