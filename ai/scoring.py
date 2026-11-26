from datetime import timedelta
import json
import math
import numpy as np
from sklearn.cluster import DBSCAN

from models import Hotspot, Report, Task, Ward, WardScore, utcnow

EARTH_RADIUS_KM = 6371.0
DBSCAN_EPS_RAD = 0.1 / EARTH_RADIUS_KM  # ~100 metres
DBSCAN_MIN_SAMPLES = 3


def get_score_band(score: float) -> dict:
    """Map numeric Cleanliness Index (0-100) to accessible colour + text bands."""
    if score >= 80:
        return {
            "label": "Clean",
            "color_name": "Green",
            "hex": "#15803d",
            "bg": "#dcfce7",
            "badge_class": "band-clean",
            "symbol": "●",
        }
    if score >= 60:
        return {
            "label": "Moderate",
            "color_name": "Yellow",
            "hex": "#a16207",
            "bg": "#fef9c3",
            "badge_class": "band-moderate",
            "symbol": "▲",
        }
    if score >= 40:
        return {
            "label": "Poor",
            "color_name": "Orange",
            "hex": "#c2410c",
            "bg": "#ffedd5",
            "badge_class": "band-poor",
            "symbol": "◆",
        }
    return {
        "label": "Critical",
        "color_name": "Red",
        "hex": "#b91c1c",
        "bg": "#fee2e2",
        "badge_class": "band-critical",
        "symbol": "■",
    }


