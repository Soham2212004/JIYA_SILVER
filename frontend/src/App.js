import React, { useEffect, useMemo, useState } from "react";
import "./App.css";
import {
  applyPromoCode,
  checkout,
  downloadInvoice,
  getCategories,
  getOffers,
  getOrders,
  getProducts,
  getReviews,
  getSections,
  login,
  logout,
  register,
  requestReturn,
  submitReview,
} from "./api";

function Money({ value }) {
  return <span>₹{Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}</span>;
}

function getErrorMessage(data, fallback) {
  if (!data) return fallback;
  if (typeof data === "string") return data;
  const firstValue = Object.values(data)[0];
  if (Array.isArray(firstValue)) return String(firstValue[0]);
  if (typeof firstValue === "string") return firstValue;
  return data.detail || data.error || fallback;
}

function App() {
  const [categories, setCategories] = useState([]);
  const [activeCategory, setActiveCategory] = useState("");
  const [products, setProducts] = useState([]);
  const [sections, setSections] = useState([]);
  const [offers, setOffers] = useState([]);
  const [cart, setCart] = useState({});
  const [user, setUser] = useState(() => {
    const savedUser = localStorage.getItem("jiya-user");
    return savedUser ? JSON.parse(savedUser) : null;
  });
  const [authMode, setAuthMode] = useState("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authMessage, setAuthMessage] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [promoCode, setPromoCode] = useState("");
  const [promoMessage, setPromoMessage] = useState("");
  const [discountAmount, setDiscountAmount] = useState(0);
  const [notice, setNotice] = useState("");
  const [orderResult, setOrderResult] = useState(null);
  const [orders, setOrders] = useState([]);
  const [selectedProduct, setSelectedProduct] = useState(null);
  const [reviews, setReviews] = useState([]);
  const [reviewRating, setReviewRating] = useState("5");
  const [reviewComment, setReviewComment] = useState("");
  const [reviewMessage, setReviewMessage] = useState("");
  const [returnItem, setReturnItem] = useState(null);
  const [returnReason, setReturnReason] = useState("");
  const [returnMessage, setReturnMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    Promise.all([getCategories(), getProducts(), getSections(), getOffers()])
      .then(([categoryData, productData, sectionData, offerData]) => {
        setCategories(categoryData);
        setProducts(productData);
        setSections(sectionData);
        setOffers(offerData);
      })
      .catch(() => setLoadError("We couldn't load the shop. Please refresh to try again."));
  }, []);

  useEffect(() => {
    if (!user) {
      setOrders([]);
      return;
    }
    getOrders()
      .then(({ ok, data }) => {
        if (ok) setOrders(data);
        else setNotice(getErrorMessage(data, "Could not load your orders."));
      })
      .catch(() => setNotice("Could not load your orders."));
  }, [user]);

  const visibleProducts = useMemo(
    () =>
      activeCategory
        ? products.filter((product) => product.category === activeCategory)
        : products,
    [activeCategory, products]
  );

  const cartItems = Object.entries(cart)
    .map(([id, quantity]) => ({
      product: products.find((product) => String(product.id) === id),
      quantity,
    }))
    .filter((item) => item.product);
  const subtotal = cartItems.reduce(
    (sum, item) => sum + Number(item.product.final_price) * item.quantity,
    0
  );
  const total = Math.max(subtotal - discountAmount, 0);

  const updateCart = (productId, change) => {
    setCart((current) => {
      const nextQuantity = (current[productId] || 0) + change;
      if (nextQuantity <= 0) {
        const next = { ...current };
        delete next[productId];
        return next;
      }
      const product = products.find((item) => item.id === productId);
      if (product && nextQuantity > product.stock_quantity) {
        setNotice(`Only ${product.stock_quantity} of ${product.name} are in stock.`);
        return current;
      }
      return { ...current, [productId]: nextQuantity };
    });
    setDiscountAmount(0);
    setPromoMessage("");
  };

  const handleAuth = async (event) => {
    event.preventDefault();
    setAuthBusy(true);
    setAuthMessage("");
    try {
      const result =
        authMode === "register"
          ? await register(authName, authEmail, authPassword)
          : await login(authEmail, authPassword);
      if (!result.ok) {
        setAuthMessage(getErrorMessage(result.data, "Couldn't sign you in."));
        return;
      }
      localStorage.setItem("jiya-token", result.data.token);
      localStorage.setItem("jiya-user", JSON.stringify(result.data.user));
      setUser(result.data.user);
      setAuthPassword("");
      setAuthMessage("");
      setNotice(`Welcome${result.data.user.full_name ? `, ${result.data.user.full_name}` : ""}.`);
    } catch {
      setAuthMessage("Couldn't connect to the shop. Please try again.");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      localStorage.removeItem("jiya-token");
      localStorage.removeItem("jiya-user");
      setUser(null);
      setOrders([]);
      setNotice("You have signed out.");
    }
  };

  const handleApplyPromo = async () => {
    setPromoMessage("");
    setDiscountAmount(0);
    if (!user) {
      setPromoMessage("Sign in to apply a coupon.");
      return;
    }
    if (!promoCode.trim()) {
      setPromoMessage("Enter a coupon code first.");
      return;
    }
    try {
      const { ok, data } = await applyPromoCode(promoCode, subtotal.toFixed(2));
      if (ok) {
        setDiscountAmount(Number(data.discount_amount));
        setPromoMessage(`Coupon applied — you save ₹${data.discount_amount}.`);
      } else {
        setPromoMessage(getErrorMessage(data, "Could not apply this coupon."));
      }
    } catch {
      setPromoMessage("Could not check the coupon. Please try again.");
    }
  };

  const handleCheckout = async () => {
    if (!user) {
      setNotice("Please sign in before checking out.");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      const { ok, data } = await checkout({
        promo_code: promoCode,
        items: cartItems.map(({ product, quantity }) => ({
          product_id: product.id,
          quantity,
        })),
      });
      if (!ok) {
        setNotice(getErrorMessage(data, "Checkout failed."));
        return;
      }
      setOrderResult(data);
      setCart({});
      setDiscountAmount(0);
      setPromoCode("");
      const [latestOrders, latestProducts] = await Promise.all([getOrders(), getProducts()]);
      if (latestOrders.ok) setOrders(latestOrders.data);
      setProducts(latestProducts);
      setNotice(
        data.invoice_email_sent
          ? `Order #${data.order_id} placed. Your invoice was emailed to ${user.email}.`
          : `Order #${data.order_id} placed. Download your invoice from My orders.`
      );
    } catch {
      setNotice("Checkout couldn't be completed. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const openProduct = async (product) => {
    setSelectedProduct(product);
    setReviewMessage("");
    try {
      const result = await getReviews(product.slug);
      if (result.ok) setReviews(result.data);
      else setReviews([]);
    } catch {
      setReviews([]);
    }
  };

  const handleReview = async (event) => {
    event.preventDefault();
    if (!selectedProduct) return;
    const { ok, data } = await submitReview(selectedProduct.slug, {
      rating: Number(reviewRating),
      comment: reviewComment,
    });
    if (!ok) {
      setReviewMessage(getErrorMessage(data, "Could not post your review."));
      return;
    }
    setReviews((current) => [data, ...current]);
    setReviewComment("");
    setReviewMessage("Thanks for sharing your review.");
  };

  const handleReturn = async (orderId, itemId) => {
    const result = await requestReturn(orderId, itemId, returnReason);
    if (!result.ok) {
      setReturnMessage(getErrorMessage(result.data, "Could not request this return."));
      return;
    }
    setReturnMessage("Your return request has been sent to our team.");
    setReturnItem(null);
    setReturnReason("");
    const latest = await getOrders();
    if (latest.ok) setOrders(latest.data);
  };

  const handleInvoice = async (orderId) => {
    try {
      await downloadInvoice(orderId);
    } catch (error) {
      setNotice(error.message);
    }
  };

  return (
    <div className="store">
      <div className="announcement">Complimentary insured shipping on every order</div>
      <header className="site-header">
        <a className="brand" href="#top" aria-label="Jiya Silver home">
          <span className="brand-mark">J</span>
          <span>
            <strong>JIYA</strong>
            <small>SILVER JEWELS</small>
          </span>
        </a>
        <nav className="header-nav" aria-label="Main navigation">
          <a href="#collection">Shop</a>
          <a href="#offers">Offers</a>
          {user && <a href="#my-orders">My orders</a>}
        </nav>
        {user ? (
          <div className="signed-in">
            <span>{user.full_name || user.email}</span>
            <button className="text-button" onClick={handleLogout}>Sign out</button>
          </div>
        ) : (
          <a className="header-sign-in" href="#account">Sign in</a>
        )}
      </header>

      <main id="top">
        <section className="hero">
          <div className="hero-content">
            <p className="eyebrow">TIMELESS BY NATURE</p>
            <h1>Silver, made<br />to be <em>cherished.</em></h1>
            <p>Thoughtful pieces in beautiful silver, crafted for all the moments that matter.</p>
            <a className="button button-dark" href="#collection">Explore the collection <span>↗</span></a>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="hero-orbit orbit-one" />
            <div className="hero-orbit orbit-two" />
            <div className="hero-silver">✳</div>
            <span className="hero-caption">925<br />STERLING SILVER</span>
          </div>
        </section>

        <div className="trust-row">
          <span>925 sterling silver</span><i />
          <span>Made with care</span><i />
          <span>7-day returns</span><i />
          <span>Secure checkout</span>
        </div>

        {notice && <div className="notice" role="status">{notice}<button onClick={() => setNotice("")}>×</button></div>}
        {loadError && <div className="notice notice-error">{loadError}</div>}

        {sections.filter((section) => section.section_type === "banner").map((section) => (
          <section className="feature-banner" key={section.id}>
            {section.image && <img src={section.image} alt="" />}
            <div><p className="eyebrow">{section.subtitle}</p><h2>{section.title}</h2><p>{section.content}</p></div>
          </section>
        ))}

        <section className="collection-section" id="collection">
          <div className="section-heading">
            <div><p className="eyebrow">THE JIYA EDIT</p><h2>Made for your moments</h2></div>
            <p>Everyday keepsakes, with a little extra meaning.</p>
          </div>
          <nav className="category-tabs" aria-label="Product categories">
            <button className={!activeCategory ? "selected" : ""} onClick={() => setActiveCategory("")}>All pieces</button>
            {categories.map((category) => (
              <button
                key={category.id}
                className={activeCategory === category.id ? "selected" : ""}
                onClick={() => setActiveCategory(category.id)}
              >
                {category.name}
              </button>
            ))}
          </nav>
          <div className="product-grid">
            {visibleProducts.map((product, index) => (
              <article className="product-card" key={product.id}>
                <button className="product-image" onClick={() => openProduct(product)} aria-label={`View ${product.name}`}>
                  {product.images?.[0] ? (
                    <img src={product.images[0].image} alt={product.images[0].alt_text || product.name} />
                  ) : (
                    <span className={`placeholder-art art-${index % 4}`}><span>✳</span></span>
                  )}
                  {product.spin_images?.length > 1 && <span className="spin-badge">360° view</span>}
                </button>
                <div className="product-details">
                  <p className="product-category">{product.category_name}</p>
                  <h3>{product.name}</h3>
                  <div className="product-meta">
                    <span className="product-price"><Money value={product.final_price} /></span>
                    <span>{product.net_weight_grams} g</span>
                  </div>
                  <div className="product-actions">
                    <button className="button button-outline" onClick={() => openProduct(product)}>Details & reviews</button>
                    <button
                      className="button button-dark"
                      disabled={product.stock_quantity < 1}
                      onClick={() => updateCart(product.id, 1)}
                    >
                      {product.stock_quantity ? "Add to bag" : "Sold out"}
                    </button>
                  </div>
                </div>
              </article>
            ))}
            {visibleProducts.length === 0 && (
              <p className="empty-state">Our next pieces are being prepared. Please check back soon.</p>
            )}
          </div>
        </section>

        {selectedProduct && (
          <section className="product-panel" aria-label={`${selectedProduct.name} product details`}>
            <button className="close-panel" onClick={() => setSelectedProduct(null)} aria-label="Close product details">×</button>
            <div className="detail-media">
              {selectedProduct.spin_images?.length ? (
                <>
                  <img
                    className="spin-frame"
                    src={selectedProduct.spin_images[0].image}
                    alt={`${selectedProduct.name} 360 degree view`}
                    onTouchMove={(event) => {
                      const bounds = event.currentTarget.getBoundingClientRect();
                      const frame = Math.min(
                        selectedProduct.spin_images.length - 1,
                        Math.max(0, Math.floor(((event.touches[0].clientX - bounds.left) / bounds.width) * selectedProduct.spin_images.length))
                      );
                      event.currentTarget.src = selectedProduct.spin_images[frame].image;
                    }}
                    onMouseMove={(event) => {
                      if (event.buttons !== 1) return;
                      const bounds = event.currentTarget.getBoundingClientRect();
                      const frame = Math.min(
                        selectedProduct.spin_images.length - 1,
                        Math.max(0, Math.floor(((event.clientX - bounds.left) / bounds.width) * selectedProduct.spin_images.length))
                      );
                      event.currentTarget.src = selectedProduct.spin_images[frame].image;
                    }}
                  />
                  <p>Drag across the piece to explore its 360° view</p>
                </>
              ) : selectedProduct.images?.[0] ? (
                <img src={selectedProduct.images[0].image} alt={selectedProduct.name} />
              ) : (
                <div className="placeholder-art art-0"><span>✳</span></div>
              )}
            </div>
            <div className="detail-content">
              <p className="eyebrow">{selectedProduct.category_name} · {selectedProduct.net_weight_grams} g</p>
              <h2>{selectedProduct.name}</h2>
              <p>{selectedProduct.description || "A thoughtful piece, crafted in sterling silver."}</p>
              <p className="detail-price"><Money value={selectedProduct.final_price} /></p>
              <p className="rating-summary">
                {selectedProduct.average_rating
                  ? `★ ${Number(selectedProduct.average_rating).toFixed(1)} · ${selectedProduct.review_count} reviews`
                  : "Be the first to review this piece"}
              </p>
              <div className="review-list">
                <h3>Customer reviews</h3>
                {reviews.length ? reviews.map((review) => (
                  <article className="review" key={review.id}>
                    <span>{"★".repeat(review.rating)}{"☆".repeat(5 - review.rating)}</span>
                    <p>{review.comment || "Loved this piece."}</p>
                    <small>{review.customer_name || "Verified customer"}</small>
                  </article>
                )) : <p>No reviews yet.</p>}
              </div>
              {user ? (
                <form className="review-form" onSubmit={handleReview}>
                  <h3>Share your experience</h3>
                  <label>Rating
                    <select value={reviewRating} onChange={(event) => setReviewRating(event.target.value)}>
                      {[5, 4, 3, 2, 1].map((rating) => <option key={rating} value={rating}>{rating} stars</option>)}
                    </select>
                  </label>
                  <textarea value={reviewComment} onChange={(event) => setReviewComment(event.target.value)} placeholder="What did you think?" />
                  <button className="button button-dark" type="submit">Post review</button>
                  {reviewMessage && <p className="form-message">{reviewMessage}</p>}
                </form>
              ) : <p className="muted">Sign in and purchase this piece to leave a verified review.</p>}
            </div>
          </section>
        )}

        <section className="offers-section" id="offers">
          <div className="section-heading">
            <div><p className="eyebrow">A LITTLE SOMETHING EXTRA</p><h2>Offers & updates</h2></div>
            <p>Find a thoughtful offer for a piece you'll treasure.</p>
          </div>
          {offers.length ? (
            <div className="offer-grid">
              {offers.map((offer) => (
                <article className="offer-card" key={offer.id}>
                  {offer.image && <img src={offer.image} alt="" />}
                  <div><h3>{offer.title}</h3><p>{offer.description}</p></div>
                </article>
              ))}
            </div>
          ) : <div className="offer-placeholder"><span>✳</span><p>Thoughtful pieces. Special little surprises.</p></div>}
          <p className="coupon-hint">Have a coupon? Apply it in your bag at checkout.</p>
        </section>

        <section className="account-section" id="account">
          <div className="section-heading">
            <div><p className="eyebrow">YOUR JIYA ACCOUNT</p><h2>{user ? "Welcome back" : "A little more personal"}</h2></div>
            <p>Sign in to check out, track deliveries, and keep your invoices close.</p>
          </div>
          {!user ? (
            <div className="account-card">
              <div className="account-tabs">
                <button className={authMode === "login" ? "active" : ""} onClick={() => { setAuthMode("login"); setAuthMessage(""); }}>Sign in</button>
                <button className={authMode === "register" ? "active" : ""} onClick={() => { setAuthMode("register"); setAuthMessage(""); }}>Create account</button>
              </div>
              <form onSubmit={handleAuth}>
                {authMode === "register" && (
                  <label>Your name<input required value={authName} onChange={(event) => setAuthName(event.target.value)} autoComplete="name" /></label>
                )}
                <label>Email address<input required type="email" value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} autoComplete="email" /></label>
                <label>Password<input required type="password" minLength="8" value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} autoComplete={authMode === "login" ? "current-password" : "new-password"} /></label>
                {authMessage && <p className="form-message error">{authMessage}</p>}
                <button className="button button-dark" type="submit" disabled={authBusy}>
                  {authBusy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}
                </button>
              </form>
            </div>
          ) : (
            <div className="account-summary">
              <p>Signed in as <strong>{user.email}</strong></p>
              <a className="button button-outline" href="#my-orders">View my orders</a>
              <button className="text-button" onClick={handleLogout}>Sign out</button>
            </div>
          )}
        </section>

        {user && (
          <section className="orders-section" id="my-orders">
            <div className="section-heading">
              <div><p className="eyebrow">YOUR PURCHASES</p><h2>My orders</h2></div>
              <p>Follow your order from our hands to yours.</p>
            </div>
            {orders.length ? orders.map((order) => (
              <article className="order-card" key={order.id}>
                <div className="order-heading">
                  <div><span>Order #{order.id}</span><small>{new Date(order.created_at).toLocaleDateString()}</small></div>
                  <span className={`status-pill status-${order.fulfillment_status}`}>{order.fulfillment_status_label}</span>
                </div>
                <div className="tracking-summary">
                  <strong>{order.carrier_name || "Jiya Silver delivery"}</strong>
                  {order.tracking_number && <span>Tracking: {order.tracking_number}</span>}
                  {order.estimated_delivery && <span>Estimated delivery: {order.estimated_delivery}</span>}
                  {order.tracking_url && <a href={order.tracking_url} target="_blank" rel="noreferrer">Track with carrier ↗</a>}
                </div>
                {order.tracking_updates?.length > 0 && (
                  <ol className="tracking-timeline">
                    {order.tracking_updates.map((update) => (
                      <li key={update.id}><span>{update.status_label}</span><small>{update.details} · {new Date(update.created_at).toLocaleString()}</small></li>
                    ))}
                  </ol>
                )}
                <div className="order-lines">
                  {order.items.map((item) => (
                    <div className="order-line" key={item.id}>
                      <span>{item.product_name} × {item.quantity}</span>
                      <span><Money value={item.line_total} /></span>
                      {item.can_request_return && (
                        <button className="text-button" onClick={() => { setReturnItem({ orderId: order.id, itemId: item.id }); setReturnMessage(""); }}>
                          Request return
                        </button>
                      )}
                      {item.return_status && <span className="return-status">Return: {item.return_status}</span>}
                    </div>
                  ))}
                </div>
                {returnItem?.orderId === order.id && (
                  <div className="return-form">
                    <label>Why are you returning this item?
                      <textarea value={returnReason} onChange={(event) => setReturnReason(event.target.value)} />
                    </label>
                    <button className="button button-dark" disabled={!returnReason.trim()} onClick={() => handleReturn(order.id, returnItem.itemId)}>Submit return request</button>
                    <button className="text-button" onClick={() => setReturnItem(null)}>Cancel</button>
                  </div>
                )}
                {returnMessage && <p className="form-message">{returnMessage}</p>}
                <div className="order-footer">
                  <button className="button button-outline" onClick={() => handleInvoice(order.id)}>Download invoice</button>
                  <strong>Total <Money value={order.total} /></strong>
                </div>
              </article>
            )) : <p className="empty-state">Your orders will appear here once you find something you love.</p>}
          </section>
        )}

        <section className="cart-section" id="bag">
          <div className="section-heading">
            <div><p className="eyebrow">YOUR SELECTION</p><h2>Your bag <span className="bag-count">{cartItems.reduce((count, item) => count + item.quantity, 0)}</span></h2></div>
            <p>Good things are worth taking home.</p>
          </div>
          <div className="cart-card">
            {cartItems.length ? cartItems.map(({ product, quantity }) => (
              <div className="cart-row" key={product.id}>
                <span>{product.name}<small>{product.net_weight_grams} g</small></span>
                <div className="quantity-control">
                  <button onClick={() => updateCart(product.id, -1)} aria-label={`Remove one ${product.name}`}>−</button>
                  <span>{quantity}</span>
                  <button onClick={() => updateCart(product.id, 1)} aria-label={`Add one ${product.name}`}>+</button>
                </div>
                <strong><Money value={product.final_price * quantity} /></strong>
              </div>
            )) : <p className="empty-state">Your bag is waiting for something lovely.</p>}
            <div className="coupon-row">
              <input aria-label="Coupon code" placeholder="Enter coupon code" value={promoCode} onChange={(event) => setPromoCode(event.target.value)} />
              <button className="button button-outline" onClick={handleApplyPromo}>Apply</button>
            </div>
            {promoMessage && <p className="form-message">{promoMessage}</p>}
            <div className="totals">
              <span>Subtotal</span><span><Money value={subtotal} /></span>
              <span>Discount</span><span>− <Money value={discountAmount} /></span>
              <strong>Total</strong><strong><Money value={total} /></strong>
            </div>
            <button className="button button-dark checkout-button" disabled={!cartItems.length || busy} onClick={handleCheckout}>
              {busy ? "Placing your order…" : user ? "Place order" : "Sign in to check out"}
            </button>
            {orderResult && <p className="order-success">Order #{orderResult.order_id} confirmed — total <Money value={orderResult.total} />.</p>}
            <small className="secure-note">Secure checkout · Invoice available in your account</small>
          </div>
        </section>

        <section className="newsletter">
          <p className="eyebrow">A NOTE FROM JIYA</p>
          <h2>Some things are made to stay.</h2>
          <p>Discover considered silver pieces, chosen to become part of your story.</p>
          <a className="button button-light" href="#collection">Find your piece</a>
        </section>
      </main>

      <footer className="site-footer">
        <a className="brand footer-brand" href="#top"><span className="brand-mark">J</span><span><strong>JIYA</strong><small>SILVER JEWELS</small></span></a>
        <span>Thoughtfully made, meant to be kept.</span>
        <span>© {new Date().getFullYear()} Jiya Silver Jewels</span>
      </footer>
    </div>
  );
}

export default App;
