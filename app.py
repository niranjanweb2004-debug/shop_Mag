# app.py
import os
from datetime import datetime, timedelta
from io import BytesIO

from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

# ----------------- Flask App -----------------
app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///shop.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ----------------- Models -----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True)
    password = db.Column(db.String(200))
    subscription_expiry = db.Column(db.DateTime)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    price = db.Column(db.Float)
    stock = db.Column(db.Integer)

class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sale_datetime = db.Column(db.DateTime, default=datetime.now)
    total_price = db.Column(db.Float)

class SaleItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer)
    product_name = db.Column(db.String(100))
    quantity_sold = db.Column(db.Integer)
    unit_price = db.Column(db.Float)
    line_total = db.Column(db.Float)

# ----------------- Utils -----------------
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please login first", "danger")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def subscription_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = User.query.get(session['user_id'])
        if user.subscription_expiry < datetime.now():
            flash("Subscription expired! Please renew.", "danger")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# ----------------- Routes -----------------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        username = request.form['username']
        password = generate_password_hash(request.form['password'])
        if User.query.filter_by(username=username).first():
            flash("Username already exists", "danger")
        else:
            user = User(username=username, password=password, subscription_expiry=datetime.now()+timedelta(days=7))
            db.session.add(user)
            db.session.commit()
            flash("Registered! Free 7-day subscription activated.", "success")
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password,password):
            session['user_id'] = user.id
            flash("Logged in successfully!", "success")
            return redirect(url_for('dashboard'))
        else:
            flash("Invalid credentials", "danger")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    flash("Logged out", "success")
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    total_revenue = sum([s.total_price for s in Sale.query.all()])
    total_products = Product.query.count()
    return render_template('dashboard.html', revenue=total_revenue, products=total_products)

# ----------------- Products -----------------
@app.route('/products')
@login_required
def products():
    products = Product.query.all()
    return render_template('products.html', products=products)

@app.route('/add_product', methods=['POST'])
@login_required
def add_product():
    name = request.form['name']
    price = float(request.form['price'])
    stock = int(request.form['stock'])
    p = Product(name=name, price=price, stock=stock)
    db.session.add(p)
    db.session.commit()
    flash("Product added", "success")
    return redirect(url_for('products'))

@app.route('/delete_product/<int:id>')
@login_required
def delete_product(id):
    p = Product.query.get(id)
    db.session.delete(p)
    db.session.commit()
    flash("Deleted", "success")
    return redirect(url_for('products'))

# ----------------- Sales / Billing -----------------
@app.route('/sales', methods=['GET','POST'])
@login_required
@subscription_required
def sales():
    products = Product.query.all()
    if request.method=='POST':
        items = request.form.getlist('items')
        quantities = request.form.getlist('quantities')
        sale = Sale(total_price=0)
        db.session.add(sale)
        db.session.commit()
        total_price = 0
        for idx, pid in enumerate(items):
            prod = Product.query.get(int(pid))
            qty = int(quantities[idx])
            line_total = prod.price*qty
            total_price += line_total
            si = SaleItem(sale_id=sale.id, product_name=prod.name, quantity_sold=qty, unit_price=prod.price, line_total=line_total)
            db.session.add(si)
            prod.stock -= qty
        sale.total_price = total_price
        db.session.commit()
        flash("Sale recorded!", "success")
        return redirect(url_for('sales'))
    sales = Sale.query.all()
    return render_template('sales.html', products=products, sales=sales)

@app.route('/invoice_pdf/<int:sale_id>')
@login_required
@subscription_required
def invoice_pdf(sale_id):
    sale = Sale.query.get_or_404(sale_id)
    items = SaleItem.query.filter_by(sale_id=sale_id).all()
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 50
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, f"Invoice: {sale.id}")
    y -= 30
    c.setFont("Helvetica", 12)
    c.drawString(50, y, f"Date: {sale.sale_datetime}")
    y -= 30
    c.drawString(50, y, "Items:")
    y -= 20
    for it in items:
        line = f"{it.product_name} - {it.quantity_sold} x ₹{it.unit_price} = ₹{it.line_total}"
        c.drawString(60, y, line)
        y -= 20
        if y < 50:
            c.showPage()
            y = height - 50
    y -= 10
    c.drawString(50, y, f"Total: ₹{sale.total_price}")
    c.save()
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"invoice_{sale.id}.pdf", mimetype='application/pdf')

# ----------------- Auto-create DB & Templates -----------------
def create_templates():
    if not os.path.exists('templates'):
        os.makedirs('templates')
    pages = {
        'index.html': """<!doctype html>
<html>
<head><title>Shop Manager</title></head>
<body>
<h1>Welcome to Shop Manager</h1>
<p>Improve your business with our system</p>
<a href="/register">Register</a> | <a href="/login">Login</a>
</body></html>""",
        'register.html': """<!doctype html>
<h2>Register</h2>
<form method="post">
Username: <input name="username"><br>
Password: <input type="password" name="password"><br>
<input type="submit" value="Register">
</form>
<a href="/login">Login</a>""",
        'login.html': """<!doctype html>
<h2>Login</h2>
<form method="post">
Username: <input name="username"><br>
Password: <input type="password" name="password"><br>
<input type="submit" value="Login">
</form>
<a href="/register">Register</a>""",
        'dashboard.html': """<!doctype html>
<h2>Dashboard</h2>
<p>Total Revenue: ₹{{ revenue }}</p>
<p>Total Products: {{ products }}</p>
<a href="/products">Products</a> | <a href="/sales">Sales</a> | <a href="/logout">Logout</a>""",
        'products.html': """<!doctype html>
<h2>Products</h2>
<form method="post" action="/add_product">
Name: <input name="name">
Price: <input name="price">
Stock: <input name="stock">
<input type="submit" value="Add">
</form>
<ul>
{% for p in products %}
<li>{{ p.name }} - ₹{{ p.price }} - Stock: {{ p.stock }} 
<a href="/delete_product/{{ p.id }}">Delete</a></li>
{% endfor %}
</ul>
<a href="/dashboard">Dashboard</a>""",
        'sales.html': """<!doctype html>
<h2>Sales / Billing</h2>
<form method="post">
{% for p in products %}
<input type="checkbox" name="items" value="{{ p.id }}"> {{ p.name }} (₹{{ p.price }}) 
Quantity: <input type="number" name="quantities" value="1"><br>
{% endfor %}
<input type="submit" value="Record Sale">
</form>
<h3>Previous Sales</h3>
<ul>
{% for s in sales %}
<li>Sale ID: {{ s.id }}, Total: ₹{{ s.total_price }} 
<a href="/invoice_pdf/{{ s.id }}">Download Invoice</a></li>
{% endfor %}
</ul>
<a href="/dashboard">Dashboard</a>"""
    }
    for fname, content in pages.items():
        with open(os.path.join('templates', fname), 'w', encoding='utf-8') as f:
            f.write(content)



if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        create_templates()
    app.run(debug=True)
