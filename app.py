# ========== IMPORTS ==========
from flask import Flask, request, jsonify, session, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from werkzeug.security import generate_password_hash as hash_pw, check_password_hash as check_pw
from datetime import date, timedelta
from sqlalchemy.orm import joinedload
import os, random, logging

# ========== APP INITIALIZATION ==========
app = Flask(__name__, static_folder='static', static_url_path='')
app.secret_key = 'YOUR_SECRET_KEY'  # TODO: Change in production!
logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger(__name__)

# Enable CORS for frontend (React/Vue typically on these ports)
CORS(app, supports_credentials=True, origins=["http://localhost:3000", "http://localhost:5173"])

# Security & database configuration
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=3600,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_DATABASE_URI='sqlite:///' + os.path.join(os.path.abspath(os.path.dirname(__file__)), 'habittracker.db')
)

db = SQLAlchemy(app)


# ========== DATABASE MODELS ==========

class User(db.Model):
    """User authentication model"""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    habits = db.relationship('Habit', backref='user', lazy=True)


class Habit(db.Model):
    """Trackable habit model"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    checkins = db.relationship('HabitCheckin', backref='habit', lazy=True, cascade="all, delete-orphan",
                               passive_deletes=True)


class HabitCheckin(db.Model):
    """Daily habit completion record with optional mood"""
    id = db.Column(db.Integer, primary_key=True)
    habit_id = db.Column(db.Integer, db.ForeignKey('habit.id', ondelete='CASCADE'), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    mood_rating = db.Column(db.Integer)
    __table_args__ = (db.UniqueConstraint('habit_id', 'date', name='unique_habit_date'),)


with app.app_context():
    db.create_all()


# ========== AUTHENTICATION & HELPERS ==========

def auth_required(f):
    """Decorator to protect routes - requires logged-in user"""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Not authenticated'}), 401
        return f(*args, **kwargs)

    return decorated


@app.teardown_appcontext
def shutdown_session(exception=None):
    db.session.remove()


def calc_streak(checkins):
    """Calculate consecutive days streak"""
    if not checkins:
        return 0
    dates = sorted([c.date for c in checkins], reverse=True)
    today = date.today()
    if dates[0] < today - timedelta(days=1):
        return 0
    expected = today if dates[0] == today else today - timedelta(days=1)
    streak = 0
    for d in dates:
        if d == expected:
            streak += 1
            expected = d - timedelta(days=1)
        else:
            break
    return streak


def calc_weekly_avg(checkins):
    """Calculate average check-ins per week"""
    if not checkins:
        return 0.0
    dates = [c.date for c in checkins]
    days = (max(dates) - min(dates)).days + 1
    if days == 0:
        return 0.0
    return round(len(checkins) / (days / 7.0), 2)


def get_msg(s):
    """Generate motivational message based on streak length"""
    msgs = {
        0: ["Every journey begins with a single step. Start today!", "Today is a perfect day to begin your streak!",
            "You've got this! Take the first step now."],
        7: [f"Great start! You're on day {s}. Keep it going!", f"You're building momentum! {s} days strong!",
            f"Fantastic! {s} days down. Keep up the great work!"],
        30: [f"Impressive! {s} days in a row! You're unstoppable!", f"Amazing dedication! {s} consecutive days!",
             f"You're crushing it! {s} days strong!"],
        100: [f"Legendary! {s} days! You're an inspiration!",
              f"Incredible! {s} days of consistency! Keep being awesome!",
              f"Phenomenal achievement! {s} days and counting!"]
    }
    tier = 0 if s == 0 else 7 if s < 7 else 30 if s < 30 else 100
    return random.choice(msgs[tier])


# ========== API ENDPOINTS ==========

# --- Authentication Endpoints ---

@app.route('/api/register', methods=['POST'])
def register():
    """Register new user"""
    data = request.get_json()
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({'error': 'Username and password required'}), 400
    if User.query.filter_by(username=data['username']).first():
        return jsonify({'error': 'Username already exists'}), 409
    try:
        db.session.add(User(username=data['username'], password=hash_pw(data['password'])))
        db.session.commit()
        return jsonify({'message': 'User registered'}), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"Registration error: {e}")
        return jsonify({'error': 'Database error'}), 500


@app.route('/api/login', methods=['POST'])
def login():
    """Authenticate user"""
    data = request.get_json()
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({'error': 'Username and password required'}), 400
    user = User.query.filter_by(username=data['username']).first()
    if not user or not check_pw(user.password, data['password']):
        return jsonify({'error': 'Invalid credentials'}), 401
    session['user_id'] = user.id
    return jsonify({'message': 'Login successful'}), 200


@app.route('/api/logout', methods=['POST'])
@auth_required
def logout():
    session.pop('user_id', None)
    return jsonify({'message': 'Logged out'}), 200


# --- Habit CRUD Endpoints ---

@app.route('/api/habits', methods=['GET', 'POST'])
@auth_required
def habits_route():
    """GET: List all habits | POST: Create new habit"""
    if request.method == 'POST':
        data = request.get_json()
        if not data or not data.get('name'):
            return jsonify({'error': 'Habit name required'}), 400
        try:
            h = Habit(name=data['name'], user_id=session['user_id'])
            db.session.add(h)
            db.session.commit()
            return jsonify({'message': 'Habit created', 'habit': {'id': h.id, 'name': h.name}}), 201
        except Exception as e:
            db.session.rollback()
            logger.error(f"Create error: {e}")
            return jsonify({'error': 'Database error'}), 500

    # GET request
    habits = Habit.query.filter_by(user_id=session['user_id']).all()
    return jsonify([{'id': h.id, 'name': h.name} for h in habits]), 200


@app.route('/api/habits/<int:habit_id>', methods=['GET', 'PUT', 'DELETE'])
@auth_required
def habit_detail(habit_id):
    """GET: Get habit details | PUT: Update habit name | DELETE: Delete habit"""
    h = Habit.query.options(joinedload(Habit.checkins)).filter_by(id=habit_id, user_id=session['user_id']).first()
    if not h:
        return jsonify({'error': 'Habit not found'}), 404

    if request.method == 'GET':
        return jsonify({'id': h.id, 'name': h.name, 'total_checkins': len(h.checkins)}), 200
    elif request.method == 'PUT':
        data = request.get_json()
        if not data or not data.get('name'):
            return jsonify({'error': 'Habit name required'}), 400
        try:
            h.name = data['name']
            db.session.commit()
            return jsonify({'message': 'Habit updated'}), 200
        except Exception as e:
            db.session.rollback()
            logger.error(f"Update error: {e}")
            return jsonify({'error': 'Database error'}), 500
    else:  # DELETE
        try:
            db.session.delete(h)
            db.session.commit()
            return jsonify({'message': 'Habit deleted'}), 200
        except Exception as e:
            db.session.rollback()
            logger.error(f"Delete error: {e}")
            return jsonify({'error': 'Database error'}), 500


@app.route('/api/habits/<int:habit_id>/checkin', methods=['POST'])
@auth_required
def checkin(habit_id):
    """Record daily check-in"""
    h = Habit.query.filter_by(id=habit_id, user_id=session['user_id']).first()
    if not h:
        return jsonify({'error': 'Habit not found'}), 404

    data = request.get_json() or {}
    mood = data.get('mood_rating')
    if mood is not None and (not isinstance(mood, int) or mood < 1 or mood > 5):
        return jsonify({'error': 'Mood rating must be an integer between 1 and 5'}), 400

    today = date.today()
    if HabitCheckin.query.filter_by(habit_id=h.id, date=today).first():
        return jsonify({'error': 'Already checked in today'}), 409

    try:
        db.session.add(HabitCheckin(habit_id=h.id, date=today, mood_rating=mood))
        db.session.commit()
        return jsonify({'message': f'Checked in for {h.name}'}), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"Checkin error: {e}")
        return jsonify({'error': 'Database error'}), 500


# --- Analytics Endpoints ---

@app.route('/api/progress', methods=['GET'])
@auth_required
def progress():
    """Get detailed progress for all habits"""
    habits = Habit.query.options(joinedload(Habit.checkins)).filter_by(user_id=session['user_id']).all()
    result = []
    for h in habits:
        result.append({
            'id': h.id,
            'name': h.name,
            'checkins': [{'date': c.date.isoformat(), 'mood': c.mood_rating} for c in h.checkins],
            'current_streak': calc_streak(h.checkins),
            'weekly_average': calc_weekly_avg(h.checkins)
        })
    return jsonify(result), 200


@app.route('/api/analytics', methods=['GET'])
@auth_required
def analytics():
    """Get aggregated analytics"""
    habits = Habit.query.options(joinedload(Habit.checkins)).filter_by(user_id=session['user_id']).all()
    result = []
    for h in habits:
        mood_ratings = [c.mood_rating for c in h.checkins if c.mood_rating]
        avg_mood = round(sum(mood_ratings) / len(mood_ratings), 2) if mood_ratings else None
        result.append({
            'habit_id': h.id,
            'habit_name': h.name,
            'total_checkins': len(h.checkins),
            'current_streak': calc_streak(h.checkins),
            'weekly_average': calc_weekly_avg(h.checkins),
            'average_mood': avg_mood
        })
    return jsonify(result), 200


@app.route('/api/habits/<int:habit_id>/calendar', methods=['GET'])
@auth_required
def calendar(habit_id):
    """Get calendar view of habit check-ins"""
    h = Habit.query.options(joinedload(Habit.checkins)).filter_by(id=habit_id, user_id=session['user_id']).first()
    if not h:
        return jsonify({'error': 'Habit not found'}), 404
    return jsonify({
        'habit_id': h.id,
        'habit_name': h.name,
        'checkins': {c.date.isoformat(): c.mood_rating for c in h.checkins}
    }), 200


@app.route('/api/motivation/<int:habit_id>', methods=['GET'])
@auth_required
def motivation(habit_id):
    """Get motivational message"""
    h = Habit.query.options(joinedload(Habit.checkins)).filter_by(id=habit_id, user_id=session['user_id']).first()
    if not h:
        return jsonify({'error': 'Habit not found'}), 404
    s = calc_streak(h.checkins)
    return jsonify({'habit': h.name, 'streak': s, 'message': get_msg(s)}), 200


# ========== SERVE REACT FRONTEND ==========

@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_frontend(path):
    """Serve React frontend for all routes (SPA routing)"""
    static_folder = app.static_folder or 'static'
    if path and os.path.exists(os.path.join(static_folder, path)):
        return send_from_directory(static_folder, path)
    return send_from_directory(static_folder, 'index.html')


# ========== RUN APPLICATION ==========

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
