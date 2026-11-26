import os
from flask import Flask, jsonify, render_template, request
from flask_login import LoginManager
from flask_wtf.csrf import CSRFError, CSRFProtect

from ai.scoring import get_score_band
from config import Config
from models import User, db
from routes import api_bp, auth_bp, main_bp

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login_page"
login_manager.login_message_category = "info"


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_helpers():
        return {"get_score_band": get_score_band}

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": f"CSRF validation failed: {err.description}"}), 400
        return render_template("error.html", code=400, message=f"Security token expired or missing: {err.description}"), 400

    @app.errorhandler(403)
    def handle_forbidden(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Forbidden: you do not have permission for this resource."}), 403
        return render_template("error.html", code=403, message="Access denied for your current user role."), 403

    @app.errorhandler(404)
    def handle_not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found."}), 404
        return render_template("error.html", code=404, message="The requested page could not be found."), 404

    @app.errorhandler(413)
    def handle_file_too_large(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Uploaded file exceeds 5 MB limit."}), 413
        return render_template("error.html", code=413, message="Uploaded image exceeds the 5 MB size limit."), 413

    with app.app_context():
        db.create_all()
        if app.config.get("AUTO_SEED") and User.query.first() is None:
            from seed import seed_database
            seed_database(reset=False, app=app)

    return app


app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=os.environ.get("FLASK_DEBUG", "1") == "1", host=host, port=port)
