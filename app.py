import os
import sqlite3
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, g, send_from_directory
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'nextgen-eduhub-super-secret'
DATABASE = 'eduhub.db'

UPLOAD_FOLDER = os.path.join('static', 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin):
    def __init__(self, id, name, email, role, parent_id=None, xp=0, streak=1):
        self.id = id
        self.name = name
        self.email = email
        self.role = role
        self.parent_id = parent_id
        self.xp = xp
        self.streak = streak

@login_manager.user_loader
def load_user(user_id):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM users WHERE id = ?', (user_id,))
    row = cur.fetchone()
    if row:
        return User(row['id'], row['name'], row['email'], row['role'], row['parent_id'], row['xp'], row['streak'])
    return None

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        cur = db.cursor()
        
        # 1. Advanced Users Table (with parent-child relationship)
        cur.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            parent_id INTEGER,
            xp INTEGER DEFAULT 0,
            streak INTEGER DEFAULT 1,
            FOREIGN KEY(parent_id) REFERENCES users(id)
        )''')

        # 2. Relational Quiz Results
        cur.execute('''CREATE TABLE IF NOT EXISTS quiz_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            chapter TEXT NOT NULL,
            score INTEGER NOT NULL,
            total_questions INTEGER NOT NULL,
            xp_earned INTEGER NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(student_id) REFERENCES users(id)
        )''')

        cur.execute('''CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            file_path TEXT NOT NULL,
            teacher_id INTEGER NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )''')

        # Seeding relational data if empty
        cur.execute('SELECT COUNT(*) FROM users')
        if cur.fetchone()[0] == 0:
            pw = generate_password_hash('password123')
            # Create Teacher
            cur.execute("INSERT INTO users (name, email, password_hash, role) VALUES ('Prof. Sharma', 'teacher@eduhub.com', ?, 'teacher')", (pw,))
            teacher_id = cur.lastrowid
            # Create Parent
            cur.execute("INSERT INTO users (name, email, password_hash, role) VALUES ('Mr. Patel', 'parent@eduhub.com', ?, 'parent')", (pw,))
            parent_id = cur.lastrowid
            # Create Student linked to Parent
            cur.execute("INSERT INTO users (name, email, password_hash, role, parent_id, xp, streak) VALUES ('Alex Patel', 'student@eduhub.com', ?, 'student', ?, 1250, 5)", (pw, parent_id))
            student_id = cur.lastrowid
            
            # Seed Quiz Data linked to Student ID
            cur.execute("INSERT INTO quiz_results (student_id, subject, chapter, score, total_questions, xp_earned) VALUES (?, 'Science', 'Photosynthesis', 4, 5, 200)", (student_id,))

        db.commit()

# --- ROUTES & APIs ---
@app.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for(current_user.role))
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        db = get_db()
        cur = db.cursor()
        cur.execute('SELECT * FROM users WHERE email = ?', (request.form.get('email'),))
        row = cur.fetchone()
        if row and check_password_hash(row['password_hash'], request.form.get('password')):
            login_user(User(row['id'], row['name'], row['email'], row['role'], row['parent_id'], row['xp'], row['streak']))
            return redirect(url_for(row['role']))
        flash('Invalid credentials.', 'error')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        pw = generate_password_hash(request.form.get('password'))
        db = get_db()
        cur = db.cursor()
        try:
            cur.execute('INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)', 
                        (request.form.get('name'), request.form.get('email'), pw, request.form.get('role')))
            db.commit()
            flash('Account created! Please log in.', 'success')
            return redirect(url_for('login'))
        except:
            flash('Email already exists.', 'error')
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))

# --- PORTALS ---
@app.route('/student')
@login_required
def student():
    if current_user.role != 'student': return redirect(url_for('home'))
    return render_template('student.html')

@app.route('/teacher')
@login_required
def teacher():
    if current_user.role != 'teacher': return redirect(url_for('home'))
    return render_template('teacher.html')

@app.route('/parent')
@login_required
def parent():
    if current_user.role != 'parent': return redirect(url_for('home'))
    return render_template('parent.html')

@app.route('/live')
@login_required
def live_class():
    return render_template('live_class.html')

# --- DATA APIs (Relational) ---
@app.route('/api/submit-quiz', methods=['POST'])
@login_required
def submit_quiz():
    data = request.json
    db = get_db()
    cur = db.cursor()
    cur.execute('INSERT INTO quiz_results (student_id, subject, chapter, score, total_questions, xp_earned) VALUES (?, ?, ?, ?, ?, ?)',
                (current_user.id, data['subject'], data['chapter'], data['score'], data['total_questions'], data['xp_earned']))
    cur.execute('UPDATE users SET xp = xp + ? WHERE id = ?', (data['xp_earned'], current_user.id))
    db.commit()
    return jsonify({'status': 'success'})

@app.route('/api/teacher-analytics')
@login_required
def teacher_analytics():
    db = get_db()
    cur = db.cursor()
    cur.execute('''SELECT u.name as student_name, q.subject, q.chapter, q.score, q.total_questions, q.xp_earned, q.timestamp 
                   FROM quiz_results q JOIN users u ON q.student_id = u.id ORDER BY q.timestamp DESC''')
    return jsonify([dict(r) for r in cur.fetchall()])

@app.route('/api/parent-insights')
@login_required
def parent_insights():
    db = get_db()
    cur = db.cursor()
    # ONLY fetch data for the child linked to this parent!
    cur.execute('''SELECT u.name as student_name, q.subject, q.chapter, q.score, q.total_questions, q.xp_earned 
                   FROM quiz_results q JOIN users u ON q.student_id = u.id 
                   WHERE u.parent_id = ? ORDER BY q.timestamp DESC LIMIT 1''', (current_user.id,))
    row = cur.fetchone()
    return jsonify(dict(row) if row else {})

@app.route('/api/upload-material', methods=['POST'])
@login_required
def upload_material():
    file = request.files['file']
    filename = secure_filename(file.filename)
    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    db = get_db()
    db.execute('INSERT INTO materials (title, subject, file_path, teacher_id) VALUES (?, ?, ?, ?)',
               (request.form.get('title'), request.form.get('subject'), filename, current_user.id))
    db.commit()
    return jsonify({'status': 'success', 'message': 'Uploaded!'})

@app.route('/api/materials')
def materials():
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT m.*, u.name as teacher_name FROM materials m JOIN users u ON m.teacher_id = u.id ORDER BY timestamp DESC')
    return jsonify([dict(r) for r in cur.fetchall()])

@app.route('/uploads/<filename>')
def download(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    init_db()
   app.run(host='127.0.0.1', port=8080, debug=True)