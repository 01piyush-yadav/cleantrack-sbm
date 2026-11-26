import csv
from datetime import timedelta
import io
import json
from flask import Blueprint, current_app, jsonify, make_response, request, send_file
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ai.classify import CLASSES, classify_image
from ai.scoring import compute_ward_scores, detect_hotspots, find_ward_for_point, get_score_band
from models import Hotspot, Notification, Report, Task, User, Ward, db, utcnow
from routes.utils import create_notification, role_required, save_validated_image

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _notify_admins(message: str):
    admins = User.query.filter_by(role="admin").all()
    for admin in admins:
        create_notification(admin.id, message)


@api_bp.route("/reports", methods=["GET"])
def get_reports():
    status = request.args.get("status")
    ward_id = request.args.get("ward_id", type=int)
    mine = request.args.get("mine") == "1"
    days = request.args.get("days", type=int)

    query = Report.query
    if status:
        query = query.filter(Report.status == status)
    if ward_id:
        query = query.filter(Report.ward_id == ward_id)
    if mine and current_user.is_authenticated:
        query = query.filter(Report.user_id == current_user.id)
    if days:
        cutoff = utcnow() - timedelta(days=days)
        query = query.filter(Report.created_at >= cutoff)

    reports = query.order_by(Report.created_at.desc()).limit(300).all()
    return jsonify({"reports": [r.to_dict() for r in reports]}), 200


@api_bp.route("/reports", methods=["POST"])
@login_required
def create_report():
    if "image" not in request.files:
        return jsonify({"error": "Photo evidence ('image') is required."}), 400

    try:
        lat = float(request.form.get("lat", ""))
        lng = float(request.form.get("lng", ""))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude coordinates are required."}), 400

    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return jsonify({"error": "Coordinates out of valid geographic bounds."}), 400

    category = (request.form.get("category") or "litter").strip()
    description = (request.form.get("description") or "").strip()
    ward_id_raw = request.form.get("ward_id")

    try:
        web_path, abs_path = save_validated_image(request.files["image"], prefix="report")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    # Resolve ward via explicit selection or GeoJSON point-in-polygon lookup
    ward = None
    if ward_id_raw:
        try:
            ward = db.session.get(Ward, int(ward_id_raw))
        except ValueError:
            ward = None
    if ward is None:
        ward = find_ward_for_point(db.session, lat, lng)

    # AI classification
    ai_result = classify_image(
        abs_path,
        model_path=current_app.config["MODEL_PATH"],
        hint_category=category,
    )
    ai_label = ai_result["label"]
    ai_confidence = ai_result["confidence"]
    needs_review = ai_result["needs_review"]

    initial_status = "Submitted" if needs_review else "Verified by AI"

    report = Report(
        user_id=current_user.id,
        ward_id=ward.id if ward else None,
        image_path=web_path,
        lat=lat,
        lng=lng,
        category=category,
        description=description,
        ai_label=ai_label,
        ai_confidence=ai_confidence,
        status=initial_status,
    )
    db.session.add(report)
    db.session.flush()

    if needs_review:
        create_notification(
            current_user.id,
            f"Report #{report.id} submitted ({ai_label}, {int(ai_confidence*100)}% confidence) — queued for Admin review.",
        )
        _notify_admins(
            f"Low-confidence AI prediction on Report #{report.id} ({ai_label}, {int(ai_confidence*100)}%). Needs manual review."
        )
    else:
        create_notification(
            current_user.id,
            f"Report #{report.id} verified by AI as '{ai_label}' ({int(ai_confidence*100)}% confidence).",
        )
        if ai_label != "clean":
            _notify_admins(
                f"New AI-verified {ai_label} report (#{report.id}) in {ward.name if ward else 'Patna'}."
            )

    db.session.commit()

    # Recompute ward scores and DBSCAN hotspots immediately
    compute_ward_scores(db.session)
    detect_hotspots(db.session)

    return jsonify(
        {
            "message": "Report submitted successfully.",
            "report": report.to_dict(),
            "ai": ai_result,
        }
    ), 201


@api_bp.route("/wards/scores", methods=["GET"])
def get_ward_scores():
    wards = Ward.query.all()
    payload = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        band = get_score_band(score_val)
        payload.append(
            {
                "id": w.id,
                "name": w.name,
                "city": w.city,
                "population": w.population,
                "boundary": w.get_boundary_json(),
                "score": score_val,
                "image_score": latest.image_score if latest else 100.0,
                "complaint_score": latest.complaint_score if latest else 100.0,
                "resolution_score": latest.resolution_score if latest else 100.0,
                "computed_at": latest.computed_at.isoformat() if latest else None,
                "band": band,
                "open_reports": w.reports.filter(Report.status != "Resolved").count(),
                "total_reports": w.reports.count(),
            }
        )
    payload.sort(key=lambda item: item["score"], reverse=True)
    return jsonify({"wards": payload}), 200


