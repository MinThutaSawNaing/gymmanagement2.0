import os
import sqlite3
import bcrypt
import qrcode
import io
import base64
from datetime import datetime, date
from flask import Flask, g, render_template, request, redirect, url_for, session, jsonify, flash
from werkzeug.utils import secure_filename

# --- App Factory ---
def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'a_very_long_and_random_secret_key_change_me_in_production' # IMPORTANT: Change this!
    app.config['UPLOAD_FOLDER'] = 'static/uploads'
    app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
    DATABASE = 'gym.db'
    # --- FIX IS HERE ---
    # Add the DATABASE variable to the app config so it can be accessed later
    app.config['DATABASE'] = DATABASE

    # --- Database Helper Functions ---
    def get_db():
        db = getattr(g, '_database', None)
        if db is None:
            db = g._database = sqlite3.connect(DATABASE)
            db.row_factory = sqlite3.Row
        return db

    def query_db(query, args=(), one=False, commit=False):
        db = get_db()
        cursor = db.cursor()
        try:
            cursor.execute(query, args)
            if commit:
                db.commit()
            rv = cursor.fetchall()
            return (rv[0] if rv else None) if one else rv
        except Exception as e:
            db.rollback()
            raise e
        finally:
            cursor.close()

    @app.teardown_appcontext
    def close_connection(exception):
        db = getattr(g, '_database', None)
        if db is not None:
            db.close()

    # --- Authentication & Security ---
    def hash_password(password):
        return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    def check_password(hashed_password, user_password):
        return bcrypt.checkpw(user_password.encode('utf-8'), hashed_password.encode('utf-8'))

    def login_required(f):
        from functools import wraps
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            return f(*args, **kwargs)
        return decorated_function

    # --- Error Handlers ---
    @app.errorhandler(404)
    def not_found_error(error):
        return render_template('404.html'), 404

    @app.errorhandler(500)
    def internal_error(error):
        db = getattr(g, '_database', None)
        if db is not None:
            db.rollback()
        return render_template('500.html'), 500

    # --- Routes ---
    @app.route('/')
    def login():
        if 'user_id' in session:
            return redirect(url_for('dashboard'))
        return render_template('main.html')

    @app.route('/login', methods=['POST'])
    def handle_login():
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        user = query_db("SELECT * FROM users WHERE phone = ?", (phone,), one=True)
        if user and check_password(user['password_hash'], password):
            session['user_id'] = user['id']
            session['user_role'] = user['role']
            session['user_name'] = user['name']
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid phone number or password.', 'error')
            return redirect(url_for('login'))

    @app.route('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'))

    @app.route('/dashboard')
    @login_required
    def dashboard():
        role = session.get('user_role')
        if role == 'Admin':
            return redirect(url_for('admin_dashboard'))
        elif role == 'Trainer':
            return redirect(url_for('trainer_dashboard'))
        else:
            return redirect(url_for('user_dashboard'))

    @app.route('/admin')
    @login_required
    def admin_dashboard():
        return render_template('admindashboard.html', user_name=session.get('user_name'))

    @app.route('/trainer')
    @login_required
    def trainer_dashboard():
        return render_template('trainerdashboard.html', user_name=session.get('user_name'))

    @app.route('/user')
    @login_required
    def user_dashboard():
        return render_template('userdashboard.html', user_name=session.get('user_name'))

    # --- API Endpoints for AJAX ---
    @app.route('/api/users', methods=['GET', 'POST'])
    @login_required
    def manage_users():
        if session.get('user_role') != 'Admin':
            return jsonify({"error": "Unauthorized"}), 403

        if request.method == 'POST':
            data = request.json
            try:
                hashed_pw = hash_password(data['password'])
                query_db(
                    "INSERT INTO users (name, age, email, phone, password_hash, role, trainer_price) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (data['name'], data['age'], data['email'], data['phone'], hashed_pw, data['role'], data.get('trainer_price')),
                    commit=True
                )
                return jsonify({"success": True})
            except sqlite3.IntegrityError as e:
                return jsonify({"error": "Email or phone number already exists."}), 400

        users = query_db("SELECT id, name, email, phone, role, trainer_price FROM users WHERE role != 'Admin'")
        return jsonify([dict(u) for u in users])

    @app.route('/api/users/<int:user_id>', methods=['PUT', 'DELETE'])
    @login_required
    def modify_user(user_id):
        if session.get('user_role') != 'Admin':
            return jsonify({"error": "Unauthorized"}), 403
        if request.method == 'PUT':
            data = request.json
            query = "UPDATE users SET name=?, age=?, email=?, phone=?, role=?, trainer_price=? WHERE id=?"
            params = (data['name'], data['age'], data['email'], data['phone'], data['role'], data.get('trainer_price'), user_id)
            if data.get('password'):
                query = "UPDATE users SET name=?, age=?, email=?, phone=?, password_hash=?, role=?, trainer_price=? WHERE id=?"
                params = (data['name'], data['age'], data['email'], data['phone'], hash_password(data['password']), data['role'], data.get('trainer_price'), user_id)
            query_db(query, params, commit=True)
            return jsonify({"success": True})
        if request.method == 'DELETE':
            query_db("DELETE FROM users WHERE id=?", (user_id,), commit=True)
            return jsonify({"success": True})

    @app.route('/api/get_universal_qr_codes')
    @login_required
    def get_universal_qr_codes():
        if session.get('user_role') != 'Admin':
            return jsonify({"error": "Unauthorized"}), 403

        def generate_qr_base64(data_string):
            qr = qrcode.QRCode(version=1, box_size=10, border=5)
            qr.add_data(data_string)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            return base64.b64encode(buf.getvalue()).decode('utf-8')

        user_qr = f"data:image/png;base64,{generate_qr_base64('GYM-UNIVERSAL-USER-CHECKIN')}"
        trainer_qr = f"data:image/png;base64,{generate_qr_base64('GYM-UNIVERSAL-TRAINER-CHECKIN')}"
        return jsonify({"user_qr": user_qr, "trainer_qr": trainer_qr})

    @app.route('/api/scan', methods=['POST'])
    @login_required
    def scan_qr():
        scanned_data = request.json['qr_data']
        user_id = session.get('user_id')
        user_role = session.get('user_role')

        if not user_id:
            return jsonify({"error": "User not logged in."}), 401

        # Validate role against the QR code scanned
        if user_role == 'User' and scanned_data != 'GYM-UNIVERSAL-USER-CHECKIN':
            return jsonify({"error": "Invalid QR code for your role. Please scan the User QR code."}), 403
        if user_role == 'Trainer' and scanned_data != 'GYM-UNIVERSAL-TRAINER-CHECKIN':
            return jsonify({"error": "Invalid QR code for your role. Please scan the Trainer QR code."}), 403

        today = date.today().strftime('%Y-%m-%d')
        open_attendance = query_db(
            "SELECT id FROM attendance WHERE user_id = ? AND DATE(check_in_time) = ? AND check_out_time IS NULL",
            (user_id, today), one=True
        )

        if open_attendance:
            query_db("UPDATE attendance SET check_out_time = ? WHERE id = ?", (datetime.now(), open_attendance['id']), commit=True)
            return jsonify({"success": True, "message": "Checked Out Successfully!"})
        else:
            query_db("INSERT INTO attendance (user_id, check_in_time) VALUES (?, ?)", (user_id, datetime.now()), commit=True)
            return jsonify({"success": True, "message": "Checked In Successfully!"})

    @app.route('/api/attendance', methods=['GET'])
    @login_required
    def get_attendance():
        role = session.get('user_role')
        user_id = session.get('user_id')
        query = "SELECT a.*, u.name, u.phone FROM attendance a JOIN users u ON a.user_id = u.id"
        params = []

        if role == 'Admin':
            if request.args.get('phone'):
                query += " WHERE u.phone = ?"
                params.append(request.args.get('phone'))
            if request.args.get('start_date'):
                query += " AND DATE(a.check_in_time) >= ?" if 'WHERE' in query else " WHERE DATE(a.check_in_time) >= ?"
                params.append(request.args.get('start_date'))
            if request.args.get('end_date'):
                query += " AND DATE(a.check_in_time) <= ?" if 'WHERE' in query else " WHERE DATE(a.check_in_time) <= ?"
                params.append(request.args.get('end_date'))
        else: # Trainer or User
            query += " WHERE a.user_id = ?"
            params.append(user_id)

        query += " ORDER BY a.check_in_time DESC"
        attendance_records = query_db(query, tuple(params))
        return jsonify([dict(r) for r in attendance_records])

    @app.route('/api/announcements', methods=['GET', 'POST'])
    @login_required
    def manage_announcements():
        if request.method == 'POST':
            if session.get('user_role') != 'Admin':
                return jsonify({"error": "Unauthorized"}), 403
            header = request.form['header']
            body = request.form['body']
            image_path = None
            if 'image' in request.files and request.files['image'].filename:
                file = request.files['image']
                if file and '.' in file.filename and file.filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']:
                    filename = secure_filename(file.filename)
                    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                    image_path = filename
            query_db("INSERT INTO announcements (header, body, image_path) VALUES (?, ?, ?)", (header, body, image_path), commit=True)
            return jsonify({"success": True})
        
        announcements = query_db("SELECT * FROM announcements ORDER BY date DESC")
        return jsonify([dict(a) for a in announcements])

    @app.route('/api/messages', methods=['GET', 'POST'])
    @login_required
    def handle_messages():
        sender_id = session.get('user_id')
        role = session.get('user_role')
        if request.method == 'POST':
            content = request.json['content']
            receiver_id = None
            if role != 'Admin':
                admin = query_db("SELECT id FROM users WHERE role = 'Admin'", one=True)
                receiver_id = admin['id'] if admin else None
            else:
                receiver_id = request.json['receiver_id']
            if receiver_id:
                query_db("INSERT INTO messages (sender_id, receiver_id, content) VALUES (?, ?, ?)", (sender_id, receiver_id, content), commit=True)
                return jsonify({"success": True})
            return jsonify({"error": "Could not determine receiver"}), 400

        if role == 'Admin':
            messages = query_db("SELECT m.*, u.name as sender_name FROM messages m JOIN users u ON m.sender_id = u.id WHERE m.sender_id != ? ORDER BY m.timestamp DESC", (sender_id,))
        else:
            admin = query_db("SELECT id FROM users WHERE role = 'Admin'", one=True)
            admin_id = admin['id'] if admin else -1
            messages = query_db(
                "SELECT m.*, u.name as sender_name FROM messages m JOIN users u ON m.sender_id = u.id WHERE (m.sender_id = ? AND m.receiver_id = ?) OR (m.sender_id = ? AND m.receiver_id = ?) ORDER BY m.timestamp ASC",
                (sender_id, admin_id, admin_id, sender_id)
            )
        return jsonify([dict(m) for m in messages])

    @app.route('/api/subscriptions', methods=['GET', 'POST'])
    @login_required
    def manage_subscriptions():
        if request.method == 'POST':
            if session.get('user_role') != 'Admin':
                return jsonify({"error": "Unauthorized"}), 403
            data = request.json
            query_db(
                "INSERT INTO subscriptions (user_id, type, trainer_id, start_date, end_date, sessions_total, price) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (data['user_id'], data['type'], data.get('trainer_id'), data['start_date'], data.get('end_date'), data.get('sessions_total'), data['price']),
                commit=True
            )
            return jsonify({"success": True})

        role = session.get('user_role')
        user_id = session.get('user_id')
        if role == 'Admin':
            subs = query_db("SELECT s.*, u.name as user_name FROM subscriptions s JOIN users u ON s.user_id = u.id ORDER BY s.start_date DESC")
        else:
            subs = query_db("SELECT s.*, u.name as trainer_name FROM subscriptions s LEFT JOIN users u ON s.trainer_id = u.id WHERE s.user_id = ? ORDER BY s.start_date DESC", (user_id,))
        return jsonify([dict(s) for s in subs])

    @app.route('/api/appointments', methods=['GET', 'POST'])
    @login_required
    def manage_appointments():
        if session.get('user_role') != 'Trainer':
            return jsonify({"error": "Unauthorized"}), 403
        trainer_id = session.get('user_id')
        if request.method == 'POST':
            sub_id = request.json['subscription_id']
            query_db("UPDATE subscriptions SET sessions_used = sessions_used + 1 WHERE id = ? AND sessions_total > sessions_used", (sub_id,), commit=True)
            return jsonify({"success": True})
        appointments = query_db(
            "SELECT s.*, u.name as user_name FROM subscriptions s JOIN users u ON s.user_id = u.id WHERE s.trainer_id = ? AND s.type = 'TrainerSession' AND s.is_active = 1 AND s.sessions_total > s.sessions_used",
            (trainer_id,)
        )
        return jsonify([dict(a) for a in appointments])

    return app

