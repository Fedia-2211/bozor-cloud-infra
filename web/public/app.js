// Bozor storefront (release v1). Plain JS, no build step.
// Talks only to /api/auth/* and /api/catalog/* on the same origin.
"use strict";

const view = document.getElementById("view");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (p) => `${(p.amount_cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2 })} ${esc(p.currency)}`;

// --- session (token in localStorage; fine for this project, see RELEASE notes) ---
const session = {
  get() { try { return JSON.parse(localStorage.getItem("bozor.session")); } catch { return null; } },
  set(s) { localStorage.setItem("bozor.session", JSON.stringify(s)); },
  clear() { localStorage.removeItem("bozor.session"); },
};

async function api(path, opts = {}) {
  const s = session.get();
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (s?.token) headers.Authorization = `Bearer ${s.token}`;
  const res = await fetch(path, { ...opts, headers });
  let body = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (res.status === 401 && s) { session.clear(); renderNav(); }
  if (!res.ok) throw new Error(body?.detail ? (typeof body.detail === "string" ? body.detail : "invalid input") : `${res.status} ${res.statusText}`);
  return body;
}

function renderNav() {
  const s = session.get();
  document.getElementById("nav").innerHTML = s
    ? `<span class="muted">${esc(s.user.email)}</span>
       ${s.user.role === "admin" ? '<a href="#/admin">Admin</a>' : ""}
       <a href="#/cart">Cart</a>
       <a href="#" id="logout">Log out</a>`
    : `<a href="#/cart">Cart</a><a href="#/login">Log in</a><a class="btn" href="#/register">Sign up</a>`;
  const out = document.getElementById("logout");
  if (out) out.onclick = (e) => { e.preventDefault(); session.clear(); renderNav(); location.hash = "#/"; };
}

const productCard = (p) => `
  <a class="card" href="#/product/${p.id}">
    <img src="${esc(p.image_url || "/placeholder.svg")}" alt="" loading="lazy">
    <div class="body">
      <h3>${esc(p.name)}</h3>
      <span class="price">${money(p.price)}</span>
      ${p.in_stock ? `<span class="muted">${p.stock} in stock</span>` : '<span class="out">Out of stock</span>'}
    </div>
  </a>`;

async function catalogPage(params) {
  const q = params.get("q") || "", category = params.get("category") || "", page = +(params.get("page") || 1);
  document.getElementById("q").value = q;
  const [cats, data] = await Promise.all([
    api("/api/catalog/categories"),
    api(`/api/catalog/products?${new URLSearchParams({ ...(q && { q }), ...(category && { category }), page })}`),
  ]);
  const link = (over) => "#/?" + new URLSearchParams({ ...(q && { q }), ...(category && { category }), ...over });
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  view.innerHTML = `
    <div class="cats">
      <a href="#/?${q ? "q=" + encodeURIComponent(q) : ""}" class="${category ? "" : "on"}">All</a>
      ${cats.map((c) => `<a href="${link({ category: c.slug, page: 1 })}" class="${c.slug === category ? "on" : ""}">${esc(c.name)} (${c.products})</a>`).join("")}
    </div>
    ${q ? `<p class="muted">${data.total} result(s) for "${esc(q)}"</p>` : ""}
    <div class="grid">${data.items.map(productCard).join("") || "<p>No products found.</p>"}</div>
    <div class="pager">
      ${page > 1 ? `<a href="${link({ page: page - 1 })}">&larr; Previous</a>` : ""}
      <span class="muted">Page ${page} of ${pages}</span>
      ${page < pages ? `<a href="${link({ page: page + 1 })}">Next &rarr;</a>` : ""}
    </div>`;
}

async function productPage(id) {
  const p = await api(`/api/catalog/products/${encodeURIComponent(id)}`);
  view.innerHTML = `
    <p><a href="#/">&larr; Back to products</a></p>
    <div class="detail">
      <img src="${esc(p.image_url || "/placeholder.svg")}" alt="">
      <div>
        <p class="muted">${esc(p.category?.name || "")} &middot; SKU ${esc(p.sku)}</p>
        <h1>${esc(p.name)}</h1>
        <p class="price">${money(p.price)}</p>
        <p>${esc(p.description)}</p>
        <p>${p.in_stock ? `${p.stock} in stock` : '<span class="out">Out of stock</span>'}</p>
        <button disabled title="Cart and checkout arrive in release v2">Add to cart (coming in v2)</button>
      </div>
    </div>`;
}