@api_bp.route("/wards", methods=["POST"])
@login_required
@role_required("admin")
def create_or_update_ward():
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    city = (data.get("city") or "Patna").strip()
    population = data.get("population", 25000)
    boundary_raw = data.get("boundary")

    if not name or not boundary_raw:
        return jsonify({"error": "Ward name and GeoJSON boundary are required."}), 400

    try:
        population_int = int(population)
    except (TypeError, ValueError):
        return jsonify({"error": "Population must be a valid integer."}), 400

    try:
        boundary_obj = boundary_raw if isinstance(boundary_raw, dict) else json.loads(boundary_raw)
        boundary_str = json.dumps(boundary_obj)
    except Exception:
        return jsonify({"error": "Boundary must be valid GeoJSON."}), 400

    existing = Ward.query.filter_by(name=name).first()
    if existing:
        existing.city = city
        existing.population = population_int
        existing.boundary = boundary_str
        db.session.commit()
        compute_ward_scores(db.session)
        return jsonify({"message": "Ward updated.", "ward": existing.to_dict()}), 200

    ward = Ward(name=name, city=city, population=population_int, boundary=boundary_str)
    db.session.add(ward)
    db.session.commit()
    compute_ward_scores(db.session)
    return jsonify({"message": "Ward created.", "ward": ward.to_dict()}), 201


@api_bp.route("/hotspots", methods=["GET"])
def get_hotspots():
    hotspots = Hotspot.query.order_by(Hotspot.report_count.desc()).all()
    return jsonify({"hotspots": [h.to_dict() for h in hotspots]}), 200


@api_bp.route("/tasks/assign", methods=["POST"])
@login_required
@role_required("admin")
def assign_task():
    data = request.get_json(silent=True) or request.form
    report_id = data.get("report_id")
    worker_id = data.get("assigned_to")
    priority = (data.get("priority") or "Medium").strip()
    due_hours = data.get("due_hours", 24)

    if priority not in {"Low", "Medium", "High", "Critical"}:
        priority = "Medium"

    try:
        report_id = int(report_id)
        worker_id = int(worker_id)
        due_hours = int(due_hours)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid report_id, assigned_to, and due_hours are required."}), 400

    report = db.session.get(Report, report_id)
    worker = db.session.get(User, worker_id)
    if not report:
        return jsonify({"error": "Report not found."}), 404
    if not worker or worker.role not in {"worker", "admin"}:
        return jsonify({"error": "Target assignee must be a valid sanitation worker."}), 404

    due_at = utcnow() + timedelta(hours=max(1, due_hours))

    if report.task:
        task = report.task
        task.assigned_to = worker.id
        task.priority = priority
        task.due_at = due_at
        task.status = "Assigned"
    else:
        task = Task(
            report_id=report.id,
            assigned_to=worker.id,
            priority=priority,
            status="Assigned",
            due_at=due_at,
        )
        db.session.add(task)

    report.status = "Assigned"
    create_notification(
        worker.id,
        f"New {priority}-priority cleanup task assigned for Report #{report.id} ({report.ai_label or report.category}).",
    )
    create_notification(
        report.user_id,
        f"Your Report #{report.id} has been assigned to Sanitation Worker {worker.name} ({priority} priority).",
    )
    db.session.commit()
    return jsonify({"message": "Task assigned successfully.", "task": task.to_dict()}), 200


@api_bp.route("/tasks/<int:task_id>/start", methods=["POST"])
@login_required
@role_required("worker", "admin")
def start_task(task_id: int):
    task = db.session.get(Task, task_id)
    if not task:
        return jsonify({"error": "Task not found."}), 404
    if current_user.role == "worker" and task.assigned_to != current_user.id:
        return jsonify({"error": "You can only start tasks assigned to you."}), 403

    task.status = "In Progress"
    if task.report:
        task.report.status = "In Progress"
        create_notification(
            task.report.user_id,
            f"Sanitation team has started cleanup on your Report #{task.report.id}.",
        )
    db.session.commit()
    return jsonify({"message": "Task marked In Progress.", "task": task.to_dict()}), 200


