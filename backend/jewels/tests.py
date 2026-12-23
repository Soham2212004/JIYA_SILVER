from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Category, Order, OrderItem, Product, ProductReview, PromoCode, ReturnRequest


class StorefrontAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.category = Category.objects.create(name="Rings")
        self.product = Product.objects.create(
            category=self.category,
            name="Silver band",
            sku="RING-001",
            net_weight_grams=Decimal("4.00"),
            stock_quantity=5,
            manual_price=Decimal("1200.00"),
        )
        self.user = get_user_model().objects.create_user(
            username="customer@example.com",
            email="customer@example.com",
            first_name="Customer",
            password="strong-test-password-123",
        )
        self.client.force_authenticate(self.user)

    def test_email_registration_and_login(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            "/api/auth/register/",
            {
                "full_name": "New Customer",
                "email": "new@example.com",
                "password": "strong-test-password-456",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn("token", response.data)

        self.client.credentials()
        response = self.client.post(
            "/api/auth/login/",
            {"email": "new@example.com", "password": "strong-test-password-456"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)

    def test_checkout_generates_downloadable_invoice_and_uses_admin_price(self):
        response = self.client.post(
            "/api/checkout/",
            {"items": [{"product_id": self.product.id, "quantity": 2}]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Decimal(response.data["total"]), Decimal("2400.00"))
        self.assertFalse(response.data["invoice_email_sent"])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)

        invoice = self.client.get(f"/api/orders/{response.data['order_id']}/invoice/")
        self.assertEqual(invoice.status_code, 200)
        self.assertEqual(invoice["Content-Type"], "application/pdf")
        self.assertTrue(invoice.content.startswith(b"%PDF"))

    def test_coupon_is_recorded_at_checkout_and_cannot_be_reused(self):
        PromoCode.objects.create(
            code="WELCOME",
            discount_type="percent",
            discount_value=Decimal("10"),
            max_uses=1,
        )
        response = self.client.post(
            "/api/checkout/",
            {"promo_code": "WELCOME", "items": [{"product_id": self.product.id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Decimal(response.data["discount_amount"]), Decimal("120.00"))
        retry = self.client.post(
            "/api/checkout/",
            {"promo_code": "WELCOME", "items": [{"product_id": self.product.id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(retry.status_code, 400)
        second_user = get_user_model().objects.create_user(
            username="second@example.com",
            email="second@example.com",
            password="strong-test-password-789",
        )
        self.client.force_authenticate(second_user)
        exhausted = self.client.post(
            "/api/checkout/",
            {"promo_code": "WELCOME", "items": [{"product_id": self.product.id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(exhausted.status_code, 400)

    def test_only_purchasers_can_review_and_delivered_items_can_be_returned(self):
        order = Order.objects.create(
            customer=self.user,
            customer_name=self.user.first_name,
            customer_email=self.user.email,
            total=Decimal("1200.00"),
            subtotal=Decimal("1200.00"),
            payment_status="paid",
            fulfillment_status="delivered",
        )
        item = OrderItem.objects.create(
            order=order, product=self.product, quantity=1, unit_price=Decimal("1200.00")
        )
        review = self.client.post(
            f"/api/products/{self.product.slug}/reviews/",
            {"rating": 5, "comment": "Beautiful"},
            format="json",
        )
        self.assertEqual(review.status_code, 201)
        self.assertTrue(ProductReview.objects.filter(product=self.product, customer=self.user).exists())

        return_response = self.client.post(
            f"/api/orders/{order.id}/returns/",
            {"order_item": item.id, "reason": "Changed my mind"},
            format="json",
        )
        self.assertEqual(return_response.status_code, 201)
        self.assertEqual(ReturnRequest.objects.count(), 1)
        customer_orders = self.client.get("/api/orders/")
        returned_item = customer_orders.data[0]["items"][0]
        self.assertFalse(returned_item["can_request_return"])
        self.assertEqual(returned_item["return_status"], "Requested")

    def test_return_window_closes_seven_days_after_delivery(self):
        order = Order.objects.create(
            customer=self.user,
            customer_name=self.user.first_name,
            customer_email=self.user.email,
            total=Decimal("1200.00"),
            subtotal=Decimal("1200.00"),
            payment_status="paid",
            fulfillment_status="delivered",
            delivered_at=timezone.now() - timedelta(days=8),
        )
        item = OrderItem.objects.create(
            order=order, product=self.product, quantity=1, unit_price=Decimal("1200.00")
        )
        response = self.client.post(
            f"/api/orders/{order.id}/returns/",
            {"order_item": item.id, "reason": "Changed my mind"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ReturnRequest.objects.count(), 0)

    def test_checkout_requires_sign_in(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            "/api/checkout/",
            {"items": [{"product_id": self.product.id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(response.status_code, 401)