function authPage(mode) {
  const isLogin = mode === "login";
  view.innerHTML = `
    <form class="box" id="authform">
      <h2>${isLogin ? "Log in" : "Create an account"}</h2>
      <div id="authmsg"></div>
      <input name="email" type="email" placeholder="Email" required autocomplete="email">
      <input name="password" type="password" placeholder="Password (8+ characters)" required minlength="8"
             autocomplete="${isLogin ? "current-password" : "new-password"}">
      <button>${isLogin ? "Log in" : "Sign up"}</button>
      <span class="muted">${isLogin ? 'No account? <a href="#/register">Sign up</a>' : 'Have an account? <a href="#/login">Log in</a>'}</span>
    </form>`;
  document.getElementById("authform").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target), creds = { email: f.get("email"), password: f.get("password") };
    const msg = document.getElementById("authmsg");
    try {
      if (!isLogin) await api("/api/auth/register", { method: "POST", body: JSON.stringify(creds) });
      const r = await api("/api/auth/login", { method: "POST", body: JSON.stringify(creds) });
      session.set({ token: r.access_token, user: r.user });
      renderNav();
      location.hash = "#/";
    } catch (err) {
      msg.innerHTML = `<div class="msg">${esc(err.message)}</div>`;
    }
  };
}

async function adminPage() {
  const s = session.get();
  if (s?.user.role !== "admin") { view.innerHTML = '<p class="msg">Admins only. <a href="#/login">Log in</a></p>'; return; }
  const [cats, data] = await Promise.all([api("/api/catalog/categories"), api("/api/catalog/products?page_size=60")]);
  view.innerHTML = `
    <h2>Products</h2><div id="adminmsg"></div>
    <table><thead><tr><th>SKU</th><th>Name</th><th>Price (dirams)</th><th>Stock</th><th></th></tr></thead><tbody>
    ${data.items.map((p) => `<tr data-id="${p.id}"><td>${esc(p.sku)}</td><td>${esc(p.name)}</td>
      <td><input name="price_cents" type="number" min="0" value="${p.price.amount_cents}"></td>
      <td><input name="stock" type="number" min="0" value="${p.stock}"></td>
      <td><button class="save">Save</button></td></tr>`).join("")}
    </tbody></table>
    <h2>Add a product</h2>
    <form class="box wide" id="newprod">
      <input name="sku" placeholder="SKU, e.g. EL-100" required>
      <input name="name" placeholder="Name" required>
      <input name="description" placeholder="Description">
      <input name="price_cents" type="number" min="0" placeholder="Price in dirams (cents)" required>
      <input name="stock" type="number" min="0" placeholder="Stock" value="0">
      <select name="category">${cats.map((c) => `<option value="${esc(c.slug)}">${esc(c.name)}</option>`).join("")}</select>
      <button>Add product</button>
    </form>`;
  const say = (t, ok) => (document.getElementById("adminmsg").innerHTML = `<div class="msg ${ok ? "ok" : ""}">${esc(t)}</div>`);
  view.querySelectorAll("button.save").forEach((b) => (b.onclick = async () => {
    const tr = b.closest("tr");
    try {
      await api(`/api/catalog/products/${tr.dataset.id}`, { method: "PATCH", body: JSON.stringify({
        price_cents: +tr.querySelector("[name=price_cents]").value, stock: +tr.querySelector("[name=stock]").value }) });
      say("Saved.", true);
    } catch (err) { say(err.message); }
  }));
  document.getElementById("newprod").onsubmit = async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    f.price_cents = +f.price_cents; f.stock = +f.stock;
    try { await api("/api/catalog/products", { method: "POST", body: JSON.stringify(f) }); adminPage(); }
    catch (err) { say(err.message); }
  };
}

async function route() {
  const [path, query] = (location.hash.slice(1) || "/").split("?");
  const params = new URLSearchParams(query || "");
  view.innerHTML = '<p class="muted">Loading...</p>';
  try {
    if (path === "/" || path === "") await catalogPage(params);
    else if (path.startsWith("/product/")) await productPage(path.split("/")[2]);
    else if (path === "/login") authPage("login");
    else if (path === "/register") authPage("register");
    else if (path === "/admin") await adminPage();
    else if (path === "/cart") view.innerHTML = '<p class="muted">The cart and checkout arrive in release v2.</p>';
    else view.innerHTML = "<p>Page not found.</p>";
  } catch (err) {
    view.innerHTML = `<div class="msg">Something went wrong: ${esc(err.message)}. Please try again.</div>`;
  }
}

document.getElementById("search").onsubmit = (e) => {
  e.preventDefault();
  const q = document.getElementById("q").value.trim();
  location.hash = q ? `#/?q=${encodeURIComponent(q)}` : "#/";
};
window.addEventListener("hashchange", route);
renderNav();
route();
api("/api/catalog/version").then((v) => (document.getElementById("version").textContent =
  `Bozor · catalog-api ${v.version} (${String(v.commit).slice(0, 7)})`)).catch(() => {});