@api_bp.route("/tasks/<int:task_id>/complete", methods=["POST"])
@login_required
@role_required("worker", "admin")
def complete_task(task_id: int):
    task = db.session.get(Task, task_id)
    if not task:
        return jsonify({"error": "Task not found."}), 404
    if current_user.role == "worker" and task.assigned_to != current_user.id:
        return jsonify({"error": "You can only resolve tasks assigned to you."}), 403

    if "after_image" not in request.files:
        return jsonify({"error": "An 'after_image' photo is required to complete the task."}), 400

    remarks = (request.form.get("remarks") or "").strip()

    try:
        web_path, abs_path = save_validated_image(request.files["after_image"], prefix="after")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    ai_result = classify_image(abs_path, model_path=current_app.config["MODEL_PATH"])
    task.after_image_path = web_path
    task.remarks = remarks

    is_verified_clean = ai_result["label"] == "clean" and ai_result["confidence"] >= 0.60

    if is_verified_clean:
        task.ai_verified = True
        task.status = "Completed"
        task.closed_at = utcnow()
        if task.report:
            task.report.status = "Resolved"
            create_notification(
                task.report.user_id,
                f"Great news! Report #{task.report.id} has been resolved and AI-verified clean ({int(ai_result['confidence']*100)}%).",
            )
        db.session.commit()
        compute_ward_scores(db.session)
        detect_hotspots(db.session)
        return jsonify(
            {
                "message": "After-photo verified clean by AI. Task closed and citizen notified.",
                "auto_closed": True,
                "ai": ai_result,
                "task": task.to_dict(),
            }
        ), 200
    else:
        task.ai_verified = False
        task.status = "Pending Admin Review"
        if task.report:
            task.report.status = "In Progress"
        _notify_admins(
            f"Task #{task.id} (Report #{task.report_id}) after-photo predicted '{ai_result['label']}' "
            f"({int(ai_result['confidence']*100)}%) and requires Admin review."
        )
        db.session.commit()
        return jsonify(
            {
                "message": "After-photo did not pass automated 'clean' threshold (>=60%). Routed to Admin review.",
                "auto_closed": False,
                "ai": ai_result,
                "task": task.to_dict(),
            }
        ), 200


@api_bp.route("/admin/reviews/report/<int:report_id>", methods=["POST"])
@login_required
@role_required("admin")
def admin_review_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        return jsonify({"error": "Report not found."}), 404

    data = request.get_json(silent=True) or request.form
    new_label = (data.get("ai_label") or report.ai_label or "litter").strip()
    action = (data.get("action") or "approve").strip()

    if new_label not in CLASSES:
        return jsonify({"error": "Invalid AI class label."}), 400

    report.ai_label = new_label
    if action == "dismiss" or new_label == "clean":
        report.status = "Resolved"
        report.ai_confidence = max(report.ai_confidence or 0.65, 0.85)
        create_notification(report.user_id, f"Admin reviewed Report #{report.id} and marked it clean/resolved.")
    else:
        report.status = "Verified by AI"
        report.ai_confidence = max(report.ai_confidence or 0.65, 0.80)
        create_notification(report.user_id, f"Admin verified Report #{report.id} as '{new_label}'.")

    db.session.commit()
    compute_ward_scores(db.session)
    detect_hotspots(db.session)
    return jsonify({"message": "Report review saved.", "report": report.to_dict()}), 200


@api_bp.route("/admin/reviews/task/<int:task_id>", methods=["POST"])
@login_required
@role_required("admin")
def admin_review_task(task_id: int):
    task = db.session.get(Task, task_id)
    if not task:
        return jsonify({"error": "Task not found."}), 404

    data = request.get_json(silent=True) or request.form
    decision = (data.get("decision") or "approve").strip()  # approve | reassign

    if decision == "approve":
        task.status = "Completed"
        task.ai_verified = True
        task.closed_at = utcnow()
        if task.report:
            task.report.status = "Resolved"
            create_notification(
                task.report.user_id,
                f"Report #{task.report.id} was approved as resolved by Municipal Officer.",
            )
        create_notification(task.assigned_to, f"Your cleanup on Task #{task.id} was approved by Admin.")
    else:
        task.status = "Assigned"
        task.ai_verified = False
        if task.report:
            task.report.status = "Assigned"
        create_notification(
            task.assigned_to,
            f"Task #{task.id} after-photo was rejected by Admin. Please re-clean and upload a clearer photo.",
        )

    db.session.commit()
    compute_ward_scores(db.session)
    detect_hotspots(db.session)
    return jsonify({"message": f"Task review decision '{decision}' applied.", "task": task.to_dict()}), 200


