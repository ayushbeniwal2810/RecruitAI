import os
from datetime import datetime
from flask import Flask, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from config import Config
from models import Application, Candidate, db

from routes.auth import auth_bp
from routes.recruiter import recruiter_bp
from routes.candidate import candidate_bp
from routes.dashboard import dashboard_bp


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    allowed_origins = os.getenv('CORS_ORIGINS', '*')
    origins = [origin.strip() for origin in allowed_origins.split(',') if origin.strip()]
    CORS(app, resources={r"/api/*": {"origins": origins}}, supports_credentials=True)
    db.init_app(app)
    JWTManager(app)

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(recruiter_bp, url_prefix='/api/recruiter')
    app.register_blueprint(candidate_bp, url_prefix='/api/candidate')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')

    with app.app_context():
        db.create_all()
        legacy_candidates = Candidate.query.filter(
            Candidate.applied_jd_id.isnot(None)
        ).all()
        migrated = False
        legacy_statuses = {
            'Pending': 'applied',
            'Shortlisted': 'shortlisted',
            'Rejected': 'rejected',
        }
        for candidate in legacy_candidates:
            existing = Application.query.filter_by(
                candidate_id=candidate.candidate_id,
                jd_id=candidate.applied_jd_id,
            ).first()
            if existing:
                continue
            db.session.add(Application(
                candidate_id=candidate.candidate_id,
                jd_id=candidate.applied_jd_id,
                status=legacy_statuses.get(candidate.status, 'applied'),
                match_score=candidate.match_score,
                created_at=candidate.uploaded_at or datetime.utcnow(),
                updated_at=candidate.uploaded_at or datetime.utcnow(),
            ))
            migrated = True
        if migrated:
            db.session.commit()
        print('✅ All database tables created successfully.')

    @app.route('/api/health')
    def health():
        return {'status': 'ok', 'message': 'RecruitAI backend is running 🚀'}

    @app.route('/uploads/<path:filename>')
    def uploaded_files(filename):
        upload_root = os.path.join(app.root_path, 'uploads')
        return send_from_directory(upload_root, filename)

    return app


app = create_app()


if __name__ == '__main__':
    print('🚀 Starting RecruitAI backend on http://localhost:5000')
    app.run(debug=True, port=5000)