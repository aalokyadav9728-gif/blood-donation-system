import os
from datetime import datetime, date
from functools import wraps
from sqlalchemy.engine import URL
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")

db_url = URL.create(
    drivername="mysql+pymysql",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    database=os.getenv("DB_NAME"),
)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

BLOOD_GROUPS       = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
REQUEST_STATUS     = ["pending", "accepted", "fulfilled", "rejected"]
APPOINTMENT_STATUS = ["pending", "approved", "rejected", "completed"]

ROLE_ADMIN    = "admin"
ROLE_HOSPITAL = "hospital"
ROLE_DONOR    = "donor"


# ── MODELS ────────────────────────────────────────────────────────────────────

class Donor(db.Model):
    id                 = db.Column(db.Integer, primary_key=True)
    name               = db.Column(db.String(120), nullable=False)
    phone              = db.Column(db.String(20),  nullable=False)
    city               = db.Column(db.String(80),  nullable=False)
    blood_group        = db.Column(db.String(3),   nullable=False)
    last_donation_date = db.Column(db.Date,        nullable=True)
    eligible           = db.Column(db.Boolean,     default=True)
    created_at         = db.Column(db.DateTime,    default=datetime.utcnow)


class Hospital(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(160), nullable=False)
    type       = db.Column(db.String(20),  nullable=False)
    license_no = db.Column(db.String(80),  nullable=False)
    phone      = db.Column(db.String(20),  nullable=False)
    city       = db.Column(db.String(80),  nullable=False)
    verified   = db.Column(db.Boolean,     default=False)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)