@api_bp.route("/admin/users", methods=["GET", "POST"])
@login_required
@role_required("admin")
def admin_users():
    if request.method == "GET":
        users = User.query.order_by(User.created_at.desc()).all()
        return jsonify({"users": [u.to_dict() for u in users]}), 200

    data = request.get_json(silent=True) or request.form
    user_id = data.get("user_id")
    if user_id:
        try:
            user = db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid user_id."}), 400
        if not user:
            return jsonify({"error": "User not found."}), 404

        if "name" in data and (data.get("name") or "").strip():
            user.name = data.get("name").strip()

        if "email" in data and (data.get("email") or "").strip():
            new_email = data.get("email").strip().lower()
            duplicate = User.query.filter(User.email == new_email, User.id != user.id).first()
            if duplicate:
                return jsonify({"error": "Another user already uses that email."}), 409
            user.email = new_email

        if "phone" in data:
            phone_val = (data.get("phone") or "").strip()
            user.phone = phone_val or None

        if "role" in data and data.get("role"):
            new_role = (data.get("role") or "").strip()
            if new_role not in {"citizen", "worker", "admin"}:
                return jsonify({"error": "Invalid role."}), 400
            if user.id == current_user.id and new_role != "admin":
                return jsonify({"error": "You cannot demote your own currently signed-in admin account."}), 400
            user.role = new_role

        new_password = (data.get("password") or "").strip()
        if new_password:
            if len(new_password) < 6:
                return jsonify({"error": "Password must be at least 6 characters."}), 400
            user.set_password(new_password)

        db.session.commit()
        return jsonify({"message": f"Updated details for {user.name}.", "user": user.to_dict()}), 200

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    role = (data.get("role") or "worker").strip()
    password = data.get("password") or "Worker@123"
    if not name or not email or role not in {"citizen", "worker", "admin"}:
        return jsonify({"error": "Valid name, email, and role are required."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists."}), 409

    user = User(name=name, email=email, phone=phone or None, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify({"message": "User created.", "user": user.to_dict()}), 201


@api_bp.route("/admin/recompute", methods=["POST"])
@login_required
@role_required("admin")
def admin_recompute():
    scores = compute_ward_scores(db.session)
    hotspots = detect_hotspots(db.session)
    return jsonify(
        {
            "message": f"Recomputed {len(scores)} ward scores and detected {len(hotspots)} hotspots.",
            "wards_updated": len(scores),
            "hotspots_detected": len(hotspots),
        }
    ), 200


@api_bp.route("/analytics/summary", methods=["GET"])
def analytics_summary():
    days = request.args.get("days", default=30, type=int)
    if days not in {7, 30, 90}:
        days = 30

    now = utcnow()
    cutoff = now - timedelta(days=days)
    recent_reports = Report.query.filter(Report.created_at >= cutoff).order_by(Report.created_at.asc()).all()

    # Daily trend buckets
    daily_map = {}
    for i in range(days - 1, -1, -1):
        d_str = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d_str] = {"submitted": 0, "resolved": 0}

    category_counts = {"clean": 0, "litter": 0, "overflowing_bin": 0, "garbage_dump": 0}
    status_counts = {"Submitted": 0, "Verified by AI": 0, "Assigned": 0, "In Progress": 0, "Resolved": 0}

    for rep in recent_reports:
        day_key = rep.created_at.strftime("%Y-%m-%d")
        if day_key in daily_map:
            daily_map[day_key]["submitted"] += 1
            if rep.status == "Resolved":
                daily_map[day_key]["resolved"] += 1
        lbl = rep.ai_label or rep.category
        if lbl in category_counts:
            category_counts[lbl] += 1
        if rep.status in status_counts:
            status_counts[rep.status] += 1

    wards = Ward.query.all()
    ward_scores = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        ward_scores.append(
            {
                "ward_id": w.id,
                "ward_name": w.name,
                "score": score_val,
                "band": get_score_band(score_val),
            }
        )
    ward_scores.sort(key=lambda x: x["score"], reverse=True)
    avg_ci = round(sum(x["score"] for x in ward_scores) / len(ward_scores), 1) if ward_scores else 100.0

    return jsonify(
        {
            "days": days,
            "city_cleanliness_index": avg_ci,
            "city_band": get_score_band(avg_ci),
            "total_reports": len(recent_reports),
            "open_reports": Report.query.filter(Report.status != "Resolved").count(),
            "resolved_reports": Report.query.filter(Report.status == "Resolved").count(),
            "hotspot_count": Hotspot.query.count(),
            "low_confidence_count": Report.query.filter(
                Report.ai_confidence < 0.60, Report.status == "Submitted"
            ).count(),
            "trend_labels": list(daily_map.keys()),
            "trend_submitted": [v["submitted"] for v in daily_map.values()],
            "trend_resolved": [v["resolved"] for v in daily_map.values()],
            "category_counts": category_counts,
            "status_counts": status_counts,
            "ward_scores": ward_scores,
        }
    ), 200


@api_bp.route("/notifications", methods=["GET"])
@login_required
def get_notifications():
    notifs = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(20)
        .all()
    )
    unread = sum(1 for n in notifs if not n.is_read)
    return jsonify({"unread_count": unread, "notifications": [n.to_dict() for n in notifs]}), 200


@api_bp.route("/notifications/read", methods=["POST"])
@login_required
def mark_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"message": "Notifications marked as read."}), 200