def _point_in_ring(lng: float, lat: float, ring: list) -> bool:
    """Ray-casting algorithm for point-in-polygon check on [lng, lat] GeoJSON ring."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _polygon_centroid(ring: list) -> tuple[float, float]:
    if not ring:
        return 25.6207, 85.1720
    avg_lng = sum(p[0] for p in ring) / len(ring)
    avg_lat = sum(p[1] for p in ring) / len(ring)
    return avg_lat, avg_lng


def find_ward_for_point(db_session, lat: float, lng: float) -> Ward | None:
    """Find the Ward whose GeoJSON polygon contains (lat, lng), or nearest ward centroid."""
    wards = db_session.query(Ward).all()
    if not wards:
        return None

    nearest_ward = None
    nearest_dist = float("inf")

    for ward in wards:
        try:
            geo = json.loads(ward.boundary)
        except Exception:
            continue

        geometry = geo.get("geometry", geo) if isinstance(geo, dict) else {}
        gtype = geometry.get("type")
        coords = geometry.get("coordinates", [])

        rings = []
        if gtype == "Polygon" and coords:
            rings = [coords[0]]
        elif gtype == "MultiPolygon" and coords:
            rings = [poly[0] for poly in coords if poly]

        for ring in rings:
            if _point_in_ring(lng, lat, ring):
                return ward
            c_lat, c_lng = _polygon_centroid(ring)
            dist = (c_lat - lat) ** 2 + (c_lng - lng) ** 2
            if dist < nearest_dist:
                nearest_dist = dist
                nearest_ward = ward

    return nearest_ward


def compute_ward_scores(db_session, capacity: int = 20) -> list[WardScore]:
    """
    Compute 0-100 Cleanliness Index per ward over the last 7 days:
      - ImageScore = 100 * (1 - avg_problem_probability)
      - ComplaintScore = 100 * (1 - min(1, open_complaints / capacity))
      - ResolutionScore = % of closed tasks resolved within 48 hours (100 if 0 closed tasks)
      - CI = round(0.5 * ImageScore + 0.3 * ComplaintScore + 0.2 * ResolutionScore, 1)
    """
    now = utcnow()
    seven_days_ago = now - timedelta(days=7)
    wards = db_session.query(Ward).all()
    results = []

    for ward in wards:
        recent_reports = (
            db_session.query(Report)
            .filter(Report.ward_id == ward.id, Report.created_at >= seven_days_ago)
            .all()
        )

        # 1. ImageScore
        if recent_reports:
            prob_values = []
            for rep in recent_reports:
                conf = rep.ai_confidence if rep.ai_confidence is not None else 0.75
                if rep.ai_label == "clean":
                    prob_values.append(max(0.0, min(1.0, 1.0 - conf)))
                else:
                    prob_values.append(max(0.0, min(1.0, conf)))
            avg_problem_prob = sum(prob_values) / len(prob_values)
        else:
            avg_problem_prob = 0.0
        image_score = round(100.0 * (1.0 - avg_problem_prob), 1)

        # 2. ComplaintScore (open problem complaints over last 7 days)
        open_complaints = sum(
            1
            for rep in recent_reports
            if rep.status != "Resolved" and rep.ai_label != "clean"
        )
        complaint_score = round(100.0 * (1.0 - min(1.0, open_complaints / float(max(1, capacity)))), 1)

        # 3. ResolutionScore (% of closed tasks in ward within last 7 days resolved <= 48h)
        closed_tasks = (
            db_session.query(Task)
            .join(Report, Task.report_id == Report.id)
            .filter(
                Report.ward_id == ward.id,
                Task.status == "Completed",
                Task.closed_at.isnot(None),
                Task.closed_at >= seven_days_ago,
            )
            .all()
        )
        if not closed_tasks:
            resolution_score = 100.0
        else:
            on_time = 0
            for task in closed_tasks:
                start_time = task.report.created_at if task.report else task.created_at
                if start_time and task.closed_at:
                    elapsed_hours = (task.closed_at - start_time).total_seconds() / 3600.0
                    if elapsed_hours <= 48.0:
                        on_time += 1
            resolution_score = round(100.0 * (on_time / len(closed_tasks)), 1)

        ci = round(0.5 * image_score + 0.3 * complaint_score + 0.2 * resolution_score, 1)

        ws = WardScore(
            ward_id=ward.id,
            score=ci,
            image_score=image_score,
            complaint_score=complaint_score,
            resolution_score=resolution_score,
            computed_at=now,
        )
        db_session.add(ws)
        results.append(ws)

    db_session.commit()
    return results


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * 1000.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def detect_hotspots(db_session) -> list[Hotspot]:
    """
    Use sklearn.cluster.DBSCAN with metric='haversine', eps=0.1/6371.0 (~100m),
    min_samples=3 on problem reports from the last 30 days.
    """
    now = utcnow()
    thirty_days_ago = now - timedelta(days=30)

    problem_reports = (
        db_session.query(Report)
        .filter(
            Report.created_at >= thirty_days_ago,
            Report.ai_label != "clean",
        )
        .all()
    )

    # Refresh current hotspot snapshot
    db_session.query(Hotspot).delete()

    if len(problem_reports) < DBSCAN_MIN_SAMPLES:
        db_session.commit()
        return []

    coords_deg = np.array([[r.lat, r.lng] for r in problem_reports], dtype=np.float64)
    coords_rad = np.radians(coords_deg)

    clustering = DBSCAN(
        eps=DBSCAN_EPS_RAD,
        min_samples=DBSCAN_MIN_SAMPLES,
        metric="haversine",
    ).fit(coords_rad)

    labels = clustering.labels_
    unique_labels = [lbl for lbl in set(labels) if lbl != -1]
    saved_hotspots = []

    for lbl in sorted(unique_labels):
        pts = coords_deg[labels == lbl]
        centre_lat = float(np.mean(pts[:, 0]))
        centre_lng = float(np.mean(pts[:, 1]))
        max_dist = max(
            _haversine_meters(centre_lat, centre_lng, float(p[0]), float(p[1])) for p in pts
        )
        radius_m = round(max(60.0, max_dist + 25.0), 1)
        hotspot = Hotspot(
            centre_lat=round(centre_lat, 6),
            centre_lng=round(centre_lng, 6),
            radius_m=radius_m,
            report_count=int(len(pts)),
            detected_at=now,
        )
        db_session.add(hotspot)
        saved_hotspots.append(hotspot)

    db_session.commit()
    return saved_hotspots
