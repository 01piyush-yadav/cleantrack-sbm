from datetime import timedelta
import json
import os
import random
from PIL import Image, ImageDraw

from contextlib import nullcontext
from flask import current_app, has_app_context
from ai.scoring import compute_ward_scores, detect_hotspots
from models import Hotspot, Notification, Report, Task, User, Ward, WardScore, db, utcnow


def _make_sample_image(upload_dir: str, filename: str, kind: str) -> str:
    """Generate a lightweight realistic synthetic JPG in static/uploads/ for demo data."""
    os.makedirs(upload_dir, exist_ok=True)
    path = os.path.join(upload_dir, filename)
    img = Image.new("RGB", (320, 240), (210, 218, 222))
    draw = ImageDraw.Draw(img)

    # Sky & pavement base
    draw.rectangle([0, 0, 320, 95], fill=(165, 205, 235))
    draw.rectangle([0, 95, 320, 240], fill=(135, 140, 145))

    rng = random.Random(filename)
    if kind == "clean":
        # Clean paved street with green roadside strip
        draw.rectangle([0, 95, 320, 120], fill=(72, 148, 86))
        for x in range(15, 310, 48):
            draw.rectangle([x, 170, x + 26, 178], fill=(235, 235, 235))
    elif kind == "litter":
        for _ in range(38):
            x = rng.randint(25, 290)
            y = rng.randint(120, 225)
            col = rng.choice([(235, 225, 180), (200, 75, 65), (70, 140, 210), (110, 85, 60)])
            draw.rectangle([x, y, x + rng.randint(6, 16), y + rng.randint(4, 12)], fill=col)
    elif kind == "overflowing_bin":
        draw.rectangle([115, 85, 205, 205], fill=(28, 120, 80), outline=(15, 60, 40), width=3)
        for _ in range(28):
            x = rng.randint(105, 215)
            y = rng.randint(68, 115)
            col = rng.choice([(220, 210, 160), (160, 110, 70), (210, 90, 80)])
            draw.ellipse([x, y, x + 14, y + 12], fill=col)
    elif kind == "garbage_dump":
        draw.polygon([(40, 220), (110, 125), (215, 118), (285, 220)], fill=(92, 70, 50))
        for _ in range(50):
            x = rng.randint(55, 265)
            y = rng.randint(125, 218)
            col = rng.choice([(70, 52, 38), (185, 165, 125), (45, 45, 48), (150, 75, 55)])
            draw.rectangle([x, y, x + rng.randint(8, 22), y + rng.randint(6, 16)], fill=col)
    else:
        # Low-contrast blurry/ambiguous scene
        draw.rectangle([0, 95, 320, 240], fill=(120, 118, 114))
        for _ in range(14):
            x = rng.randint(60, 240)
            y = rng.randint(110, 200)
            draw.ellipse([x, y, x + 22, y + 16], fill=(138, 132, 124))

    img.save(path, format="JPEG", quality=85)
    return f"/static/uploads/{filename}"


def _poly(min_lng: float, min_lat: float, max_lng: float, max_lat: float) -> str:
    return json.dumps(
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [min_lng, min_lat],
                    [max_lng, min_lat],
                    [max_lng, max_lat],
                    [min_lng, max_lat],
                    [min_lng, min_lat],
                ]
            ],
        }
    )


