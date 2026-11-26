<<<<<<< HEAD
# CleanTrack: AI-Based Area Cleanliness Monitoring System (Swachh Bharat Mission)

CleanTrack is a full-stack, mobile-first web application built with **Flask**, **SQLAlchemy**, **Leaflet.js**, **Chart.js**, **scikit-learn (DBSCAN)**, and **MobileNetV2 (Keras/TensorFlow + CV fallback)** to monitor urban ward cleanliness, verify citizen waste reports, coordinate sanitation workers, and compute real-time Cleanliness Index scores.

## Project Structure

```text
cleantrack/
├── app.py                  # Flask application factory, CSRF, Flask-Login, error handlers
├── config.py               # App configuration (SQLite default, PostgreSQL via DATABASE_URL)
├── models.py               # SQLAlchemy models (users, wards, reports, tasks, ward_scores, hotspots, notifications)
├── seed.py                 # Populates Patna wards (NIT Patna / Ashok Rajpath), demo accounts, sample reports & hotspots
├── requirements.txt        # Python dependencies
├── ai/
│   ├── __init__.py
│   ├── classify.py         # MobileNetV2 4-class classifier + out-of-the-box CV heuristic fallback
│   ├── scoring.py          # 0-100 Cleanliness Index formula & DBSCAN haversine hotspot detection
│   └── train_model.py      # Optional MobileNetV2 transfer learning script -> ai/cleantrack_model.keras
├── routes/
│   ├── __init__.py
│   ├── auth.py             # Login, registration, logout & /api/auth/* endpoints
│   ├── main.py             # Page routes (/, /leaderboard, /report, /my-reports, /worker, /admin)
│   ├── api.py              # REST APIs, CSV/PDF export, admin review & task resolution endpoints
│   └── utils.py            # RBAC decorators, 5MB JPG/PNG image validation, notifications
├── static/
│   ├── css/styles.css      # Responsive, colour-blind accessible UI styling
│   ├── js/
│   │   ├── app.js          # CSRF-aware fetch helper & toasts
│   │   ├── map.js          # Live Leaflet map (Ward GeoJSON, DBSCAN hotspots, report markers)
│   │   ├── report.js       # Browser GPS capture, pin drop, photo preview & submission
│   │   └── admin.js        # Chart.js trends (7/30/90d), ward drill-down, task dispatch & reviews
│   └── uploads/            # Validated uploaded photos & seeded sample images
```

## Quick Start (Local Setup)

1. **Create and activate a virtual environment (recommended):**
   ```bash
   cd cleantrack
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
   *(Optional)* To enable native TensorFlow/Keras MobileNetV2 inference and OpenCV edge detection:
   ```bash
   pip install tensorflow opencv-python-headless
   ```
   If `ai/cleantrack_model.keras` is not present, CleanTrack automatically uses its deterministic Pillow/NumPy/OpenCV visual feature fallback so the entire app works immediately out of the box.

3. **Seed the database (Patna wards, demo users, sample reports & DBSCAN hotspots):**
   ```bash
   python seed.py
   ```

4. **Run the Flask server:**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

## Seeded Demo Credentials

| Role | Email | Password |
| :--- | :--- | :--- |
| **Citizen** | `citizen@cleantrack.in` | `Citizen@123` |
| **Sanitation Worker** | `worker@cleantrack.in` | `Worker@123` |
| **Admin / Municipal Officer** | `admin@cleantrack.in` | `Admin@123` |

## Switching to PostgreSQL

Set the `DATABASE_URL` environment variable before starting the app:
```bash
export DATABASE_URL="postgresql://username:password@localhost:5432/cleantrack"
```
=======
# cleantrack-sbm
>>>>>>> a398c1343863089c8b53d9aa35e4ceba5a75858b
