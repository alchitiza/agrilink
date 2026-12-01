import streamlit as st
import sqlite3
import hashlib
import math
from datetime import datetime

# ============ CONFIG ============
st.set_page_config(page_title="AgriLink", page_icon="🌾", layout="wide")

COMMISSION = 0.07       # Platform takes 7% of goods value
FIXED_TRIP = 300        # KES per trip (shared across combined loads)
PER_KM = 45             # KES per km
CLUSTER_KM = 25         # Orders within this radius can share a truck

TOWNS = {
    "Nairobi": (-1.2833, 36.8167), "Kiambu": (-1.1714, 36.8356),
    "Thika": (-1.0333, 37.0693), "Machakos": (-1.5177, 37.2634),
    "Nakuru": (-0.3031, 36.0800), "Naivasha": (-0.7167, 36.4333),
    "Nyeri": (-0.4167, 36.9500), "Eldoret": (0.5143, 35.2698),
    "Kisumu": (-0.0917, 34.7680), "Mombasa": (-4.0435, 39.6682),
}

# ============ DATABASE ============
@st.cache_resource
def get_conn():
    conn = sqlite3.connect("agrilink.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
        role TEXT NOT NULL, name TEXT NOT NULL, town TEXT NOT NULL,
        vehicle TEXT, capacity INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, supplier_id INTEGER NOT NULL,
        name TEXT NOT NULL, category TEXT NOT NULL, price REAL NOT NULL,
        unit TEXT NOT NULL, qty REAL NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL,
        supplier_id INTEGER NOT NULL, transporter_id INTEGER,
        subtotal REAL NOT NULL, delivery_fee REAL NOT NULL,
        platform_fee REAL NOT NULL, total REAL NOT NULL,
        refund REAL DEFAULT 0, status TEXT DEFAULT 'new',
        paid INTEGER DEFAULT 0, payment_method TEXT,
        created_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
        product_name TEXT NOT NULL, qty REAL NOT NULL, price REAL NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cart (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL, qty REAL NOT NULL)""")
    conn.commit()
    c.execute("SELECT COUNT(*) as n FROM users")
    if c.fetchone()["n"] == 0:
        seed_demo()

def seed_demo():
    conn = get_conn(); c = conn.cursor()
    pw = hash_pw("demo123")
    users = [
        ("farm@demo.com", pw, "supplier", "Green Acres Farm", "Kiambu", None, 0),
        ("grains@demo.com", pw, "supplier", "Rift Valley Grains", "Nakuru", None, 0),
        ("hardware@demo.com", pw, "supplier", "BuildRight Hardware", "Thika", None, 0),
        ("kifaru@demo.com", pw, "transporter", "Kifaru Haulage", "Thika", "14t Lorry", 12000),
        ("swift@demo.com", pw, "transporter", "SwiftLink Logistics", "Nairobi", "5t Pickup", 5000),
        ("customer@demo.com", pw, "customer", "Mama Njeri Retail", "Nairobi", None, 0),
        ("admin@demo.com", hash_pw("admin123"), "admin", "Platform Admin", "Nairobi", None, 0),
    ]
    c.executemany("INSERT INTO users (email,password,role,name,town,vehicle,capacity) VALUES (?,?,?,?,?,?,?)", users)
    c.execute("SELECT id, name FROM users WHERE role='supplier'")
    sup = {r["name"]: r["id"] for r in c.fetchall()}
    products = [
        (sup["Green Acres Farm"], "Tomatoes", "Produce", 120, "kg", 800),
        (sup["Green Acres Farm"], "Kale", "Produce", 60, "bunch", 500),
        (sup["Rift Valley Grains"], "Maize (dry)", "Grains", 55, "kg", 15000),
        (sup["Rift Valley Grains"], "Beans", "Grains", 140, "kg", 4000),
        (sup["BuildRight Hardware"], "Cement 50kg", "Hardware", 750, "bag", 600),
        (sup["BuildRight Hardware"], "Iron Sheets", "Hardware", 1150, "piece", 150),
    ]
    c.executemany("INSERT INTO products (supplier_id,name,category,price,unit,qty) VALUES (?,?,?,?,?,?)", products)
    conn.commit()

# ============ HELPERS ============
def distance_km(a, b):
    lat1, lng1 = TOWNS[a]; lat2, lng2 = TOWNS[b]
    R = 6371
    dlat = math.radians(lat2 - lat1); dlng = math.radians(lng2 - lng1)
    h = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlng/2)**2
    return 2 * R * math.asin(math.sqrt(h))

def delivery_fee(km, n=1):
    return round(FIXED_TRIP / n + PER_KM * km)

def current_user():
    c = get_conn().cursor()
    c.execute("SELECT * FROM users WHERE id=?", (st.session_state.user_id,))
    return c.fetchone()

def cart_count(uid):
    c = get_conn().cursor()
    c.execute("SELECT COUNT(*) as n FROM cart WHERE user_id=?", (uid,))
    return c.fetchone()["n"]

# ============ AUTH ============
def login_form():
    with st.form("login_form"):
        st.subheader("Login")
        email = st.text_input("Email")
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", use_container_width=True, type="primary"):
            c = get_conn().cursor()
            c.execute("SELECT * FROM users WHERE email=? AND password=?", (email.lower().strip(), hash_pw(pw)))
            user = c.fetchone()
            if user:
                st.session_state.user_id = user["id"]
                st.rerun()
            else:
                st.error("Invalid email or password")

def register_form():
    with st.form("register_form"):
        st.subheader("Create account")
        role = st.selectbox("I am a", ["customer", "supplier", "transporter"])
        name = st.text_input("Business / full name")
        email = st.text_input("Email")
        pw = st.text_input("Password", type="password")
        town = st.selectbox("Location", list(TOWNS.keys()))
        vehicle, capacity = "", 0
        if role == "transporter":
            vehicle = st.text_input("Vehicle type", "Lorry")
            capacity = st.number_input("Capacity (kg)", 100, 50000, 5000, step=500)
        if st.form_submit_button("Register", use_container_width=True, type="primary"):
            if not (name and email and pw):
                st.error("Please fill in all fields"); return
            conn = get_conn(); c = conn.cursor()
            try:
                c.execute("INSERT INTO users (email,password,role,name,town,vehicle,capacity) VALUES (?,?,?,?,?,?,?)",
                          (email.lower().strip(), hash_pw(pw), role, name, town, vehicle or None, capacity))
                conn.commit()
                c.execute("SELECT id FROM users WHERE email=?", (email.lower().strip(),))
                st.session_state.user_id = c.fetchone()["id"]
                st.rerun()
            except sqlite3.IntegrityError:
                st.error("That email is already registered")

# ============ PAGES ============
def page_marketplace():
    st.title("🌾 Marketplace")
    user = current_user(); conn = get_conn(); c = conn.cursor()
    col1, col2 = st.columns(2)
    q = col1.text_input("🔍 Search products")
    cats = ["All"] + [r["category"] for r in c.execute("SELECT DISTINCT category FROM products").fetchall()]
    cat = col2.selectbox("Category", cats)
    sql = """SELECT p.*, u.name as supplier_name, u.town as supplier_town
             FROM products p JOIN users u ON p.supplier_id = u.id WHERE p.qty > 0"""
    params = []
    if q:
        sql += " AND p.name LIKE ?"; params.append(f"%{q}%")
    if cat != "All":
        sql += " AND p.category = ?"; params.append(cat)
    c.execute(sql, params)
    products = c.fetchall()
    if not products:
        st.info("No products match your search."); return
    for p in products:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1])
            with col1:
                st.subheader(p["name"])
                km = distance_km(user["town"], p["supplier_town"])
                st.caption(f"{p['supplier_name']} · {p['supplier_town']} · {km:.0f} km away")
                st.write(f"**KES {p['price']:,.0f}** per {p['unit']} · {p['qty']:,.0f} available")
            with col2:
                qty = st.number_input("Qty", 1.0, float(p["qty"]), 1.0, key=f"q{p['id']}")
                if st.button("Add to cart", key=f"a{p['id']}", use_container_width=True):
                    c.execute("INSERT INTO cart (user_id,product_id,qty) VALUES (?,?,?)",
                              (user["id"], p["id"], qty))
                    conn.commit()
                    st.toast(f"Added {qty:g} × {p['name']}")
                    st.rerun()

def page_cart():
    st.title("🛒 Cart & Checkout")
    user = current_user(); conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT c.id as cart_id, c.qty, p.* FROM cart c
                 JOIN products p ON c.product_id = p.id WHERE c.user_id=?""", (user["id"],))
    items = c.fetchall()
    if not items:
        st.info("Your cart is empty. Browse the Marketplace to add products."); return
    groups = {}
    for it in items:
        sid = it["supplier_id"]
        if sid not in groups:
            c.execute("SELECT * FROM users WHERE id=?", (sid,))
            groups[sid] = {"supplier": c.fetchone(), "items": [], "subtotal": 0}
        groups[sid]["items"].append(it)
        groups[sid]["subtotal"] += it["price"] * it["qty"]
    grand = 0
    for sid, g in groups.items():
        with st.container(border=True):
            st.subheader(f"🏪 {g['supplier']['name']}")
            st.caption(f"From {g['supplier']['town']}")
            for it in g["items"]:
                col1, col2 = st.columns([4, 1])
                col1.write(f"{it['qty']:g} × {it['name']} @ KES {it['price']:,.0f}/{it['unit']}")
                if col2.button("Remove", key=f"rm{it['cart_id']}"):
                    c.execute("DELETE FROM cart WHERE id=?", (it["cart_id"],))
                    conn.commit(); st.rerun()
            km = distance_km(user["town"], g["supplier"]["town"])
            fee = delivery_fee(km)
            commission = g["subtotal"] * COMMISSION
            total = g["subtotal"] + fee + commission
            grand += total
            st.divider()
            st.write(f"Goods: **KES {g['subtotal']:,.0f}**")
            st.write(f"Delivery (~{km:.0f} km): **KES {fee:,.0f}**")
            st.write(f"Platform fee (7%): **KES {commission:,.0f}**")
            st.write(f"**Group total: KES {total:,.0f}**")
    st.divider()
    st.subheader(f"Grand total: KES {grand:,.0f}")
    method = st.selectbox("Payment method", ["Mobile Money (M-Pesa)", "Card", "Bank Transfer", "Cash on Delivery"])
    if st.button("💳 Pay & Place Order", type="primary", use_container_width=True):
        now = datetime.now().isoformat()
        for sid, g in groups.items():
            km = distance_km(user["town"], g["supplier"]["town"])
            fee = delivery_fee(km)
            commission = g["subtotal"] * COMMISSION
            total = g["subtotal"] + fee + commission
            paid = 0 if method == "Cash on Delivery" else 1
            c.execute("SELECT * FROM users WHERE role='transporter'")
            ts = c.fetchall()
            tid = min(ts, key=lambda t: distance_km(t["town"], g["supplier"]["town"]))["id"] if ts else None
            c.execute("""INSERT INTO orders (customer_id,supplier_id,transporter_id,subtotal,
                         delivery_fee,platform_fee,total,paid,payment_method,created_at)
                         VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (user["id"], sid, tid, g["subtotal"], fee, commission, total, paid, method, now))
            oid = c.lastrowid
            for it in g["items"]:
                c.execute("INSERT INTO order_items (order_id,product_name,qty,price) VALUES (?,?,?,?)",
                          (oid, it["name"], it["qty"], it["price"]))
                c.execute("UPDATE products SET qty = qty - ? WHERE id=?", (it["qty"], it["id"]))
        c.execute("DELETE FROM cart WHERE user_id=?", (user["id"],))
        conn.commit()
        st.success("Order placed! 🎉"); st.balloons(); st.rerun()

def page_my_orders():
    st.title("📦 My Orders")
    user = current_user(); c = get_conn().cursor()
    c.execute("""SELECT o.*, s.name as supplier_name, t.name as transporter_name
                 FROM orders o JOIN users s ON o.supplier_id = s.id
                 LEFT JOIN users t ON o.transporter_id = t.id
                 WHERE o.customer_id=? ORDER BY o.id DESC""", (user["id"],))
    orders = c.fetchall()
    if not orders:
        st.info("You have no orders yet."); return
    icons = {"new": "🟡", "ready": "🔵", "in_transit": "🟣", "delivered": "🟢"}
    for o in orders:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1])
            col1.subheader(f"Order #{o['id']}")
            col1.caption(f"From {o['supplier_name']}")
            col2.write(f"{icons.get(o['status'], '⚪')} **{o['status'].replace('_', ' ').title()}**")
            c.execute("SELECT * FROM order_items WHERE order_id=?", (o["id"],))
            for it in c.fetchall():
                st.write(f"• {it['qty']:g} × {it['product_name']}")
            st.divider()
            a, b, cc = st.columns(3)
            a.metric("Goods", f"KES {o['subtotal']:,.0f}")
            b.metric("Delivery", f"KES {o['delivery_fee']:,.0f}")
            cc.metric("Total", f"KES {o['total']:,.0f}")
            if o["refund"] > 0:
                st.success(f"💰 Shared-load refund: KES {o['refund']:,.0f}")
            if o["transporter_name"]:
                st.caption(f"🚚 Transporter: {o['transporter_name']}")
            if not o["paid"]:
                if st.button(f"💳 Pay KES {o['total']:,.0f}", key=f"pay{o['id']}"):
                    conn = get_conn()
                    conn.execute("UPDATE orders SET paid=1 WHERE id=?", (o["id"],)); conn.commit()
                    st.success("Payment simulated!"); st.rerun()

def page_supplier():
    st.title("📊 My Products")
    user = current_user(); conn = get_conn(); c = conn.cursor()
    with st.expander("➕ Add new product"):
        with st.form("add_prod"):
            col1, col2 = st.columns(2)
            name = col1.text_input("Product name")
            cat = col2.selectbox("Category", ["Produce", "Grains", "Hardware", "Fertilizer", "Other"])
            price = col1.number_input("Price (KES)", 1.0, 100000.0, 100.0)
            unit = col2.text_input("Unit", "kg")
            qty = st.number_input("Quantity available", 0.0, 1000000.0, 100.0)
            if st.form_submit_button("Add product"):
                c.execute("INSERT INTO products (supplier_id,name,category,price,unit,qty) VALUES (?,?,?,?,?,?)",
                          (user["id"], name, cat, price, unit, qty))
                conn.commit(); st.success("Product added!"); st.rerun()
    c.execute("SELECT * FROM products WHERE supplier_id=? ORDER BY id DESC", (user["id"],))
    products = c.fetchall()
    st.subheader(f"My catalogue ({len(products)} products)")
    if not products:
        st.info("No products yet. Add one above."); return
    for p in products:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1])
            col1.write(f"**{p['name']}** — KES {p['price']:,.0f}/{p['unit']}")
            col1.caption(f"{p['qty']:,.0f} in stock · {p['category']}")
            if col2.button("🗑️ Delete", key=f"d{p['id']}"):
                c.execute("DELETE FROM products WHERE id=?", (p["id"],))
                conn.commit(); st.rerun()

def page_supplier_orders():
    st.title("📥 Incoming Orders")
    user = current_user(); conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT o.*, u.name as customer_name FROM orders o
                 JOIN users u ON o.customer_id = u.id
                 WHERE o.supplier_id=? ORDER BY o.id DESC""", (user["id"],))
    orders = c.fetchall()
    if not orders:
        st.info("No incoming orders yet."); return
    for o in orders:
        with st.container(border=True):
            st.subheader(f"Order #{o['id']} → {o['customer_name']}")
            st.write(f"Status: **{o['status'].replace('_', ' ').title()}** · Total: KES {o['total']:,.0f}")
            c.execute("SELECT * FROM order_items WHERE order_id=?", (o["id"],))
            for it in c.fetchall():
                st.write(f"• {it['qty']:g} × {it['product_name']}")
            if o["status"] == "new":
                if st.button("✅ Mark Ready for Pickup", key=f"r{o['id']}", type="primary"):
                    c.execute("UPDATE orders SET status='ready' WHERE id=?", (o["id"],))
                    conn.commit(); st.rerun()