def seed_database(reset: bool = True, app=None):
    if app is None and not has_app_context():
        from app import create_app
        app = create_app()
    ctx = app.app_context() if (app is not None and not has_app_context()) else nullcontext()
    with ctx:
        target_app = app or current_app
        if reset:
            db.drop_all()
            db.create_all()
        elif User.query.first() is not None:
            print("Database already contains data. Run with reset=True to reseed.")
            return

        now = utcnow()
        upload_dir = target_app.config["UPLOAD_FOLDER"]

        # 1. Users
        citizen1 = User(name="Aarav Kumar", email="citizen@cleantrack.in", role="citizen", phone="+91-9835011223")
        citizen1.set_password("Citizen@123")
        citizen2 = User(name="Priya Sharma", email="priya@cleantrack.in", role="citizen", phone="+91-9835044556")
        citizen2.set_password("Citizen@123")

        worker1 = User(name="Ramesh Paswan", email="worker@cleantrack.in", role="worker", phone="+91-9431077889")
        worker1.set_password("Worker@123")
        worker2 = User(name="Suresh Yadav", email="worker2@cleantrack.in", role="worker", phone="+91-9431099001")
        worker2.set_password("Worker@123")

        admin = User(name="Dr. Ananya Verma", email="admin@cleantrack.in", role="admin", phone="+91-9122001122")
        admin.set_password("Admin@123")

        db.session.add_all([citizen1, citizen2, worker1, worker2, admin])
        db.session.flush()

        # 2. Sample Patna Wards around NIT Patna / Ashok Rajpath
        wards = [
            Ward(
                name="NIT Patna & Ashok Rajpath",
                city="Patna",
                population=34500,
                boundary=_poly(85.166, 25.616, 85.180, 25.626),
            ),
            Ward(
                name="Mahendru",
                city="Patna",
                population=29800,
                boundary=_poly(85.156, 25.616, 85.166, 25.626),
            ),
            Ward(
                name="Pirbahore & PMCH",
                city="Patna",
                population=41200,
                boundary=_poly(85.146, 25.616, 85.156, 25.626),
            ),
            Ward(
                name="Gandhi Maidan",
                city="Patna",
                population=36000,
                boundary=_poly(85.134, 25.612, 85.146, 25.625),
            ),
            Ward(
                name="Rajendra Nagar",
                city="Patna",
                population=44000,
                boundary=_poly(85.162, 25.602, 85.179, 25.616),
            ),
            Ward(
                name="Kankarbagh",
                city="Patna",
                population=52000,
                boundary=_poly(85.145, 25.596, 85.162, 25.612),
            ),
        ]
        db.session.add_all(wards)
        db.session.flush()
        w_nit, w_mah, w_pir, w_gm, w_raj, w_kan = wards

        # 3. Synthetic Images
        img_clean = _make_sample_image(upload_dir, "seed_clean_street.jpg", "clean")
        img_after = _make_sample_image(upload_dir, "seed_after_clean.jpg", "clean")
        img_litter = _make_sample_image(upload_dir, "seed_litter_road.jpg", "litter")
        img_bin = _make_sample_image(upload_dir, "seed_overflow_bin.jpg", "overflowing_bin")
        img_dump = _make_sample_image(upload_dir, "seed_garbage_dump.jpg", "garbage_dump")
        img_uncertain = _make_sample_image(upload_dir, "seed_uncertain_blur.jpg", "uncertain")

        # 4. Sample Reports (including 2 tight DBSCAN clusters + various statuses)
        sample_specs = [
            # Cluster 1: NIT Patna Main Gate / Ashok Rajpath (~30-60m apart)
            (citizen1, w_nit, img_dump, 25.6207, 85.1720, "garbage_dump", "Pile near NIT Patna Main Gate, Ashok Rajpath", "garbage_dump", 0.91, "Assigned", 1),
            (citizen2, w_nit, img_bin, 25.6209, 85.1723, "overflowing_bin", "Overflowing municipal bin opposite NIT Gate", "overflowing_bin", 0.87, "In Progress", 2),
            (citizen1, w_nit, img_litter, 25.6205, 85.1718, "litter", "Plastic waste scattered along Ashok Rajpath footpath", "litter", 0.84, "Verified by AI", 3),
            (citizen2, w_nit, img_dump, 25.6208, 85.1722, "garbage_dump", "Morning waste dump beside bus shelter", "garbage_dump", 0.89, "Verified by AI", 4),

            # Cluster 2: Mahendru Ghat Crossing (~40-70m apart)
            (citizen1, w_mah, img_bin, 25.6202, 85.1610, "overflowing_bin", "Mahendru crossing bin overflowing onto lane", "overflowing_bin", 0.88, "Assigned", 2),
            (citizen2, w_mah, img_litter, 25.6204, 85.1613, "litter", "Market litter near Mahendru vegetable stalls", "litter", 0.81, "Verified by AI", 5),
            (citizen1, w_mah, img_dump, 25.6200, 85.1608, "garbage_dump", "Uncollected waste heap near Mahendru post office", "garbage_dump", 0.90, "Resolved", 6),

            # Low-confidence report needing Admin review
            (citizen1, w_pir, img_uncertain, 25.6201, 85.1510, "litter", "Blurry evening photo near PMCH gate", "litter", 0.52, "Submitted", 1),

            # Resolved / Clean reports across other wards for rich Cleanliness Index spread
            (citizen2, w_gm, img_clean, 25.6192, 85.1412, "clean", "Gandhi Maidan East walkway morning inspection", "clean", 0.94, "Resolved", 1),
            (citizen1, w_gm, img_litter, 25.6185, 85.1422, "litter", "Paper cups near Gandhi Maidan Gate 4", "litter", 0.79, "Resolved", 3),
            (citizen2, w_raj, img_clean, 25.6085, 85.1710, "clean", "Rajendra Nagar Sector 2 clean stretch", "clean", 0.92, "Resolved", 2),
            (citizen1, w_raj, img_bin, 25.6095, 85.1690, "overflowing_bin", "Bin cleared near Rajendra Nagar Terminal", "overflowing_bin", 0.82, "Resolved", 4),
            (citizen2, w_kan, img_clean, 25.6030, 85.1540, "clean", "Kankarbagh Main Road swept cleanly", "clean", 0.95, "Resolved", 2),
            (citizen1, w_pir, img_bin, 25.6195, 85.1532, "overflowing_bin", "Hospital road corner bin needs pickup", "overflowing_bin", 0.86, "Assigned", 1),
        ]

        reports = []
        for idx, spec in enumerate(sample_specs):
            u, ward, img_p, lat, lng, cat, desc, ai_lbl, ai_conf, status, days_ago = spec
            rep = Report(
                user_id=u.id,
                ward_id=ward.id,
                image_path=img_p,
                lat=lat,
                lng=lng,
                category=cat,
                description=desc,
                ai_label=ai_lbl,
                ai_confidence=ai_conf,
                status=status,
                created_at=now - timedelta(days=days_ago, hours=idx % 8),
            )
            db.session.add(rep)
            reports.append(rep)
        db.session.flush()

        # 5. Tasks for Assigned / In Progress / Resolved reports
        t1 = Task(
            report_id=reports[0].id,
            assigned_to=worker1.id,
            priority="Critical",
            status="Assigned",
            due_at=now + timedelta(hours=12),
            created_at=now - timedelta(hours=6),
        )
        t2 = Task(
            report_id=reports[1].id,
            assigned_to=worker1.id,
            priority="High",
            status="In Progress",
            due_at=now + timedelta(hours=18),
            created_at=now - timedelta(days=1),
        )
        t3 = Task(
            report_id=reports[4].id,
            assigned_to=worker2.id,
            priority="High",
            status="Assigned",
            due_at=now + timedelta(hours=20),
            created_at=now - timedelta(days=1),
        )
        t4 = Task(
            report_id=reports[13].id,
            assigned_to=worker2.id,
            priority="Medium",
            status="Assigned",
            due_at=now + timedelta(hours=24),
            created_at=now - timedelta(hours=10),
        )
        # Resolved tasks within 48 hours
        t_res1 = Task(
            report_id=reports[6].id,
            assigned_to=worker1.id,
            priority="High",
            status="Completed",
            due_at=reports[6].created_at + timedelta(hours=24),
            after_image_path=img_after,
            ai_verified=True,
            remarks="Waste cleared and area disinfected.",
            created_at=reports[6].created_at + timedelta(hours=2),
            closed_at=reports[6].created_at + timedelta(hours=14),
        )
        t_res2 = Task(
            report_id=reports[9].id,
            assigned_to=worker2.id,
            priority="Low",
            status="Completed",
            due_at=reports[9].created_at + timedelta(hours=24),
            after_image_path=img_after,
            ai_verified=True,
            remarks="Swept footpath around Gate 4.",
            created_at=reports[9].created_at + timedelta(hours=1),
            closed_at=reports[9].created_at + timedelta(hours=9),
        )
        t_res3 = Task(
            report_id=reports[11].id,
            assigned_to=worker1.id,
            priority="Medium",
            status="Completed",
            due_at=reports[11].created_at + timedelta(hours=24),
            after_image_path=img_after,
            ai_verified=True,
            remarks="Emptied bin and washed surrounding area.",
            created_at=reports[11].created_at + timedelta(hours=3),
            closed_at=reports[11].created_at + timedelta(hours=16),
        )
        db.session.add_all([t1, t2, t3, t4, t_res1, t_res2, t_res3])

        # 6. Sample Notifications
        db.session.add_all(
            [
                Notification(
                    user_id=citizen1.id,
                    message=f"Report #{reports[0].id} (NIT Patna Main Gate) assigned to Sanitation Worker Ramesh Paswan.",
                ),
                Notification(
                    user_id=citizen1.id,
                    message=f"Report #{reports[6].id} resolved and AI-verified clean!",
                ),
                Notification(
                    user_id=worker1.id,
                    message=f"Critical task assigned: Clear garbage dump at NIT Patna Main Gate (Report #{reports[0].id}).",
                ),
                Notification(
                    user_id=admin.id,
                    message=f"Low-confidence AI prediction on Report #{reports[7].id} (52%). Needs manual review.",
                ),
            ]
        )

        db.session.commit()

        # 7. Compute 7-day Cleanliness Index & DBSCAN Hotspots
        scores = compute_ward_scores(db.session)
        hotspots = detect_hotspots(db.session)
        print(f"Seeded {len(wards)} Patna wards, {len(reports)} reports, {len(scores)} ward scores, {len(hotspots)} DBSCAN hotspots.")


if __name__ == "__main__":
    seed_database(reset=True)
