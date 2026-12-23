import logging
import smtplib
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from rest_framework import permissions, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    Category,
    HomeSection,
    Offer,
    Order,
    OrderItem,
    OrderTrackingUpdate,
    Product,
    ProductReview,
    PromoCode,
    PromoCodeUsage,
    ReturnRequest,
)
from .serializers import (
    ApplyPromoSerializer,
    CheckoutSerializer,
    CategorySerializer,
    HomeSectionSerializer,
    LoginSerializer,
    OfferSerializer,
    OrderSerializer,
    ProductReviewSerializer,
    ProductSerializer,
    RegisterSerializer,
    ReturnRequestSerializer,
)

logger = logging.getLogger(__name__)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.filter(is_active=True)
    serializer_class = CategorySerializer
    lookup_field = "slug"


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = (
        Product.objects.filter(is_active=True)
        .select_related("category")
        .prefetch_related("images", "spin_images", "reviews")
    )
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


class OfferViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OfferSerializer

    def get_queryset(self):
        now = timezone.now()
        live_dates = (
            (Q(starts_at__isnull=True) | Q(starts_at__lte=now))
            & (Q(ends_at__isnull=True) | Q(ends_at__gte=now))
        )
        return Offer.objects.filter(is_active=True).filter(live_dates)


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": {"email": user.email, "full_name": user.first_name},
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": {"email": user.email, "full_name": user.first_name},
            }
        )


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        request.user.auth_token.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApplyPromoCodeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ApplyPromoSerializer(data=request.data, context={"request": request})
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


class CheckoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items_data = serializer.validated_data["items"]
        promo_code_str = serializer.validated_data.get("promo_code", "").strip().upper()

        product_ids = [item["product_id"] for item in items_data]
        products = {
            product.id: product
            for product in Product.objects.select_for_update().filter(
                id__in=product_ids, is_active=True
            )
        }
        if len(products) != len(set(product_ids)):
            raise ValidationError({"items": "One or more products are unavailable."})

        for item in items_data:
            product = products[item["product_id"]]
            if item["quantity"] > product.stock_quantity:
                raise ValidationError(
                    {"items": f"Only {product.stock_quantity} of {product.name} are in stock."}
                )

        promo = None
        if promo_code_str:
            try:
                promo = PromoCode.objects.select_for_update().get(code=promo_code_str)
            except PromoCode.DoesNotExist as exc:
                raise ValidationError({"promo_code": "Invalid promo code."}) from exc
            valid, message = promo.is_valid_now()
            if not valid:
                raise ValidationError({"promo_code": message})
            if promo.usages.filter(customer_email__iexact=request.user.email).exists():
                raise ValidationError({"promo_code": "You have already used this promo code."})

        order = Order.objects.create(
            customer=request.user,
            customer_name=request.user.first_name or request.user.email,
            customer_email=request.user.email,
        )
        subtotal = Decimal("0.00")
        for item in items_data:
            product = products[item["product_id"]]
            quantity = item["quantity"]
            unit_price = product.final_price
            OrderItem.objects.create(
                order=order, product=product, quantity=quantity, unit_price=unit_price
            )
            product.stock_quantity -= quantity
            product.save(update_fields=["stock_quantity"])
            subtotal += unit_price * quantity

        discount_amount = Decimal("0.00")
        if promo:
            if subtotal < promo.min_bill_value:
                raise ValidationError(
                    {"promo_code": f"Minimum bill value of Rs.{promo.min_bill_value} required."}
                )
            discount_amount = promo.calculate_discount(subtotal)
            PromoCodeUsage.objects.create(promo_code=promo, customer_email=request.user.email)
            promo.used_count += 1
            promo.save(update_fields=["used_count"])

        order.subtotal = subtotal
        order.discount_amount = discount_amount
        order.total = (subtotal - discount_amount).quantize(Decimal("0.01"))
        order.promo_code = promo
        order.payment_status = "paid"
        order.save()
        OrderTrackingUpdate.objects.create(
            order=order, status="placed", details="Your order has been confirmed."
        )

        invoice_email_sent = send_invoice_email(order)
        return Response(
            {
                "order_id": order.id,
                "subtotal": order.subtotal,
                "discount_amount": order.discount_amount,
                "total": order.total,
                "payment_status": order.payment_status,
                "invoice_email_sent": invoice_email_sent,
            },
            status=status.HTTP_201_CREATED,
        )


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = (
            Order.objects.prefetch_related(
                "items__product", "items__return_requests", "tracking_updates"
            )
            .order_by("-created_at")
        )
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(customer=self.request.user)


