# Jiya Silver Jewels

React storefront with a Django REST API and PostgreSQL database.

## Run locally

Run `./setup.sh` from the repository root. The storefront is at
`http://localhost:3001` (port 3000 is used by another local service), the API
is at `http://localhost:8010/api/`, and the staff portal is at
`http://localhost:8010/admin/`.

## Customer features

- Create an account and sign in with email and password.
- Browse products, use coupon codes, and place demo checkouts.
- View admin-uploaded image sequences as an interactive 360-degree product
  view, and leave one purchase-verified rating/review per product.
- View order status, carrier/tracking information, and status history.
- Download invoices from My orders. Invoices are emailed when SMTP is
  configured and an email address is available.
- Request a return within seven days of delivery.

Payments are currently simulated and mark successful checkouts as paid.
Shipping status and tracking information are entered by staff; no carrier API
or mobile OTP provider is connected yet.

## Staff management

Sign in to Django admin with a staff account. Manage categories, products,
product images and ordered 360-degree image frames, homepage sections/banners,
offers, silver pricing, promo codes, orders, tracking updates, reviews, and
return requests there. Product `Manual price` is an optional override; leave it
blank to use the live silver-rate calculation.

When staff change an order's fulfillment status, a customer-visible tracking
event is created. Enter the carrier name, tracking number, tracking URL, and
estimated delivery on the order to show those details to the customer.

## Invoice email

Set these values in the repository's `.env` file to enable SMTP delivery:

```dotenv
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=your-smtp-user
EMAIL_HOST_PASSWORD=your-smtp-password
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL=orders@example.com
```

Restart the backend after changing environment settings. If SMTP is not
configured or email delivery fails, customers can still download their PDF
invoice from My orders.
