from flask import Blueprint, render_template
from flask_login import current_user, login_required

from ai.classify import get_model_status
from ai.scoring import get_score_band
from models import Hotspot, Notification, Report, Task, User, Ward
from routes.utils import role_required

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    wards = Ward.query.order_by(Ward.name.asc()).all()
    ward_cards = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        ward_cards.append({
            "ward": w,
            "score": score_val,
            "band": get_score_band(score_val),
            "latest": latest,
        })
    ward_cards.sort(key=lambda x: x["score"], reverse=True)
    hotspot_count = Hotspot.query.count()
    open_reports = Report.query.filter(Report.status != "Resolved").count()
    resolved_reports = Report.query.filter(Report.status == "Resolved").count()
    return render_template(
        "index.html",
        ward_cards=ward_cards,
        hotspot_count=hotspot_count,
        open_reports=open_reports,
        resolved_reports=resolved_reports,
    )


@main_bp.route("/leaderboard")
def leaderboard():
    wards = Ward.query.all()
    rows = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        total_reports = w.reports.count()
        resolved_reports = w.reports.filter_by(status="Resolved").count()
        rows.append({
            "ward": w,
            "score": score_val,
            "image_score": latest.image_score if latest else 100.0,
            "complaint_score": latest.complaint_score if latest else 100.0,
            "resolution_score": latest.resolution_score if latest else 100.0,
            "band": get_score_band(score_val),
            "total_reports": total_reports,
            "resolved_reports": resolved_reports,
        })
    rows.sort(key=lambda r: r["score"], reverse=True)
    return render_template("leaderboard.html", rows=rows)


@main_bp.route("/report")
@login_required
def report_page():
    wards = Ward.query.order_by(Ward.name.asc()).all()
    return render_template("report.html", wards=wards)


@main_bp.route("/my-reports")
@login_required
def my_reports():
    reports = (
        Report.query.filter_by(user_id=current_user.id)
        .order_by(Report.created_at.desc())
        .all()
    )
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template("my_reports.html", reports=reports, notifications=notifications)


@main_bp.route("/worker")
@login_required
@role_required("worker", "admin")
def worker_tasks():
    if current_user.role == "admin":
        tasks = Task.query.order_by(Task.created_at.desc()).all()
    else:
        tasks = (
            Task.query.filter_by(assigned_to=current_user.id)
            .order_by(Task.created_at.desc())
            .all()
        )
    priority_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    tasks.sort(key=lambda t: (t.status == "Completed", priority_order.get(t.priority, 4)))
    return render_template("worker.html", tasks=tasks)


@main_bp.route("/admin")
@login_required
@role_required("admin")
def admin_dashboard():
    wards = Ward.query.order_by(Ward.name.asc()).all()
    workers = User.query.filter_by(role="worker").order_by(User.name.asc()).all()
    users = User.query.order_by(User.created_at.desc()).all()
    reports = Report.query.order_by(Report.created_at.desc()).all()
    tasks = Task.query.order_by(Task.created_at.desc()).all()
    hotspots = Hotspot.query.order_by(Hotspot.report_count.desc()).all()

    low_conf_reports = [r for r in reports if r.needs_review]
    pending_after_tasks = [t for t in tasks if t.status == "Pending Admin Review"]
    unassigned_reports = [
        r for r in reports
        if r.task is None and r.status in {"Verified by AI", "Submitted"} and r.ai_label != "clean"
    ]

    ward_rankings = []
    for w in wards:
        latest = w.latest_score()
        score_val = latest.score if latest else 100.0
        ward_rankings.append({
            "ward": w,
            "score": score_val,
            "latest": latest,
            "band": get_score_band(score_val),
            "open_count": w.reports.filter(Report.status != "Resolved").count(),
            "total_count": w.reports.count(),
        })
    ward_rankings.sort(key=lambda x: x["score"], reverse=True)

    avg_ci = (
        round(sum(x["score"] for x in ward_rankings) / len(ward_rankings), 1)
        if ward_rankings
        else 100.0
    )

    return render_template(
        "admin.html",
        wards=wards,
        workers=workers,
        users=users,
        reports=reports,
        tasks=tasks,
        hotspots=hotspots,
        low_conf_reports=low_conf_reports,
        pending_after_tasks=pending_after_tasks,
        unassigned_reports=unassigned_reports,
        ward_rankings=ward_rankings,
        avg_ci=avg_ci,
        city_band=get_score_band(avg_ci),
        model_status=get_model_status(),
    )