@api_bp.route("/export/csv", methods=["GET"])
@login_required
@role_required("admin")
def export_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Report ID",
            "Created At",
            "Ward",
            "Reporter",
            "Category",
            "AI Label",
            "AI Confidence",
            "Status",
            "Latitude",
            "Longitude",
            "Assigned Worker",
            "Task Priority",
            "Task Status",
        ]
    )

    reports = Report.query.order_by(Report.created_at.desc()).all()
    for r in reports:
        writer.writerow(
            [
                r.id,
                r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
                r.ward.name if r.ward else "Unassigned",
                r.user.name if r.user else "",
                r.category,
                r.ai_label or "",
                f"{round((r.ai_confidence or 0) * 100, 1)}%",
                r.status,
                r.lat,
                r.lng,
                r.task.worker.name if (r.task and r.task.worker) else "",
                r.task.priority if r.task else "",
                r.task.status if r.task else "",
            ]
        )

    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = "attachment; filename=cleantrack_sbm_reports.csv"
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    return response


@api_bp.route("/export/pdf", methods=["GET"])
@login_required
@role_required("admin")
def export_pdf():
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title="CleanTrack SBM Report")
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("CleanTrack - Swachh Bharat Mission (SBM) Analytics Report", styles["Title"]))
    elements.append(
        Paragraph(f"Generated on: {utcnow().strftime('%Y-%m-%d %H:%M UTC')}", styles["Normal"])
    )
    elements.append(Spacer(1, 14))

    # Ward Cleanliness Index Table
    elements.append(Paragraph("Ward Cleanliness Index Rankings (Last 7 Days)", styles["Heading2"]))
    ward_rows = [["Ward", "City", "CI Score", "Band", "Image", "Complaints", "Resolution"]]
    wards = Ward.query.all()
    ward_data = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        band = get_score_band(score_val)
        ward_data.append((score_val, w, latest, band))
    ward_data.sort(key=lambda x: x[0], reverse=True)

    for score_val, w, latest, band in ward_data:
        ward_rows.append(
            [
                w.name,
                w.city,
                f"{score_val:.1f}",
                f"{band['label']} ({band['color_name']})",
                f"{latest.image_score:.1f}" if latest else "100.0",
                f"{latest.complaint_score:.1f}" if latest else "100.0",
                f"{latest.resolution_score:.1f}" if latest else "100.0",
            ]
        )

    ward_table = Table(ward_rows, repeatRows=1)
    ward_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    elements.append(ward_table)
    elements.append(Spacer(1, 16))

    # Recent Reports Table
    elements.append(Paragraph("Recent Cleanliness Reports (Latest 25)", styles["Heading2"]))
    rep_rows = [["ID", "Ward", "AI Label", "Conf.", "Status", "Created"]]
    for r in Report.query.order_by(Report.created_at.desc()).limit(25).all():
        rep_rows.append(
            [
                str(r.id),
                (r.ward.name if r.ward else "N/A")[:20],
                r.ai_label or r.category,
                f"{int((r.ai_confidence or 0)*100)}%",
                r.status,
                r.created_at.strftime("%Y-%m-%d") if r.created_at else "",
            ]
        )

    rep_table = Table(rep_rows, repeatRows=1)
    rep_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ]
        )
    )
    elements.append(rep_table)

    doc.build(elements)
    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name="cleantrack_sbm_report.pdf",
        mimetype="application/pdf",
    )