# --- Main Execution ---
if __name__ == '__main__':
    app = create_app()
    # This line now works correctly because app.config['DATABASE'] is set inside the factory
    if not os.path.exists(app.config['DATABASE']):
        with app.app_context():
            db = sqlite3.connect(app.config['DATABASE'])
            cursor = db.cursor()
            schema = """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                age INTEGER,
                email TEXT UNIQUE NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('Admin', 'Trainer', 'User')),
                trainer_price REAL DEFAULT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                check_in_time TIMESTAMP NOT NULL,
                check_out_time TIMESTAMP NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            );
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('Monthly', 'TrainerSession')),
                trainer_id INTEGER NULL,
                start_date DATE NOT NULL,
                end_date DATE NULL,
                sessions_total INTEGER NULL,
                sessions_used INTEGER DEFAULT 0,
                price REAL NOT NULL,
                is_active BOOLEAN DEFAULT 1,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (trainer_id) REFERENCES users (id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_read BOOLEAN DEFAULT 0,
                FOREIGN KEY (sender_id) REFERENCES users (id),
                FOREIGN KEY (receiver_id) REFERENCES users (id)
            );
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                header TEXT NOT NULL,
                body TEXT NOT NULL,
                image_path TEXT NULL,
                date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
            cursor.executescript(schema)
            db.commit()
            # Create default admin
            default_password = 'admin123'
            hashed_pw = bcrypt.hashpw(default_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            cursor.execute(
                "INSERT INTO users (name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, ?)",
                ('Admin User', 'admin@gym.com', '0000000000', hashed_pw, 'Admin')
            )
            db.commit()
            print(f"Database and schema created. Default admin user: admin@gym.com / {default_password}")
    
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])

    # Use a production-grade server like Gunicorn in a real environment
    app.run(debug=True, host='0.0.0.0')