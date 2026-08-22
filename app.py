import csv
from datetime import datetime
import io
import json
import sqlite3
from flask import Flask, make_response, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from flask import Flask, make_response, redirect, render_template, request, session, send_file
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
import io
import numpy as np
from sklearn.linear_model import LinearRegression

app = Flask(__name__)
app.secret_key = "super_secret_expense_tracker_key"


def get_db_connection():
  conn = sqlite3.connect("expenses.db")
  conn.row_factory = sqlite3.Row
  return conn


def init_db():
  conn = get_db_connection()
  # Users table
  conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)
  # Expenses table (user_id ke sath)
  conn.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            description TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            date TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)
  # Settings table (user_id ke sath)
  conn.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            user_id INTEGER PRIMARY KEY,
            budget REAL NOT NULL
        )
    """)
  conn.commit()
  conn.close()


@app.route("/signup", methods=["GET", "POST"])
def signup():
  if request.method == "POST":
    username = request.form["username"]
    password = generate_password_hash(request.form["password"])
    conn = get_db_connection()
    try:
      conn.execute(
          "INSERT INTO users (username, password) VALUES (?, ?)",
          (username, password),
      )
      conn.commit()
      user = conn.execute(
          "SELECT id FROM users WHERE username = ?", (username,)
      ).fetchone()
      conn.execute(
          "INSERT INTO settings (user_id, budget) VALUES (?, 5000)",
          (user["id"],),
      )
      conn.commit()
      conn.close()
      return redirect("/login")
    except sqlite3.IntegrityError:
      conn.close()
      return render_template(
          "auth.html",
          mode="signup",
          error="Username already exists! Choose another.",
      )
  return render_template("auth.html", mode="signup")


@app.route("/login", methods=["GET", "POST"])
def login():
  if request.method == "POST":
    username = request.form["username"]
    password = request.form["password"]
    conn = get_db_connection()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    conn.close()

    if user and check_password_hash(user["password"], password):
      session["user_id"] = user["id"]
      session["username"] = user["username"]
      return redirect("/")
    else:
      return render_template(
          "auth.html", mode="login", error="Invalid Username or Password"
      )
  return render_template("auth.html", mode="login")


@app.route("/logout")
def logout():
  session.clear()
  return redirect("/login")


@app.route("/", methods=["GET", "POST"])
def home():
  if "user_id" not in session:
    return redirect("/login")

  user_id = session["user_id"]
  conn = get_db_connection()

  if request.method == "POST":
    description = request.form["description"]
    amount = float(request.form["amount"])
    category = request.form["category"]
    date = request.form["date"]

    conn.execute(
        "INSERT INTO expenses (user_id, description, amount, category, date)"
        " VALUES (?, ?, ?, ?, ?)",
        (user_id, description, amount, category, date),
    )
    conn.commit()
    conn.close()
    return redirect("/")

  expenses = conn.execute(
      "SELECT * FROM expenses WHERE user_id = ? ORDER BY id DESC", (user_id,)
  ).fetchall()

  today_str = datetime.now().strftime("%Y-%m-%d")
  month_str = datetime.now().strftime("%Y-%m")

  total_expense = (
      conn.execute(
          "SELECT SUM(amount) FROM expenses WHERE user_id = ?", (user_id,)
      ).fetchone()[0]
      or 0
  )
  today_expense = (
      conn.execute(
          "SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date = ?",
          (user_id, today_str),
      ).fetchone()[0]
      or 0
  )
  month_expense = (
      conn.execute(
          "SELECT SUM(amount) FROM expenses WHERE user_id = ? AND"
          " strftime('%Y-%m', date) = ?",
          (user_id, month_str),
      ).fetchone()[0]
      or 0
  )

  budget_row = conn.execute(
      "SELECT budget FROM settings WHERE user_id = ?", (user_id,)
  ).fetchone()
  budget = budget_row[0] if budget_row else 5000

  highest_expense_row = conn.execute(
      "SELECT description, amount FROM expenses WHERE user_id = ? ORDER BY"
      " amount DESC LIMIT 1",
      (user_id,),
  ).fetchone()
  top_category_row = conn.execute(
      """
        SELECT category, SUM(amount) as cat_total 
        FROM expenses 
        WHERE user_id = ? 
        GROUP BY category 
        ORDER BY cat_total DESC 
        LIMIT 1
    """,
      (user_id,),
  ).fetchone()

  cat_data = conn.execute(
      "SELECT category, SUM(amount) FROM expenses WHERE user_id = ? GROUP BY"
      " category",
      (user_id,),
  ).fetchall()
  chart_labels = [row[0] for row in cat_data]
  chart_values = [row[1] for row in cat_data]

  trend_data = conn.execute(
      """
        SELECT strftime('%Y-%m', date) as mth, SUM(amount) 
        FROM expenses 
        WHERE user_id = ? 
        GROUP BY mth 
        ORDER BY mth ASC
    """,
      (user_id,),
  ).fetchall()
  trend_labels = [row[0] for row in trend_data]
  trend_values = [row[1] for row in trend_data]

  conn.close()

  return render_template(
      "index.html",
      username=session["username"],
      expenses=expenses,
      total=total_expense,
      today=today_expense,
      month=month_expense,
      budget=budget,
      highest_expense=highest_expense_row,
      top_category=top_category_row,
      chart_labels=json.dumps(chart_labels),
      chart_values=json.dumps(chart_values),
      trend_labels=json.dumps(trend_labels),
      trend_values=json.dumps(trend_values),
  )


@app.route("/edit/<int:id>", methods=["GET", "POST"])
def edit_expense(id):
  if "user_id" not in session:
    return redirect("/login")
  user_id = session["user_id"]
  conn = get_db_connection()

  if request.method == "POST":
    description = request.form["description"]
    amount = float(request.form["amount"])
    category = request.form["category"]
    date = request.form["date"]

    conn.execute(
        """
            UPDATE expenses 
            SET description = ?, amount = ?, category = ?, date = ? 
            WHERE id = ? AND user_id = ?
        """,
        (description, amount, category, date, id, user_id),
    )
    conn.commit()
    conn.close()
    return redirect("/")

  expense = conn.execute(
      "SELECT * FROM expenses WHERE id = ? AND user_id = ?", (id, user_id)
  ).fetchone()
  conn.close()
  return render_template("edit.html", expense=expense)


@app.route("/set-budget", methods=["POST"])
def set_budget():
  if "user_id" not in session:
    return redirect("/login")
  budget = float(request.form["budget"])
  user_id = session["user_id"]
  conn = get_db_connection()
  conn.execute(
      "INSERT OR REPLACE INTO settings (user_id, budget) VALUES (?, ?)",
      (user_id, budget),
  )
  conn.commit()
  conn.close()
  return redirect("/")


@app.route("/delete/<int:id>")
def delete_expense(id):
  if "user_id" not in session:
    return redirect("/login")
  conn = get_db_connection()
  conn.execute(
      "DELETE FROM expenses WHERE id = ? AND user_id = ?",
      (id, session["user_id"]),
  )
  conn.commit()
  conn.close()
  return redirect("/")


@app.route("/export-csv")
def export_csv():
  if "user_id" not in session:
    return redirect("/login")
  conn = get_db_connection()
  expenses = conn.execute(
      "SELECT description, amount, category, date FROM expenses WHERE user_id ="
      " ? ORDER BY id DESC",
      (session["user_id"],),
  ).fetchall()
  conn.close()

  output = io.StringIO()
  writer = csv.writer(output)
  writer.writerow(["Description", "Amount (INR)", "Category", "Date"])

  for row in expenses:
    writer.writerow([row["description"], row["amount"], row["category"], row["date"]])

  response = make_response(output.getvalue())
  response.headers["Content-Disposition"] = "attachment; filename=expenses.csv"
  response.headers["Content-type"] = "text/csv"
  return response

@app.route("/export-pdf")
def export_pdf():
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]
    conn = get_db_connection()
    expenses = conn.execute(
        "SELECT description, amount, category, date FROM expenses WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()

    budget_row = conn.execute(
        "SELECT budget FROM settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    budget = budget_row[0] if budget_row else 5000
    conn.close()

    # Create PDF in memory
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    # PDF Header
    p.drawString(50, height - 50, "Smart Expense Tracker - Monthly Report")
    p.drawString(50, height - 70, f"Generated for User: {session['username']}")
    p.drawString(50, height - 90, f"Monthly Budget: INR {budget}")
    p.drawString(50, height - 110, "-" * 60)

    # Table Headers
    y = height - 140
    p.drawString(50, y, "Date")
    p.drawString(150, y, "Description")
    p.drawString(350, y, "Category")
    p.drawString(450, y, "Amount (INR)")
    y -= 20

    # Table Rows
    for row in expenses:
        if y < 50:
            p.showPage()
            y = height - 50
        p.drawString(50, y, str(row["date"]))
        p.drawString(150, y, str(row["description"]))
        p.drawString(350, y, str(row["category"]))
        p.drawString(450, y, f"Rs. {row['amount']}")
        y -= 20

    p.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name="expense_report.pdf",
        mimetype="application/pdf",
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True)

@app.route("/predict")
def predict():
    if "user_id" not in session:
        return redirect("/login")
    
    conn = get_db_connection()
    # Pichle 3-4 mahine ka data nikalo
    data = conn.execute("""
        SELECT strftime('%Y-%m', date) as mth, SUM(amount) as total 
        FROM expenses 
        WHERE user_id = ? 
        GROUP BY mth 
        ORDER BY mth ASC
    """, (session["user_id"],)).fetchall()
    conn.close()

    if len(data) < 3:
        return "Not enough data to predict! Add expenses for at least 3 months."

    # Data prepare karo (X = Months, Y = Amount)
    X = np.array([i for i in range(len(data))]).reshape(-1, 1)
    y = np.array([row['total'] for row in data])

    # Model train karo
    model = LinearRegression()
    model.fit(X, y)

    # Next month (index = len(data)) predict karo
    next_month_idx = np.array([[len(data)]])
    prediction = model.predict(next_month_idx)[0]

    return f"Next month estimated expense: Rs. {int(prediction)}"

    # app.py ke andar index route aisa hona chahiye:
@app.route("/", methods=["GET", "POST"])
def index():
    if "user_id" not in session:
        return redirect("/login")
    
    user_id = session["user_id"]
    conn = get_db_connection()
    
    # Ye query ensure karegi ki current month ka data sahi aaye
    month_data = conn.execute("""
        SELECT SUM(amount) FROM expenses 
        WHERE user_id = ? AND strftime('%Y-%m', date) = strftime('%Y-%m', 'now')
    """, (user_id,)).fetchone()[0]
    
    current_month_total = month_data if month_data else 0
    
    budget = conn.execute("SELECT budget FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    budget_val = budget[0] if budget else 5000
    
    # ... baki code (expenses, charts, etc.)
    # Make sure aap ye variables return kar rahe ho:
    return render_template("index.html", 
                           month=current_month_total, 
                           budget=budget_val, 
                           # ... baki variables
                           )