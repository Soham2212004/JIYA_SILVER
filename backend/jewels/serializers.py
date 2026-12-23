from django.contrib.auth import authenticate, get_user_model, password_validation
from django.db.models import Avg
from django.utils import timezone
from rest_framework import serializers

from .models import (
    Category,
    HomeSection,
    Offer,
    Order,
    OrderItem,
    OrderTrackingUpdate,
    Product,
    ProductImage,
    ProductReview,
    ProductSpinImage,
    PromoCode,
    ReturnRequest,
)


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt_text", "order"]


class ProductSpinImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductSpinImage
        fields = ["id", "image", "order"]


class ProductReviewSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.first_name", read_only=True)
    rating = serializers.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = ProductReview
        fields = ["id", "rating", "comment", "customer_name", "created_at"]
        read_only_fields = ["id", "customer_name", "created_at"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "description", "image", "is_active", "order"]


class ProductSerializer(serializers.ModelSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    spin_images = ProductSpinImageSerializer(many=True, read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    price_breakdown = serializers.SerializerMethodField()
    final_price = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    review_count = serializers.SerializerMethodField()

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
            "spin_images",
            "final_price",
            "price_breakdown",
            "average_rating",
            "review_count",
        ]

    def get_price_breakdown(self, obj):
        return obj.get_price_breakdown()

    def get_final_price(self, obj):
        return obj.get_price_breakdown()["final_price"]

    def get_average_rating(self, obj):
        result = obj.reviews.aggregate(value=Avg("rating"))
        return result["value"]

    def get_review_count(self, obj):
        return obj.reviews.count()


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


class OfferSerializer(serializers.ModelSerializer):
    class Meta:
        model = Offer
        fields = ["id", "title", "description", "image", "starts_at", "ends_at"]


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_email(self, value):
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    def create(self, validated_data):
        user_model = get_user_model()
        email = validated_data["email"].strip().lower()
        user = user_model.objects.create_user(
            username=email,
            email=email,
            password=validated_data["password"],
            first_name=validated_data["full_name"].strip(),
        )
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user_model = get_user_model()
        user = user_model.objects.filter(email__iexact=data["email"]).first()
        username = user.username if user else data["email"]
        user = authenticate(username=username, password=data["password"])
        if not user or not user.is_active:
            raise serializers.ValidationError("Invalid email or password.")
        data["user"] = user
        return data


class ApplyPromoSerializer(serializers.Serializer):
    code = serializers.CharField()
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

        user_email = self.context["request"].user.email
        if promo.usages.filter(customer_email__iexact=user_email).exists():
            raise serializers.ValidationError("You have already used this promo code.")

        data["promo"] = promo
        return data


class CheckoutItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, max_value=100)


class CheckoutSerializer(serializers.Serializer):
    items = CheckoutItemSerializer(many=True, allow_empty=False)
    promo_code = serializers.CharField(required=False, allow_blank=True)

    def validate_items(self, items):
        product_ids = [item["product_id"] for item in items]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError("Each product may appear only once.")
        return items


class OrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    return_status = serializers.SerializerMethodField()
    can_request_return = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "product_name",
            "quantity",
            "unit_price",
            "line_total",
            "return_status",
            "can_request_return",
        ]

    def get_return_status(self, obj):
        request = next(iter(obj.return_requests.all()), None)
        return request.get_status_display() if request else None

    def get_can_request_return(self, obj):
        if obj.order.fulfillment_status != "delivered":
            return False
        return (
            not obj.return_requests.exists()
            and timezone.now() <= ReturnRequest.return_deadline(obj.order)
        )


class OrderTrackingUpdateSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = OrderTrackingUpdate
        fields = ["id", "status", "status_label", "details", "created_at"]


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    tracking_updates = OrderTrackingUpdateSerializer(many=True, read_only=True)
    fulfillment_status_label = serializers.CharField(
        source="get_fulfillment_status_display", read_only=True
    )

    class Meta:
        model = Order
        fields = [
            "id",
            "customer_name",
            "customer_email",
            "subtotal",
            "discount_amount",
            "total",
            "payment_status",
            "fulfillment_status",
            "fulfillment_status_label",
            "carrier_name",
            "tracking_number",
            "tracking_url",
            "estimated_delivery",
            "delivered_at",
            "created_at",
            "items",
            "tracking_updates",
        ]


class ReturnRequestSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="order_item.product.name", read_only=True)
    order_id = serializers.IntegerField(source="order_item.order_id", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ReturnRequest
        fields = [
            "id",
            "order_item",
            "product_name",
            "order_id",
            "reason",
            "status",
            "status_label",
            "created_at",
        ]
        read_only_fields = ["id", "status", "created_at"]

