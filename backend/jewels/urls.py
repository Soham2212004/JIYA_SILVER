from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    CategoryViewSet,
    ProductViewSet,
    HomeSectionViewSet,
    ApplyPromoCodeView,
    CheckoutView,
    LoginView,
    LogoutView,
    OfferViewSet,
    OrderInvoiceView,
    OrderReturnView,
    OrderViewSet,
    ProductReviewListView,
    RegisterView,
)

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("products", ProductViewSet, basename="product")
router.register("sections", HomeSectionViewSet, basename="section")
router.register("offers", OfferViewSet, basename="offer")
router.register("orders", OrderViewSet, basename="order")

urlpatterns = [
    path("", include(router.urls)),
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("apply-promo/", ApplyPromoCodeView.as_view(), name="apply-promo"),
    path("checkout/", CheckoutView.as_view(), name="checkout"),
    path("products/<slug:slug>/reviews/", ProductReviewListView.as_view(), name="product-reviews"),
    path("orders/<int:order_id>/invoice/", OrderInvoiceView.as_view(), name="order-invoice"),
    path("orders/<int:order_id>/returns/", OrderReturnView.as_view(), name="order-returns"),
]