class ProductReviewListView(APIView):
    permission_classes = [permissions.AllowAny]

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated()]
        return super().get_permissions()

    def get(self, request, slug):
        product = Product.objects.filter(slug=slug, is_active=True).first()
        if product is None:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ProductReviewSerializer(product.reviews.all(), many=True).data)

    def post(self, request, slug):
        product = Product.objects.filter(slug=slug, is_active=True).first()
        if product is None:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
        has_purchased = OrderItem.objects.filter(
            product=product, order__customer=request.user, order__payment_status="paid"
        ).exists()
        if not has_purchased:
            raise ValidationError("Reviews are available only to customers who bought this product.")
        if ProductReview.objects.filter(product=product, customer=request.user).exists():
            raise ValidationError("You have already reviewed this product.")
        serializer = ProductReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = serializer.save(product=product, customer=request.user)
        return Response(ProductReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class OrderReturnView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id):
        order = self._get_customer_order(request, order_id)
        returns = ReturnRequest.objects.filter(order_item__order=order, customer=request.user)
        return Response(ReturnRequestSerializer(returns, many=True).data)

    def post(self, request, order_id):
        order = self._get_customer_order(request, order_id)
        item_id = request.data.get("order_item")
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Please provide a return reason."})
        item = order.items.filter(id=item_id).first()
        if item is None:
            raise ValidationError({"order_item": "This item is not part of the order."})
        if order.fulfillment_status != "delivered":
            raise ValidationError("Returns can be requested after delivery.")
        deadline = ReturnRequest.return_deadline(order)
        if timezone.now() > deadline:
            raise ValidationError("The 7-day return period has ended.")
        if ReturnRequest.objects.filter(order_item=item).exists():
            raise ValidationError("A return request already exists for this item.")
        return_request = ReturnRequest.objects.create(
            order_item=item, customer=request.user, reason=reason
        )
        return Response(
            ReturnRequestSerializer(return_request).data, status=status.HTTP_201_CREATED
        )

    @staticmethod
    def _get_customer_order(request, order_id):
        try:
            return Order.objects.prefetch_related("items__product").get(
                pk=order_id, customer=request.user
            )
        except Order.DoesNotExist as exc:
            from rest_framework.exceptions import NotFound

            raise NotFound("Order not found.") from exc


def build_invoice_pdf(order):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 55
    pdf.setTitle(f"Jiya Silver invoice #{order.id}")
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(48, y, "Jiya Silver Jewels")
    y -= 32
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(48, y, f"Invoice #{order.id}")
    y -= 22
    pdf.setFont("Helvetica", 10)
    pdf.drawString(48, y, f"Order date: {timezone.localtime(order.created_at).strftime('%d %b %Y')}")
    y -= 16
    pdf.drawString(48, y, f"Customer: {order.customer_name}  |  {order.customer_email}")
    y -= 30
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(48, y, "Product")
    pdf.drawString(width - 250, y, "Qty")
    pdf.drawString(width - 190, y, "Unit price")
    pdf.drawString(width - 105, y, "Amount")
    y -= 16
    pdf.setFont("Helvetica", 10)
    for item in order.items.select_related("product").all():
        name = item.product.name[:38]
        pdf.drawString(48, y, name)
        pdf.drawRightString(width - 220, y, str(item.quantity))
        pdf.drawRightString(width - 130, y, f"Rs. {item.unit_price:.2f}")
        pdf.drawRightString(width - 48, y, f"Rs. {item.line_total:.2f}")
        y -= 18
        if y < 100:
            pdf.showPage()
            y = height - 55
            pdf.setFont("Helvetica", 10)
    y -= 12
    pdf.drawRightString(width - 48, y, f"Subtotal: Rs. {order.subtotal:.2f}")
    y -= 17
    pdf.drawRightString(width - 48, y, f"Discount: Rs. {order.discount_amount:.2f}")
    y -= 20
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawRightString(width - 48, y, f"Total: Rs. {order.total:.2f}")
    pdf.save()
    return buffer.getvalue()


def send_invoice_email(order):
    if not order.customer_email or not settings.EMAIL_HOST:
        return False
    try:
        message = EmailMessage(
            subject=f"Your Jiya Silver order #{order.id} invoice",
            body=f"Thank you for your order. Your invoice for order #{order.id} is attached.",
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.customer_email],
        )
        message.attach(f"jiya-silver-invoice-{order.id}.pdf", build_invoice_pdf(order), "application/pdf")
        message.send(fail_silently=False)
        return True
    except (OSError, smtplib.SMTPException):
        logger.exception("Could not email invoice for order %s", order.id)
        return False


class OrderInvoiceView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, order_id):
        queryset = Order.objects.prefetch_related("items__product")
        if not request.user.is_staff:
            queryset = queryset.filter(customer=request.user)
        order = queryset.filter(pk=order_id).first()
        if order is None:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(build_invoice_pdf(order), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="jiya-silver-invoice-{order.id}.pdf"'
        return response

