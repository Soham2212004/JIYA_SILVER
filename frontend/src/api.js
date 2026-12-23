const API_BASE = process.env.REACT_APP_API_BASE || "http://localhost:8010/api";

async function request(path, options = {}) {
  const token = localStorage.getItem("jiya-token");
  const headers = {
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(token ? { Authorization: `Token ${token}` } : {}),
    ...options.headers,
  };
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = response.status === 204 ? null : await response.json();
  return { ok: response.ok, data };
}

export async function getCategories() {
  const { data } = await request("/categories/");
  return data;
}

export async function getProducts(categorySlug) {
  const query = categorySlug ? `?category=${encodeURIComponent(categorySlug)}` : "";
  const { data } = await request(`/products/${query}`);
  return data;
}

export async function getSections() {
  const { data } = await request("/sections/");
  return data;
}

export async function getOffers() {
  const { data } = await request("/offers/");
  return data;
}

export async function login(email, password) {
  return request("/auth/login/", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function register(fullName, email, password) {
  return request("/auth/register/", {
    method: "POST",
    body: JSON.stringify({ full_name: fullName, email, password }),
  });
}

export async function logout() {
  return request("/auth/logout/", { method: "POST" });
}

export async function applyPromoCode(code, subtotal) {
  return request("/apply-promo/", {
    method: "POST",
    body: JSON.stringify({ code, subtotal }),
  });
}

export async function checkout(payload) {
  return request("/checkout/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getOrders() {
  return request("/orders/");
}

export async function getReviews(slug) {
  return request(`/products/${encodeURIComponent(slug)}/reviews/`);
}

export async function submitReview(slug, review) {
  return request(`/products/${encodeURIComponent(slug)}/reviews/`, {
    method: "POST",
    body: JSON.stringify(review),
  });
}

export async function requestReturn(orderId, orderItem, reason) {
  return request(`/orders/${orderId}/returns/`, {
    method: "POST",
    body: JSON.stringify({ order_item: orderItem, reason }),
  });
}

export async function getReturns(orderId) {
  return request(`/orders/${orderId}/returns/`);
}

export async function downloadInvoice(orderId) {
  const token = localStorage.getItem("jiya-token");
  const response = await fetch(`${API_BASE}/orders/${orderId}/invoice/`, {
    headers: token ? { Authorization: `Token ${token}` } : {},
  });
  if (!response.ok) {
    const data = await response.json();
    throw new Error(data.detail || "Could not download invoice.");
  }
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `jiya-silver-invoice-${orderId}.pdf`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