def page_transporter():
    st.title("🚚 Load Board")
    user = current_user(); conn = get_conn(); c = conn.cursor()
    tab1, tab2 = st.tabs(["Available Loads", "My Deliveries"])
    with tab1:
        c.execute("""SELECT o.*, s.name as supplier_name, s.town as supplier_town,
                     cu.name as customer_name, cu.town as customer_town
                     FROM orders o JOIN users s ON o.supplier_id = s.id
                     JOIN users cu ON o.customer_id = cu.id
                     WHERE o.status='ready' ORDER BY o.id DESC""")
        ready = c.fetchall()
        if not ready:
            st.info("No loads available right now.")
        else:
            clusters = {}
            for o in ready:
                clusters.setdefault(o["supplier_town"], []).append(o)
            visited, groups = set(), []
            for town in clusters:
                if town in visited: continue
                grp = list(clusters[town]); visited.add(town)
                for other in clusters:
                    if other not in visited and distance_km(town, other) <= CLUSTER_KM:
                        grp.extend(clusters[other]); visited.add(other)
                groups.append(grp)
            for grp in groups:
                with st.container(border=True):
                    if len(grp) > 1:
                        st.subheader(f"🔗 {len(grp)} orders — combine into one trip!")
                    else:
                        st.subheader(f"Load from {grp[0]['supplier_town']}")
                    total_fee = sum(o["delivery_fee"] for o in grp)
                    for o in grp:
                        km = distance_km(o["supplier_town"], o["customer_town"])
                        st.write(f"• #{o['id']}: {o['supplier_town']} → {o['customer_town']} ({km:.0f} km) — KES {o['delivery_fee']:,.0f}")
                    st.caption(f"Potential earnings: KES {total_fee * (1 - COMMISSION):,.0f}")
                    if len(grp) > 1:
                        savings = sum(max(0, o["delivery_fee"] - delivery_fee(distance_km(o["supplier_town"], o["customer_town"]), len(grp))) for o in grp)
                        st.success(f"💰 Consolidation saves customers KES {savings:,.0f}")
                    if st.button(f"✅ Accept {len(grp)} order(s)", key=f"acc{grp[0]['id']}", type="primary"):
                        n = len(grp)
                        for o in grp:
                            km = distance_km(o["supplier_town"], o["customer_town"])
                            new_fee = delivery_fee(km, n)
                            refund = max(0, o["delivery_fee"] - new_fee)
                            new_total = o["subtotal"] + new_fee + o["platform_fee"]
                            c.execute("""UPDATE orders SET transporter_id=?, status='in_transit',
                                         delivery_fee=?, refund=?, total=? WHERE id=?""",
                                      (user["id"], new_fee, refund, new_total, o["id"]))
                        conn.commit()
                        st.success(f"Trip accepted! {n} order(s) in transit."); st.rerun()
    with tab2:
        c.execute("""SELECT o.*, s.town as supplier_town, cu.name as customer_name,
                     cu.town as customer_town FROM orders o
                     JOIN users s ON o.supplier_id = s.id
                     JOIN users cu ON o.customer_id = cu.id
                     WHERE o.transporter_id=? AND o.status='in_transit'""", (user["id"],))
        active = c.fetchall()
        if not active:
            st.info("No active deliveries.")
        else:
            for o in active:
                with st.container(border=True):
                    st.subheader(f"Order #{o['id']}")
                    st.caption(f"{o['supplier_town']} → {o['customer_town']} · {o['customer_name']}")
                    if st.button("📦 Mark Delivered", key=f"dlv{o['id']}", type="primary"):
                        c.execute("UPDATE orders SET status='delivered' WHERE id=?", (o["id"],))
                        conn.commit(); st.success("Delivered!"); st.rerun()

