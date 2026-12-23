from decimal import Decimal
from datetime import timedelta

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
    manual_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Optional selling price override. Leave blank to use live silver pricing.",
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
        calculated_price = price_after_commission_percent + settings_obj.commission_flat
        final_price = self.manual_price if self.manual_price is not None else calculated_price

        return {
            "silver_rate_per_kg": settings_obj.silver_rate_per_kg,
            "rate_per_gram": rate_per_gram.quantize(Decimal("0.01")),
            "net_weight_grams": self.net_weight_grams,
            "base_price": base_price.quantize(Decimal("0.01")),
            "margin_percent": settings_obj.margin_percent,
            "making_charges_percent": self.making_charges_percent,
            "commission_percent": settings_obj.commission_percent,
            "commission_flat": settings_obj.commission_flat,
            "calculated_price": calculated_price.quantize(Decimal("0.01")),
            "manual_price": self.manual_price,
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


class ProductSpinImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="spin_images")
    image = models.ImageField(upload_to="products/360/")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"360 image for {self.product.name} (#{self.order})"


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


class Offer(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="offers/", blank=True, null=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title

    @property
    def is_live(self):
        now = timezone.now()
        return (
            self.is_active
            and (self.starts_at is None or self.starts_at <= now)
            and (self.ends_at is None or self.ends_at >= now)
        )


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
            discount = subtotal * self.discount_value / Decimal("100")
            return min(discount, subtotal).quantize(Decimal("0.01"))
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
    FULFILLMENT_STATUS = [
        ("placed", "Order placed"),
        ("processing", "Processing"),
        ("shipped", "Shipped"),
        ("out_for_delivery", "Out for delivery"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    customer = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    customer_name = models.CharField(max_length=150)
    customer_email = models.EmailField(blank=True)
    promo_code = models.ForeignKey(
        PromoCode, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=10, choices=PAYMENT_STATUS, default="pending")
    fulfillment_status = models.CharField(
        max_length=20, choices=FULFILLMENT_STATUS, default="placed"
    )
    carrier_name = models.CharField(max_length=100, blank=True)
    tracking_number = models.CharField(max_length=150, blank=True)
    tracking_url = models.URLField(blank=True)
    estimated_delivery = models.DateField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.pk} - {self.customer_email} - Rs.{self.total}"


class OrderTrackingUpdate(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="tracking_updates")
    status = models.CharField(max_length=20, choices=Order.FULFILLMENT_STATUS)
    details = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"Order #{self.order_id}: {self.get_status_display()}"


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


class ProductReview(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "customer"], name="one_review_per_customer_product"
            ),
            models.CheckConstraint(
                check=models.Q(rating__gte=1, rating__lte=5), name="review_rating_between_1_5"
            ),
        ]

    def __str__(self):
        return f"{self.rating}/5 for {self.product.name}"


class ReturnRequest(models.Model):
    RETURN_STATUSES = [
        ("requested", "Requested"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("received", "Item received"),
        ("refunded", "Refunded"),
    ]

    order_item = models.ForeignKey(
        OrderItem, on_delete=models.CASCADE, related_name="return_requests"
    )
    customer = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="returns")
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=RETURN_STATUSES, default="requested")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["order_item"], name="one_return_per_order_item")
        ]

    def __str__(self):
        return f"Return for order #{self.order_item.order_id}: {self.order_item.product.name}"

    @classmethod
    def return_deadline(cls, order):
        delivered = order.delivered_at or order.created_at
        return delivered + timedelta(days=7)
