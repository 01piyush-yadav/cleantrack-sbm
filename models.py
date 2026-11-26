from datetime import datetime, timezone
import json
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="citizen")  # citizen, worker, admin
    phone = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    reports = db.relationship("Report", back_populates="user", lazy="dynamic")
    tasks = db.relationship("Task", back_populates="worker", lazy="dynamic")
    notifications = db.relationship(
        "Notification", back_populates="user", lazy="dynamic", order_by="Notification.created_at.desc()"
    )

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "phone": self.phone,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Ward(db.Model):
    __tablename__ = "wards"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    city = db.Column(db.String(100), nullable=False, default="Patna")
    boundary = db.Column(db.Text, nullable=False)  # GeoJSON Polygon/Feature JSON string
    population = db.Column(db.Integer, nullable=False, default=25000)

    reports = db.relationship("Report", back_populates="ward", lazy="dynamic")
    scores = db.relationship(
        "WardScore", back_populates="ward", lazy="dynamic", order_by="WardScore.computed_at.desc()"
    )

    def get_boundary_json(self):
        try:
            return json.loads(self.boundary)
        except Exception:
            return None

    def latest_score(self):
        return self.scores.first()

    def to_dict(self):
        latest = self.latest_score()
        return {
            "id": self.id,
            "name": self.name,
            "city": self.city,
            "boundary": self.get_boundary_json(),
            "population": self.population,
            "latest_score": latest.to_dict() if latest else None,
        }


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    ward_id = db.Column(db.Integer, db.ForeignKey("wards.id"), nullable=True)
    image_path = db.Column(db.String(300), nullable=False)
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    ai_label = db.Column(db.String(50), nullable=True)
    ai_confidence = db.Column(db.Float, nullable=True)
    status = db.Column(
        db.String(40), nullable=False, default="Submitted"
    )  # Submitted, Verified by AI, Assigned, In Progress, Resolved
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="reports")
    ward = db.relationship("Ward", back_populates="reports")
    task = db.relationship("Task", back_populates="report", uselist=False, cascade="all, delete-orphan")

    @property
    def needs_review(self) -> bool:
        return (self.ai_confidence is not None and self.ai_confidence < 0.60) and self.status == "Submitted"

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else None,
            "ward_id": self.ward_id,
            "ward_name": self.ward.name if self.ward else "Unassigned Ward",
            "image_path": self.image_path,
            "lat": self.lat,
            "lng": self.lng,
            "category": self.category,
            "description": self.description,
            "ai_label": self.ai_label,
            "ai_confidence": round(self.ai_confidence, 4) if self.ai_confidence is not None else None,
            "needs_review": self.needs_review,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "task": self.task.to_dict() if self.task else None,
        }


class Task(db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("reports.id"), nullable=False, unique=True)
    assigned_to = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    priority = db.Column(db.String(20), nullable=False, default="Medium")  # Low, Medium, High, Critical
    status = db.Column(
        db.String(40), nullable=False, default="Assigned"
    )  # Assigned, In Progress, Pending Admin Review, Completed
    due_at = db.Column(db.DateTime, nullable=True)
    after_image_path = db.Column(db.String(300), nullable=True)
    ai_verified = db.Column(db.Boolean, default=False, nullable=False)
    remarks = db.Column(db.Text, nullable=True)
    closed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    report = db.relationship("Report", back_populates="task")
    worker = db.relationship("User", back_populates="tasks")

    def to_dict(self):
        return {
            "id": self.id,
            "report_id": self.report_id,
            "assigned_to": self.assigned_to,
            "worker_name": self.worker.name if self.worker else None,
            "priority": self.priority,
            "status": self.status,
            "due_at": self.due_at.isoformat() if self.due_at else None,
            "after_image_path": self.after_image_path,
            "ai_verified": self.ai_verified,
            "remarks": self.remarks,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WardScore(db.Model):
    __tablename__ = "ward_scores"

    id = db.Column(db.Integer, primary_key=True)
    ward_id = db.Column(db.Integer, db.ForeignKey("wards.id"), nullable=False)
    score = db.Column(db.Float, nullable=False)
    image_score = db.Column(db.Float, nullable=False)
    complaint_score = db.Column(db.Float, nullable=False)
    resolution_score = db.Column(db.Float, nullable=False)
    computed_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ward = db.relationship("Ward", back_populates="scores")

    def to_dict(self):
        return {
            "id": self.id,
            "ward_id": self.ward_id,
            "score": self.score,
            "image_score": self.image_score,
            "complaint_score": self.complaint_score,
            "resolution_score": self.resolution_score,
            "computed_at": self.computed_at.isoformat() if self.computed_at else None,
        }


class Hotspot(db.Model):
    __tablename__ = "hotspots"

    id = db.Column(db.Integer, primary_key=True)
    centre_lat = db.Column(db.Float, nullable=False)
    centre_lng = db.Column(db.Float, nullable=False)
    radius_m = db.Column(db.Float, nullable=False, default=100.0)
    report_count = db.Column(db.Integer, nullable=False, default=3)
    detected_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "centre_lat": self.centre_lat,
            "centre_lng": self.centre_lng,
            "radius_m": round(self.radius_m, 1),
            "report_count": self.report_count,
            "detected_at": self.detected_at.isoformat() if self.detected_at else None,
        }


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="notifications")

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "message": self.message,
            "is_read": self.is_read,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
