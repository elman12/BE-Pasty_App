from flask import Flask, jsonify, request, send_from_directory, Response
from config import Config
from classify import classify_image
import os
import json
from datetime import datetime
from werkzeug.utils import secure_filename
from models import db, User, Classification
from werkzeug.security import generate_password_hash, check_password_hash
from collections import OrderedDict

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

# Agar jsonify tidak mengacak key di endpoint lain (opsional)
app.config['JSON_SORT_KEYS'] = False

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# ekstensi file yang diizinkan
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

# data tambahan kandungan gula & manfaat beras
BERAS_INFO = {
    'Beras Hitam': {
        'sugar_content': 0.8,
        'benefits': 'Mengandung antioksidan tinggi, baik untuk kesehatan jantung dan pencegahan diabetes.'
    },
    'Beras Ketan Hitam': {
        'sugar_content': 1.2,
        'benefits': 'Sumber energi cepat, kaya serat, membantu pencernaan.'
    },
    'Beras Ketan Putih': {
        'sugar_content': 1.1,
        'benefits': 'Tekstur lengket cocok untuk makanan tradisional, sumber energi.'
    },
    'Beras Mentik Susu': {
        'sugar_content': 0.9,
        'benefits': 'Aromanya khas, kaya karbohidrat kompleks, memberi rasa kenyang lebih lama.'
    },
    'Beras Merah': {
        'sugar_content': 0.7,
        'benefits': 'Tinggi serat, baik untuk diet dan menjaga kadar gula darah.'
    },
    'Beras Putih Biasa': {
        'sugar_content': 0.5,
        'benefits': 'Sumber energi utama, mudah dicerna, cocok untuk makanan sehari-hari.'
    }
}

# helper: cek ekstensi file
def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# helper: kirim JSON dengan urutan sesuai OrderedDict
def ordered_json_response(ordered_obj: OrderedDict, status: int = 200) -> Response:
    # json.dumps butuh tipe Python builtin; pastikan aman di sini kalau perlu
    return Response(
        json.dumps(ordered_obj, ensure_ascii=False),
        mimetype='application/json',
        status=status
    )

@app.route('/users', methods=['GET'])
def get_users():
    users = User.query.all()
    # endpoint lain tetap boleh pakai jsonify (tidak masalah urutan)
    return jsonify([{'id': u.id, 'username': u.username, 'email': u.email} for u in users])

@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    hashed_password = generate_password_hash(data['password'])

    new_user = User(
        username=data['username'],
        email=data['email'],
        password=hashed_password
    )
    db.session.add(new_user)
    db.session.commit()
    return jsonify({'message': 'User registered successfully'}), 201

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    user = User.query.filter_by(email=data['email']).first()

    if user and check_password_hash(user.password, data['password']):
        return jsonify({
            'message': 'Login successful',
            'username': user.username,
            'user_id': user.id,
            'email': user.email
        }), 200

    return jsonify({'message': 'Invalid credentials'}), 401

@app.route('/predict', methods=['POST'])
def predict():
    if 'image' not in request.files or 'user_id' not in request.form:
        return jsonify({'error': 'image and user_id are required'}), 400

    file = request.files['image']
    user_id = request.form.get('user_id')

    if not user_id:
        return jsonify({'error': 'user_id is missing'}), 400

    try:
        user_id = int(user_id)
    except ValueError:
        return jsonify({'error': 'Invalid user_id'}), 400

    # cek format file
    if not allowed_file(file.filename):
        return jsonify({'error': 'File tidak valid, hanya boleh PNG/JPG/JPEG'}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)

    try:
        file.save(filepath)
    except Exception as e:
        return jsonify({'error': f'Failed to save image: {str(e)}'}), 500

    # prediksi gambar
    try:
        predicted_class, confidence = classify_image(filepath)
    except Exception as e:
        # hapus file kalau gagal prediksi
        if os.path.exists(filepath):
            os.remove(filepath)
        return jsonify({'error': f'Failed to classify image: {str(e)}'}), 500

    # pastikan tipe builtin agar json.dumps tidak error (numpy -> float/int)
    try:
        predicted_class = int(predicted_class)
    except Exception:
        return jsonify({'error': 'Predicted class must be integer-like'}), 500

    try:
        confidence = float(confidence)
    except Exception:
        return jsonify({'error': 'Confidence must be float-like'}), 500

    class_names = list(BERAS_INFO.keys())

    # validasi confidence (misalnya minimal 0.7 agar dianggap beras)
    if confidence < 0.7:
        if os.path.exists(filepath):
            os.remove(filepath)
        return jsonify({'error': 'Gambar bukan beras'}), 400

    if not (0 <= predicted_class < len(class_names)):
        if os.path.exists(filepath):
            os.remove(filepath)
        return jsonify({'error': 'Invalid predicted class index'}), 500

    label = class_names[predicted_class]

    # ambil info tambahan
    info = BERAS_INFO.get(label, {"sugar_content": None, "benefits": "Tidak tersedia"})
    sugar_content = None if info["sugar_content"] is None else float(info["sugar_content"])

    # simpan ke database
    try:
        new_record = Classification(
            user_id=user_id,
            image_path=filename,
            result=label,
            timestamp=datetime.utcnow()
        )
        db.session.add(new_record)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        if os.path.exists(filepath):
            os.remove(filepath)
        return jsonify({'error': f'Database error: {str(e)}'}), 500

    # URUTAN PASTI (benefits terakhir)
    response = OrderedDict([
        ('class', label),
        ('confidence', confidence),
        ('sugar_content', sugar_content),
        ('benefits', info["benefits"])
    ])
    return ordered_json_response(response, status=200)

@app.route('/history/<int:user_id>', methods=['GET'])
def get_history(user_id):
    history = Classification.query.filter_by(user_id=user_id).order_by(Classification.timestamp.desc()).all()
    result = []
    for entry in history:
        result.append({
            'image_path': entry.image_path,
            'result': entry.result,
            'timestamp': entry.timestamp.strftime('%Y-%m-%d %H:%M:%S')
        })
    return jsonify(result)

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