def page_admin():
    st.title("🛠️ Admin Dashboard")
    c = get_conn().cursor()
    c.execute("SELECT COUNT(*) as n FROM orders"); orders = c.fetchone()["n"]
    c.execute("SELECT COALESCE(SUM(subtotal),0) as v FROM orders"); gmv = c.fetchone()["v"]
    c.execute("SELECT COALESCE(SUM(platform_fee),0) as v FROM orders"); rev = c.fetchone()["v"]
    c.execute("SELECT COALESCE(SUM(delivery_fee),0) as v FROM orders"); dlv = c.fetchone()["v"]
    a, b, cc, d = st.columns(4)
    a.metric("Orders", orders); b.metric("GMV", f"KES {gmv:,.0f}")
    cc.metric("Platform revenue", f"KES {rev:,.0f}"); d.metric("Delivery value", f"KES {dlv:,.0f}")
    st.divider(); st.subheader("All Orders")
    c.execute("""SELECT o.*, cu.name as customer_name, s.name as supplier_name
                 FROM orders o JOIN users cu ON o.customer_id = cu.id
                 JOIN users s ON o.supplier_id = s.id ORDER BY o.id DESC""")
    for o in c.fetchall():
        with st.container(border=True):
            st.write(f"**#{o['id']}** · {o['customer_name']} ← {o['supplier_name']}")
            st.caption(f"Status: {o['status']} · Total: KES {o['total']:,.0f}")
    st.divider(); st.subheader("Users")
    c.execute("SELECT role, COUNT(*) as n FROM users GROUP BY role")
    for r in c.fetchall():
        st.write(f"• {r['role'].title()}s: {r['n']}")