class User(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    email       = db.Column(db.String(120), unique=True, nullable=False)
    password    = db.Column(db.String(255), nullable=False)
    role        = db.Column(db.String(20),  nullable=False)   # admin / hospital / donor
    hospital_id = db.Column(db.Integer, db.ForeignKey("hospital.id"), nullable=True)
    donor_id    = db.Column(db.Integer, db.ForeignKey("donor.id"),    nullable=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    hospital = db.relationship("Hospital", foreign_keys=[hospital_id])
    donor    = db.relationship("Donor",    foreign_keys=[donor_id])


class Inventory(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    hospital_id = db.Column(db.Integer, db.ForeignKey("hospital.id"), nullable=False)
    blood_group = db.Column(db.String(3),  nullable=False)
    units       = db.Column(db.Integer,    nullable=False)
    expiry_date = db.Column(db.Date,       nullable=True)
    updated_at  = db.Column(db.DateTime,   default=datetime.utcnow, onupdate=datetime.utcnow)

    hospital = db.relationship("Hospital", backref=db.backref("inventories", lazy=True))


class BloodRequest(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    hospital_id  = db.Column(db.Integer, db.ForeignKey("hospital.id"), nullable=False)
    blood_group  = db.Column(db.String(3),  nullable=False)
    units        = db.Column(db.Integer,    nullable=False)
    city         = db.Column(db.String(80), nullable=False)
    is_emergency = db.Column(db.Boolean,    default=False)
    status       = db.Column(db.String(20), default="pending")
    created_at   = db.Column(db.DateTime,   default=datetime.utcnow)

    hospital = db.relationship("Hospital", backref=db.backref("requests", lazy=True))


class Appointment(db.Model):
    id               = db.Column(db.Integer, primary_key=True)
    donor_id         = db.Column(db.Integer, db.ForeignKey("donor.id"),    nullable=False)
    hospital_id      = db.Column(db.Integer, db.ForeignKey("hospital.id"), nullable=False)
    appointment_date = db.Column(db.Date,    nullable=False)
    status           = db.Column(db.String(20), default="pending")
    created_at       = db.Column(db.DateTime,   default=datetime.utcnow)

    donor    = db.relationship("Donor",    backref=db.backref("appointments", lazy=True))
    hospital = db.relationship("Hospital", backref=db.backref("appointments", lazy=True))


# ── AUTH HELPERS ──────────────────────────────────────────────────────────────

def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user():
            flash("Please log in first.")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please log in first.")
                return redirect(url_for("login"))
            if user.role not in roles:
                flash("You do not have permission to access that page.")
                return redirect(url_for("index"))
            return f(*args, **kwargs)
        return decorated
    return decorator


# ── AUTH ROUTES ───────────────────────────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        email    = request.form["email"].strip().lower()
        password = request.form["password"]
        user     = User.query.filter_by(email=email).first()
        if user and user.password == password:
            session["user_id"] = user.id
            flash(f"Welcome! Logged in as {user.role.title()}.")
            return redirect(url_for("index"))
        flash("Invalid email or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.")
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email    = request.form["email"].strip().lower()
        password = request.form["password"]
        role     = request.form["role"]
        if User.query.filter_by(email=email).first():
            flash("Email already registered.")
            return redirect(url_for("register"))
        user = User(email=email, password=password, role=role)
        db.session.add(user)
        db.session.commit()
        flash("Account created. Please log in.")
        return redirect(url_for("login"))
    return render_template("register.html")


# ── HOME ──────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    stats = {
        "donors":    Donor.query.count(),
        "hospitals": Hospital.query.count(),
        "requests":  BloodRequest.query.count(),
        "inventory": Inventory.query.count(),
    }
    return render_template("index.html", stats=stats, user=current_user())


# ── DONORS  — admin only ──────────────────────────────────────────────────────

@app.route("/donors")
@role_required(ROLE_ADMIN)
def donors():
    items = Donor.query.order_by(Donor.created_at.desc()).all()
    return render_template("donors.html", donors=items,
                           blood_groups=BLOOD_GROUPS, user=current_user())


@app.route("/donors/new", methods=["GET", "POST"])
@role_required(ROLE_ADMIN)
def donor_new():
    if request.method == "POST":
        last_date = request.form.get("last_donation_date")
        donor = Donor(
            name=request.form["name"].strip(),
            phone=request.form["phone"].strip(),
            city=request.form["city"].strip(),
            blood_group=request.form["blood_group"],
            last_donation_date=date.fromisoformat(last_date) if last_date else None,
            eligible=request.form.get("eligible") == "on",
        )
        db.session.add(donor)
        db.session.commit()
        flash("Donor added.")
        return redirect(url_for("donors"))
    return render_template("donor_form.html", blood_groups=BLOOD_GROUPS, user=current_user())


@app.route("/donors/<int:donor_id>/edit", methods=["GET", "POST"])
@role_required(ROLE_ADMIN)
def donor_edit(donor_id):
    donor = Donor.query.get_or_404(donor_id)
    if request.method == "POST":
        donor.name               = request.form["name"].strip()
        donor.phone              = request.form["phone"].strip()
        donor.city               = request.form["city"].strip()
        donor.blood_group        = request.form["blood_group"]
        last_date                = request.form.get("last_donation_date")
        donor.last_donation_date = date.fromisoformat(last_date) if last_date else None
        donor.eligible           = request.form.get("eligible") == "on"
        db.session.commit()
        flash("Donor updated.")
        return redirect(url_for("donors"))
    return render_template("donor_form.html", donor=donor,
                           blood_groups=BLOOD_GROUPS, user=current_user())


@app.route("/donors/<int:donor_id>/delete", methods=["POST"])
@role_required(ROLE_ADMIN)
def donor_delete(donor_id):
    donor = Donor.query.get_or_404(donor_id)
    db.session.delete(donor)
    db.session.commit()
    flash("Donor removed.")
    return redirect(url_for("donors"))


# ── HOSPITALS  — admin manages; others see verified only ──────────────────────

@app.route("/hospitals")
@login_required
def hospitals():
    user = current_user()
    if user.role == ROLE_ADMIN:
        items = Hospital.query.order_by(Hospital.created_at.desc()).all()
    else:
        items = Hospital.query.filter_by(verified=True).order_by(Hospital.name).all()
    return render_template("hospitals.html", hospitals=items, user=user)


@app.route("/hospitals/new", methods=["GET", "POST"])
@role_required(ROLE_ADMIN)
def hospital_new():
    if request.method == "POST":
        hospital = Hospital(
            name=request.form["name"].strip(),
            type=request.form["type"],
            license_no=request.form["license_no"].strip(),
            phone=request.form["phone"].strip(),
            city=request.form["city"].strip(),
            verified=request.form.get("verified") == "on",
        )
        db.session.add(hospital)
        db.session.commit()
        flash("Hospital/Blood Bank added.")
        return redirect(url_for("hospitals"))
    return render_template("hospital_form.html", user=current_user())


@app.route("/hospitals/<int:hospital_id>/edit", methods=["GET", "POST"])
@role_required(ROLE_ADMIN)
def hospital_edit(hospital_id):
    hospital = Hospital.query.get_or_404(hospital_id)
    if request.method == "POST":
        hospital.name       = request.form["name"].strip()
        hospital.type       = request.form["type"]
        hospital.license_no = request.form["license_no"].strip()
        hospital.phone      = request.form["phone"].strip()
        hospital.city       = request.form["city"].strip()
        hospital.verified   = request.form.get("verified") == "on"
        db.session.commit()
        flash("Hospital updated.")
        return redirect(url_for("hospitals"))
    return render_template("hospital_form.html", hospital=hospital, user=current_user())


@app.route("/hospitals/<int:hospital_id>/delete", methods=["POST"])
@role_required(ROLE_ADMIN)
def hospital_delete(hospital_id):
    hospital = Hospital.query.get_or_404(hospital_id)
    db.session.delete(hospital)
    db.session.commit()
    flash("Hospital removed.")
    return redirect(url_for("hospitals"))


# ── INVENTORY  — hospital edits own; donor views only ─────────────────────────

@app.route("/inventory")
@login_required
def inventory():
    user = current_user()
    if user.role == ROLE_ADMIN:
        items = Inventory.query.order_by(Inventory.updated_at.desc()).all()
    elif user.role == ROLE_HOSPITAL:
        items = Inventory.query.filter_by(
            hospital_id=user.hospital_id
        ).order_by(Inventory.updated_at.desc()).all()
    else:
        # donor: read-only, sees everything
        items = Inventory.query.order_by(Inventory.updated_at.desc()).all()
    hospitals = Hospital.query.order_by(Hospital.name).all()
    return render_template("inventory.html", inventory=items,
                           hospitals=hospitals, blood_groups=BLOOD_GROUPS, user=user)


@app.route("/inventory/new", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def inventory_new():
    user = current_user()
    hospitals = Hospital.query.filter_by(id=user.hospital_id).all() \
                if user.role == ROLE_HOSPITAL \
                else Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        hospital_id = user.hospital_id if user.role == ROLE_HOSPITAL \
                      else int(request.form["hospital_id"])
        expiry = request.form.get("expiry_date")
        item = Inventory(
            hospital_id=hospital_id,
            blood_group=request.form["blood_group"],
            units=int(request.form["units"]),
            expiry_date=date.fromisoformat(expiry) if expiry else None,
        )
        db.session.add(item)
        db.session.commit()
        flash("Inventory item added.")
        return redirect(url_for("inventory"))
    return render_template("inventory_form.html", hospitals=hospitals,
                           blood_groups=BLOOD_GROUPS, user=user)


@app.route("/inventory/<int:item_id>/edit", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def inventory_edit(item_id):
    item = Inventory.query.get_or_404(item_id)
    user = current_user()
    if user.role == ROLE_HOSPITAL and item.hospital_id != user.hospital_id:
        flash("You can only edit your own hospital's inventory.")
        return redirect(url_for("inventory"))
    hospitals = Hospital.query.filter_by(id=item.hospital_id).all() \
                if user.role == ROLE_HOSPITAL \
                else Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        item.blood_group = request.form["blood_group"]
        item.units       = int(request.form["units"])
        expiry           = request.form.get("expiry_date")
        item.expiry_date = date.fromisoformat(expiry) if expiry else None
        if user.role == ROLE_ADMIN:
            item.hospital_id = int(request.form["hospital_id"])
        db.session.commit()
        flash("Inventory updated.")
        return redirect(url_for("inventory"))
    return render_template("inventory_form.html", item=item, hospitals=hospitals,
                           blood_groups=BLOOD_GROUPS, user=user)


@app.route("/inventory/<int:item_id>/delete", methods=["POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def inventory_delete(item_id):
    item = Inventory.query.get_or_404(item_id)
    user = current_user()
    if user.role == ROLE_HOSPITAL and item.hospital_id != user.hospital_id:
        flash("You can only delete your own hospital's inventory.")
        return redirect(url_for("inventory"))
    db.session.delete(item)
    db.session.commit()
    flash("Inventory item removed.")
    return redirect(url_for("inventory"))


# ── BLOOD REQUESTS  — hospital adds; donor views only ─────────────────────────

@app.route("/requests")
@login_required
def requests_list():
    user  = current_user()
    items = BloodRequest.query.order_by(BloodRequest.created_at.desc()).all()
    hospitals = Hospital.query.order_by(Hospital.name).all()
    return render_template("requests.html", requests=items,
                           hospitals=hospitals, blood_groups=BLOOD_GROUPS,
                           statuses=REQUEST_STATUS, user=user)


@app.route("/requests/new", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def request_new():
    user = current_user()
    hospitals = Hospital.query.filter_by(id=user.hospital_id).all() \
                if user.role == ROLE_HOSPITAL \
                else Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        hospital_id = user.hospital_id if user.role == ROLE_HOSPITAL \
                      else int(request.form["hospital_id"])
        item = BloodRequest(
            hospital_id=hospital_id,
            blood_group=request.form["blood_group"],
            units=int(request.form["units"]),
            city=request.form["city"].strip(),
            is_emergency=request.form.get("is_emergency") == "on",
            status=request.form["status"],
        )
        db.session.add(item)
        db.session.commit()
        flash("Blood request submitted.")
        return redirect(url_for("requests_list"))
    return render_template("request_form.html", hospitals=hospitals,
                           blood_groups=BLOOD_GROUPS, statuses=REQUEST_STATUS, user=user)


@app.route("/requests/<int:req_id>/edit", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def request_edit(req_id):
    item = BloodRequest.query.get_or_404(req_id)
    user = current_user()
    if user.role == ROLE_HOSPITAL and item.hospital_id != user.hospital_id:
        flash("You can only edit your own requests.")
        return redirect(url_for("requests_list"))
    hospitals = Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        item.blood_group  = request.form["blood_group"]
        item.units        = int(request.form["units"])
        item.city         = request.form["city"].strip()
        item.is_emergency = request.form.get("is_emergency") == "on"
        item.status       = request.form["status"]
        if user.role == ROLE_ADMIN:
            item.hospital_id = int(request.form["hospital_id"])
        db.session.commit()
        flash("Request updated.")
        return redirect(url_for("requests_list"))
    return render_template("request_form.html", item=item, hospitals=hospitals,
                           blood_groups=BLOOD_GROUPS, statuses=REQUEST_STATUS, user=user)


@app.route("/requests/<int:req_id>/delete", methods=["POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def request_delete(req_id):
    item = BloodRequest.query.get_or_404(req_id)
    user = current_user()
    if user.role == ROLE_HOSPITAL and item.hospital_id != user.hospital_id:
        flash("You can only delete your own requests.")
        return redirect(url_for("requests_list"))
    db.session.delete(item)
    db.session.commit()
    flash("Request removed.")
    return redirect(url_for("requests_list"))


# ── APPOINTMENTS ──────────────────────────────────────────────────────────────

@app.route("/appointments")
@login_required
def appointments_list():
    user      = current_user()
    items     = Appointment.query.order_by(Appointment.created_at.desc()).all()
    donors    = Donor.query.order_by(Donor.name).all()
    hospitals = Hospital.query.order_by(Hospital.name).all()
    return render_template("appointments.html", appointments=items,
                           donors=donors, hospitals=hospitals,
                           statuses=APPOINTMENT_STATUS, user=user)


@app.route("/appointments/new", methods=["GET", "POST"])
@login_required
def appointment_new():
    user      = current_user()
    donors    = Donor.query.order_by(Donor.name).all()
    hospitals = Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        item = Appointment(
            donor_id=int(request.form["donor_id"]),
            hospital_id=int(request.form["hospital_id"]),
            appointment_date=date.fromisoformat(request.form["appointment_date"]),
            status=request.form["status"],
        )
        db.session.add(item)
        db.session.commit()
        flash("Appointment scheduled.")
        return redirect(url_for("appointments_list"))
    return render_template("appointment_form.html", donors=donors,
                           hospitals=hospitals, statuses=APPOINTMENT_STATUS, user=user)


@app.route("/appointments/<int:app_id>/edit", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_HOSPITAL)
def appointment_edit(app_id):
    item      = Appointment.query.get_or_404(app_id)
    donors    = Donor.query.order_by(Donor.name).all()
    hospitals = Hospital.query.order_by(Hospital.name).all()
    if request.method == "POST":
        item.donor_id         = int(request.form["donor_id"])
        item.hospital_id      = int(request.form["hospital_id"])
        item.appointment_date = date.fromisoformat(request.form["appointment_date"])
        item.status           = request.form["status"]
        db.session.commit()
        flash("Appointment updated.")
        return redirect(url_for("appointments_list"))
    return render_template("appointment_form.html", item=item, donors=donors,
                           hospitals=hospitals, statuses=APPOINTMENT_STATUS,
                           user=current_user())


@app.route("/appointments/<int:app_id>/delete", methods=["POST"])
@role_required(ROLE_ADMIN)
def appointment_delete(app_id):
    item = Appointment.query.get_or_404(app_id)
    db.session.delete(item)
    db.session.commit()
    flash("Appointment removed.")
    return redirect(url_for("appointments_list"))


# ── SEARCH ────────────────────────────────────────────────────────────────────

@app.route("/search", methods=["GET", "POST"])
@login_required
def search():
    results = []
    if request.method == "POST":
        city        = request.form.get("city", "").strip()
        blood_group = request.form.get("blood_group")
        query       = Inventory.query.join(Hospital).filter(Inventory.units > 0)
        if city:
            query = query.filter(Hospital.city.ilike(f"%{city}%"))
        if blood_group:
            query = query.filter(Inventory.blood_group == blood_group)
        results = query.order_by(Inventory.updated_at.desc()).all()
    return render_template("search.html", results=results,
                           blood_groups=BLOOD_GROUPS, user=current_user())


# ── INIT DB ───────────────────────────────────────────────────────────────────

@app.route("/init-db")
def init_db():
    db.create_all()
    if not User.query.filter_by(email="admin@bloodnet.com").first():
        admin = User(email="admin@bloodnet.com", password="admin123", role=ROLE_ADMIN)
        db.session.add(admin)
        db.session.commit()
    flash("Database initialized. Admin login → admin@bloodnet.com / admin123")
    return redirect(url_for("index"))


# ── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)