# ============ MAIN ============
init_db()

if "user_id" not in st.session_state:
    st.session_state.user_id = None

if st.session_state.user_id is None:
    st.title("🌾 AgriLink")
    st.caption("Connecting farmers, suppliers, transporters and customers")
    col1, col2 = st.columns(2)
    with col1: login_form()
    with col2: register_form()
    st.divider()
    st.info("""**Demo logins** (all password `demo123` unless noted):
- **customer@demo.com** — Customer
- **farm@demo.com** — Supplier
- **kifaru@demo.com** — Transporter
- **admin@demo.com** — Admin (password `admin123`)""")
else:
    user = current_user()
    with st.sidebar:
        st.title("🌾 AgriLink")
        st.write(f"👤 **{user['name']}**")
        st.caption(f"{user['role'].title()} · {user['town']}")
        st.divider()
        if user["role"] == "customer":
            page = st.radio("Menu", ["Marketplace", "Cart", "My Orders"], label_visibility="collapsed")
            n = cart_count(user["id"])
            if n: st.info(f"🛒 {n} item(s) in cart")
        elif user["role"] == "supplier":
            page = st.radio("Menu", ["My Products", "Incoming Orders"], label_visibility="collapsed")
        elif user["role"] == "transporter":
            page = "Load Board"
        else:
            page = "Dashboard"
        st.divider()
        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.clear(); st.rerun()
    if user["role"] == "customer":
        if page == "Marketplace": page_marketplace()
        elif page == "Cart": page_cart()
        elif page == "My Orders": page_my_orders()
    elif user["role"] == "supplier":
        if page == "My Products": page_supplier()
        else: page_supplier_orders()
    elif user["role"] == "transporter": page_transporter()
    elif user["role"] == "admin": page_admin()
