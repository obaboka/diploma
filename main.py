import os
import sqlite3
import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, request, render_template, redirect, url_for, session, flash, jsonify, abort

app = Flask(__name__)
app.secret_key = 'your-secret-key-here-change-in-production'

DATABASE = 'testing_app.db'

# ==================== РАБОТА С БАЗОЙ ДАННЫХ ====================

def get_db():
    """Получение соединения с базой данных"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Инициализация базы данных при первом запуске"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Таблица пользователей
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        email TEXT,
        full_name TEXT,
        role TEXT DEFAULT 'medstaff',  -- admin, organizer (организатор), medstaff (сотрудник/участник)
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # Таблица тестов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        category TEXT,
        time_limit INTEGER DEFAULT 0,  -- время в минутах, 0 = без ограничения
        passing_score INTEGER DEFAULT 70, -- проходной балл в процентах
        attempts_allowed INTEGER DEFAULT 1, -- количество попыток
        created_by INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_active BOOLEAN DEFAULT 1,
        FOREIGN KEY (created_by) REFERENCES users (id)
    )
    ''')
    
    # Таблица вопросов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        test_id INTEGER NOT NULL,
        question_text TEXT NOT NULL,
        question_type TEXT DEFAULT 'single', -- single, multiple, text, matching
        points INTEGER DEFAULT 1,
        sort_order INTEGER DEFAULT 0,
        FOREIGN KEY (test_id) REFERENCES tests (id) ON DELETE CASCADE
    )
    ''')
    
    # Таблица вариантов ответов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question_id INTEGER NOT NULL,
        answer_text TEXT NOT NULL,
        is_correct BOOLEAN DEFAULT 0,
        sort_order INTEGER DEFAULT 0,
        FOREIGN KEY (question_id) REFERENCES questions (id) ON DELETE CASCADE
    )
    ''')
    
    # Таблица результатов тестирования
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        test_id INTEGER NOT NULL,
        score INTEGER DEFAULT 0, -- количество набранных баллов
        max_score INTEGER DEFAULT 0,
        percentage INTEGER DEFAULT 0,
        is_passed BOOLEAN DEFAULT 0,
        started_at TIMESTAMP,
        completed_at TIMESTAMP,
        time_spent INTEGER DEFAULT 0, -- время в секундах
        FOREIGN KEY (user_id) REFERENCES users (id),
        FOREIGN KEY (test_id) REFERENCES tests (id)
    )
    ''')
    
    # Таблица ответов пользователя на вопросы
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS user_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        result_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        answer_id INTEGER,
        answer_text TEXT,
        is_correct BOOLEAN DEFAULT 0,
        points_earned INTEGER DEFAULT 0,
        FOREIGN KEY (result_id) REFERENCES results (id) ON DELETE CASCADE,
        FOREIGN KEY (question_id) REFERENCES questions (id),
        FOREIGN KEY (answer_id) REFERENCES answers (id)
    )
    ''')
    
    # Таблица опросов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS surveys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        created_by INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_active BOOLEAN DEFAULT 1,
        FOREIGN KEY (created_by) REFERENCES users (id)
    )
    ''')
    
    # Таблица вопросов опросов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS survey_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        survey_id INTEGER NOT NULL,
        question_text TEXT NOT NULL,
        question_type TEXT DEFAULT 'single', -- single, multiple, text, rating, scale
        sort_order INTEGER DEFAULT 0,
        FOREIGN KEY (survey_id) REFERENCES surveys (id) ON DELETE CASCADE
    )
    ''')
    
    # Таблица вариантов ответов для вопросов опросов
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS survey_options (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        survey_question_id INTEGER NOT NULL,
        option_text TEXT NOT NULL,
        sort_order INTEGER DEFAULT 0,
        FOREIGN KEY (survey_question_id) REFERENCES survey_questions (id) ON DELETE CASCADE
    )
    ''')
    
    # Таблица ответов на опросы
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS survey_responses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        survey_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (survey_id) REFERENCES surveys (id),
        FOREIGN KEY (user_id) REFERENCES users (id)
    )
    ''')
    
    # Таблица детальных ответов на опрос
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS survey_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        survey_response_id INTEGER NOT NULL,
        survey_question_id INTEGER NOT NULL,
        answer_option_id INTEGER,
        answer_text TEXT,
        FOREIGN KEY (survey_response_id) REFERENCES survey_responses (id) ON DELETE CASCADE,
        FOREIGN KEY (survey_question_id) REFERENCES survey_questions (id),
        FOREIGN KEY (answer_option_id) REFERENCES survey_options (id)
    )
    ''')
    
    conn.commit()
    
    # Проверяем, есть ли уже данные в таблице пользователей
    cursor.execute("SELECT COUNT(*) FROM users")
    count = cursor.fetchone()[0]
    
    if count == 0:
        # Создание тестовых пользователей
        users = [
            ('admin', hashlib.sha256('admin123'.encode()).hexdigest(), 'admin@test.com', 'Администратор', 'admin'),
            ('organizer', hashlib.sha256('organizer123'.encode()).hexdigest(), 'organizer@hospital.ru', 'Иванов Иван Иванович', 'organizer'),
            ('medstaff1', hashlib.sha256('staff123'.encode()).hexdigest(), 'petrov@hospital.ru', 'Петров Петр Петрович', 'medstaff'),
            ('medstaff2', hashlib.sha256('staff123'.encode()).hexdigest(), 'sidorova@hospital.ru', 'Сидорова Анна Сергеевна', 'medstaff'),
        ]
        
        cursor.executemany('''
        INSERT INTO users (username, password, email, full_name, role)
        VALUES (?, ?, ?, ?, ?)
        ''', users)
        
        # Получаем ID преподавателя
        cursor.execute("SELECT id FROM users WHERE username = 'organizer'")
        teacher_id = cursor.fetchone()[0]
        
        # Создание тестов
        tests = [
            ('Санитарно-эпидемиологический режим', 'Тест для проверки знаний требований СанПиН и инфекционной безопасности', 'Инфекционный контроль', 30, 70, 2, teacher_id),
            ('Клинические протоколы', 'Проверка знания стандартов оказания медицинской помощи', 'Клиническая практика', 25, 65, 2, teacher_id),
            ('Охрана труда и безопасность', 'Проверка знаний правил охраны труда и пожарной безопасности', 'Охрана труда', 40, 75, 1, teacher_id),
        ]
        
        cursor.executemany('''
        INSERT INTO tests (title, description, category, time_limit, passing_score, attempts_allowed, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', tests)
        
        # Получаем ID тестов
        cursor.execute("SELECT id FROM tests ORDER BY id")
        test_ids = [row[0] for row in cursor.fetchall()]
        
        # Вопросы для теста "Основы Python" (test_ids[0])
        questions_python = [
            ('Какой метод используется для вывода данных в Python?', 'single', 1, 1),
            ('Какой тип данных используется для хранения целых чисел в Python?', 'single', 1, 2),
            ('Какие из перечисленных типов данных являются неизменяемыми?', 'multiple', 2, 3),
            ('Что выведет следующий код: print(type([]))?', 'single', 1, 4),
            ('Напишите функцию для вычисления факториала числа на Python (короткий ответ)', 'text', 3, 5),
        ]
        
        for q_text, q_type, points, sort_order in questions_python:
            cursor.execute('''
            INSERT INTO questions (test_id, question_text, question_type, points, sort_order)
            VALUES (?, ?, ?, ?, ?)
            ''', (test_ids[0], q_text, q_type, points, sort_order))
        
        # Варианты ответов для вопросов Python
        cursor.execute("SELECT id, question_text FROM questions WHERE test_id = ?", (test_ids[0],))
        python_questions = cursor.fetchall()
        
        q_map = {row[1]: row[0] for row in python_questions}
        
        answers_python = [
            (q_map['Какой метод используется для вывода данных в Python?'], 'print()', 1, 1),
            (q_map['Какой метод используется для вывода данных в Python?'], 'input()', 0, 2),
            (q_map['Какой метод используется для вывода данных в Python?'], 'output()', 0, 3),
            (q_map['Какой метод используется для вывода данных в Python?'], 'console.log()', 0, 4),
            (q_map['Какой тип данных используется для хранения целых чисел в Python?'], 'str', 0, 1),
            (q_map['Какой тип данных используется для хранения целых чисел в Python?'], 'float', 0, 2),
            (q_map['Какой тип данных используется для хранения целых чисел в Python?'], 'int', 1, 3),
            (q_map['Какой тип данных используется для хранения целых чисел в Python?'], 'bool', 0, 4),
            (q_map['Какие из перечисленных типов данных являются неизменяемыми?'], 'tuple', 1, 1),
            (q_map['Какие из перечисленных типов данных являются неизменяемыми?'], 'list', 0, 2),
            (q_map['Какие из перечисленных типов данных являются неизменяемыми?'], 'str', 1, 3),
            (q_map['Какие из перечисленных типов данных являются неизменяемыми?'], 'dict', 0, 4),
            (q_map['Какие из перечисленных типов данных являются неизменяемыми?'], 'int', 1, 5),
            (q_map['Что выведет следующий код: print(type([]))?'], 'list', 1, 1),
            (q_map['Что выведет следующий код: print(type([]))?'], 'array', 0, 2),
            (q_map['Что выведет следующий код: print(type([]))?'], 'tuple', 0, 3),
            (q_map['Что выведет следующий код: print(type([]))?'], 'dict', 0, 4),
        ]
        
        cursor.executemany('''
        INSERT INTO answers (question_id, answer_text, is_correct, sort_order)
        VALUES (?, ?, ?, ?)
        ''', answers_python)
        
        # Создание опросов
        surveys = [
            ('Опрос удовлетворённости пациентов', 'Пожалуйста, оцените качество оказанной медицинской помощи', teacher_id),
            ('Оценка работы медицинского персонала', 'Ваше мнение поможет нам повысить качество медицинской помощи', teacher_id),
        ]
        
        cursor.executemany('''
        INSERT INTO surveys (title, description, created_by)
        VALUES (?, ?, ?)
        ''', surveys)
        
        cursor.execute("SELECT id FROM surveys ORDER BY id")
        survey_ids = [row[0] for row in cursor.fetchall()]
        
        # Вопросы для опроса 1
        survey_q1 = [
            ('Как вы оцениваете качество преподавания?', 'rating', 1),
            ('Насколько удобным было расписание занятий?', 'rating', 2),
            ('Какие темы вы хотели бы изучить в будущем?', 'text', 3),
        ]
        
        for q_text, q_type, sort_order in survey_q1:
            cursor.execute('''
            INSERT INTO survey_questions (survey_id, question_text, question_type, sort_order)
            VALUES (?, ?, ?, ?)
            ''', (survey_ids[0], q_text, q_type, sort_order))
        
        # Варианты для рейтинговых вопросов
        cursor.execute("SELECT id FROM survey_questions WHERE survey_id = ?", (survey_ids[0],))
        sq_map = [(row[0]) for row in cursor.fetchall()]
        
        for sq_id in sq_map[:2]:
            for i in range(1, 6):
                cursor.execute('''
                INSERT INTO survey_options (survey_question_id, option_text, sort_order)
                VALUES (?, ?, ?)
                ''', (sq_id, str(i), i))
        
        # Вопросы для опроса 2
        survey_q2 = [
            ('Как бы вы оценили сложность курса?', 'scale', 1),
            ('Что вам понравилось больше всего?', 'multiple', 2),
            ('Ваши предложения по улучшению курса', 'text', 3),
        ]
        
        for q_text, q_type, sort_order in survey_q2:
            cursor.execute('''
            INSERT INTO survey_questions (survey_id, question_text, question_type, sort_order)
            VALUES (?, ?, ?, ?)
            ''', (survey_ids[1], q_text, q_type, sort_order))
    
    conn.commit()
    conn.close()

# ==================== ДЕКОРАТОРЫ ДЛЯ ПРОВЕРКИ АВТОРИЗАЦИИ ====================

def login_required(f):
    """Декоратор проверки авторизации пользователя"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Пожалуйста, авторизуйтесь для доступа к этой странице', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(roles):
    """Декоратор проверки роли пользователя"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'role' not in session or session['role'] not in roles:
                flash('У вас недостаточно прав для доступа к этой странице', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ==================== ГЛАВНЫЕ МАРШРУТЫ ====================

@app.route('/')
def index():
    """Главная страница"""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Страница авторизации"""
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        
        conn = get_db()
        user = conn.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?',
            (username, password_hash)
        ).fetchone()
        conn.close()
        
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['full_name'] = user['full_name']
            flash(f'Добро пожаловать, {user["full_name"]}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Неверное имя пользователя или пароль', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Выход из системы"""
    session.clear()
    flash('Вы вышли из системы', 'info')
    return redirect(url_for('index'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Регистрация нового пользователя"""
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        email = request.form.get('email')
        full_name = request.form.get('full_name')
        
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        
        conn = get_db()
        try:
            conn.execute(
                'INSERT INTO users (username, password, email, full_name, role) VALUES (?, ?, ?, ?, ?)',
                (username, password_hash, email, full_name, 'medstaff')
            )
            conn.commit()
            flash('Регистрация успешно завершена! Теперь вы можете войти в систему', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Пользователь с таким именем уже существует', 'danger')
        finally:
            conn.close()
    
    return render_template('register.html')

@app.route('/dashboard')
@login_required
def dashboard():
    """Панель управления пользователя"""
    conn = get_db()
    user_id = session['user_id']
    role = session['role']
    
    # Получаем доступные тесты
    available_tests = conn.execute('''
        SELECT t.*, u.full_name as teacher_name
        FROM tests t
        JOIN users u ON t.created_by = u.id
        WHERE t.is_active = 1
        ORDER BY t.created_at DESC
    ''').fetchall()
    
    # Получаем результаты пройденных тестов
    test_results = conn.execute('''
        SELECT r.*, t.title, t.passing_score
        FROM results r
        JOIN tests t ON r.test_id = t.id
        WHERE r.user_id = ?
        ORDER BY r.completed_at DESC
    ''', (user_id,)).fetchall()
    
    # Получаем активные опросы
    active_surveys = conn.execute('''
        SELECT s.*, u.full_name as author
        FROM surveys s
        JOIN users u ON s.created_by = u.id
        WHERE s.is_active = 1
        ORDER BY s.created_at DESC
    ''').fetchall()
    
    # Получаем статистику для преподавателя или админа
    stats = {}
    if role in ['admin', 'organizer']:
        total_users = conn.execute('SELECT COUNT(*) FROM users WHERE role = "medstaff"').fetchone()[0]
        total_tests = conn.execute('SELECT COUNT(*) FROM tests').fetchone()[0]
        total_results = conn.execute('SELECT COUNT(*) FROM results').fetchone()[0]
        avg_score = conn.execute('SELECT AVG(percentage) FROM results').fetchone()[0] or 0
        stats = {
            'total_users': total_users,
            'total_tests': total_tests,
            'total_results': total_results,
            'avg_score': round(avg_score, 1)
        }
    
    conn.close()
    
    return render_template('dashboard.html', 
                         available_tests=available_tests, 
                         test_results=test_results,
                         active_surveys=active_surveys,
                         stats=stats)

# ==================== РАБОТА С ТЕСТАМИ ====================

@app.route('/test/<int:test_id>')
@login_required
def view_test(test_id):
    """Просмотр информации о тесте перед началом"""
    conn = get_db()
    test = conn.execute('''
        SELECT t.*, u.full_name as teacher_name
        FROM tests t
        JOIN users u ON t.created_by = u.id
        WHERE t.id = ?
    ''', (test_id,)).fetchone()
    
    if not test:
        flash('Тест не найден', 'danger')
        return redirect(url_for('dashboard'))
    
    # Проверяем количество попыток
    attempts_count = conn.execute(
        'SELECT COUNT(*) FROM results WHERE user_id = ? AND test_id = ? AND completed_at IS NOT NULL',
        (session['user_id'], test_id)
    ).fetchone()[0]
    
    conn.close()
    
    attempts_left = test['attempts_allowed'] - attempts_count
    if attempts_left <= 0:
        flash('У вас закончились попытки для прохождения этого теста', 'warning')
        return redirect(url_for('dashboard'))
    
    return render_template('test_info.html', test=test, attempts_left=attempts_left)

@app.route('/test/<int:test_id>/start', methods=['POST'])
@login_required
def start_test(test_id):
    """Начать прохождение теста"""
    conn = get_db()
    
    # Проверяем количество попыток
    attempts_count = conn.execute(
        'SELECT COUNT(*) FROM results WHERE user_id = ? AND test_id = ? AND completed_at IS NOT NULL',
        (session['user_id'], test_id)
    ).fetchone()[0]
    
    test = conn.execute('SELECT attempts_allowed FROM tests WHERE id = ?', (test_id,)).fetchone()
    
    if attempts_count >= test['attempts_allowed']:
        flash('У вас закончились попытки', 'warning')
        return redirect(url_for('dashboard'))
    
    # Создаем запись о начале тестирования
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO results (user_id, test_id, started_at)
        VALUES (?, ?, ?)
    ''', (session['user_id'], test_id, datetime.now()))
    result_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return redirect(url_for('take_test', result_id=result_id))

@app.route('/test/take/<int:result_id>')
@login_required
def take_test(result_id):
    """Страница прохождения теста"""
    conn = get_db()
    
    result = conn.execute('''
        SELECT r.*, t.title, t.time_limit, t.passing_score
        FROM results r
        JOIN tests t ON r.test_id = t.id
        WHERE r.id = ? AND r.user_id = ?
    ''', (result_id, session['user_id'])).fetchone()
    
    if not result or result['completed_at']:
        flash('Тест не найден или уже завершен', 'danger')
        return redirect(url_for('dashboard'))
    
    # Получаем вопросы
    questions = conn.execute('''
        SELECT q.*
        FROM questions q
        WHERE q.test_id = ?
        ORDER BY q.sort_order
    ''', (result['test_id'],)).fetchall()
    
    # Получаем ответы для каждого вопроса
    questions_with_answers = []
    for q in questions:
        answers = conn.execute('''
            SELECT * FROM answers WHERE question_id = ? ORDER BY sort_order
        ''', (q['id'],)).fetchall()
        questions_with_answers.append({
            'question': q,
            'answers': answers
        })
    
    conn.close()
    
    return render_template('take_test.html', 
                         result=result, 
                         questions=questions_with_answers,
                         result_id=result_id)

@app.route('/test/submit/<int:result_id>', methods=['POST'])
@login_required
def submit_test(result_id):
    """Обработка результатов теста"""
    conn = get_db()
    
    result = conn.execute('''
        SELECT r.*, t.passing_score
        FROM results r
        JOIN tests t ON r.test_id = t.id
        WHERE r.id = ? AND r.user_id = ? AND r.completed_at IS NULL
    ''', (result_id, session['user_id'])).fetchone()
    
    if not result:
        conn.close()
        flash('Тест не найден или уже завершен', 'danger')
        return redirect(url_for('dashboard'))
    
    # Получаем все вопросы
    questions = conn.execute('''
        SELECT q.* FROM questions q
        WHERE q.test_id = ? ORDER BY q.sort_order
    ''', (result['test_id'],)).fetchall()
    
    total_points = 0
    max_points = 0
    start_time = datetime.strptime(result['started_at'], '%Y-%m-%d %H:%M:%S.%f')
    end_time = datetime.now()
    time_spent = int((end_time - start_time).total_seconds())
    
    for q in questions:
        max_points += q['points']
        user_answer = request.form.get(f'question_{q["id"]}')
        
        if q['question_type'] == 'single':
            # Одиночный выбор
            if user_answer:
                answer = conn.execute('SELECT * FROM answers WHERE id = ? AND question_id = ?', 
                                     (user_answer, q['id'])).fetchone()
                if answer and answer['is_correct']:
                    total_points += q['points']
                    is_correct = 1
                    points_earned = q['points']
                else:
                    is_correct = 0
                    points_earned = 0
                
                conn.execute('''
                    INSERT INTO user_answers (result_id, question_id, answer_id, is_correct, points_earned)
                    VALUES (?, ?, ?, ?, ?)
                ''', (result_id, q['id'], user_answer, is_correct, points_earned))
        
        elif q['question_type'] == 'multiple':
            # Множественный выбор
            user_answers = request.form.getlist(f'question_{q["id"]}')
            correct_answers = conn.execute(
                'SELECT id FROM answers WHERE question_id = ? AND is_correct = 1',
                (q['id'],)
            ).fetchall()
            correct_ids = [str(ca['id']) for ca in correct_answers]
            
            if set(user_answers) == set(correct_ids) and len(user_answers) == len(correct_ids):
                total_points += q['points']
                is_correct = 1
                points_earned = q['points']
            else:
                is_correct = 0
                points_earned = 0
            
            # Сохраняем выбранные ответы
            for answer_id in user_answers:
                conn.execute('''
                    INSERT INTO user_answers (result_id, question_id, answer_id, is_correct, points_earned)
                    VALUES (?, ?, ?, ?, ?)
                ''', (result_id, q['id'], answer_id, is_correct, points_earned))
        
        elif q['question_type'] == 'text':
            # Текстовый ответ
            user_text = user_answer.strip().lower() if user_answer else ''
            
            # Проверяем, есть ли правильный ответ для сопоставления
            correct_answer = conn.execute(
                'SELECT answer_text FROM answers WHERE question_id = ? AND is_correct = 1',
                (q['id'],)
            ).fetchone()
            
            if correct_answer and user_text == correct_answer['answer_text'].lower():
                total_points += q['points']
                is_correct = 1
                points_earned = q['points']
            else:
                # Примерный сопоставление с ключевыми словами
                keywords = ['def', 'lambda', 'factorial', 'math']
                if any(keyword in user_text for keyword in keywords):
                    total_points += q['points'] // 2
                    points_earned = q['points'] // 2
                    is_correct = 0
                else:
                    is_correct = 0
                    points_earned = 0
            
            conn.execute('''
                INSERT INTO user_answers (result_id, question_id, answer_text, is_correct, points_earned)
                VALUES (?, ?, ?, ?, ?)
            ''', (result_id, q['id'], user_answer, is_correct, points_earned))
    
    percentage = int((total_points / max_points) * 100) if max_points > 0 else 0
    is_passed = percentage >= result['passing_score']
    
    # Обновляем результат
    conn.execute('''
        UPDATE results 
        SET score = ?, max_score = ?, percentage = ?, is_passed = ?, completed_at = ?, time_spent = ?
        WHERE id = ?
    ''', (total_points, max_points, percentage, is_passed, end_time, time_spent, result_id))
    conn.commit()
    conn.close()
    
    flash(f'Тест завершен! Ваш результат: {percentage}%.', 'success' if is_passed else 'info')
    return redirect(url_for('test_result', result_id=result_id))

@app.route('/test/result/<int:result_id>')
@login_required
def test_result(result_id):
    """Страница с результатом теста"""
    conn = get_db()
    
    result = conn.execute('''
        SELECT r.*, t.title, t.passing_score
        FROM results r
        JOIN tests t ON r.test_id = t.id
        WHERE r.id = ? AND r.user_id = ?
    ''', (result_id, session['user_id'])).fetchone()
    
    if not result:
        flash('Результат не найден', 'danger')
        return redirect(url_for('dashboard'))
    
    conn.close()
    
    return render_template('test_result.html', result=result)

# ==================== РАБОТА С ОПРОСАМИ ====================

@app.route('/survey/<int:survey_id>')
@login_required
def view_survey(survey_id):
    """Просмотр опроса"""
    conn = get_db()
    
    # Проверяем, не проходил ли пользователь этот опрос
    existing = conn.execute('''
        SELECT id FROM survey_responses 
        WHERE survey_id = ? AND user_id = ?
    ''', (survey_id, session['user_id'])).fetchone()
    
    if existing:
        flash('Вы уже прошли этот опрос', 'info')
        return redirect(url_for('dashboard'))
    
    survey = conn.execute('''
        SELECT s.*, u.full_name as author
        FROM surveys s
        JOIN users u ON s.created_by = u.id
        WHERE s.id = ? AND s.is_active = 1
    ''', (survey_id,)).fetchone()
    
    if not survey:
        flash('Опрос не найден', 'danger')
        return redirect(url_for('dashboard'))
    
    # Получаем вопросы с вариантами
    questions = conn.execute('''
        SELECT sq.*
        FROM survey_questions sq
        WHERE sq.survey_id = ?
        ORDER BY sq.sort_order
    ''', (survey_id,)).fetchall()
    
    questions_with_options = []
    for q in questions:
        options = conn.execute('''
            SELECT * FROM survey_options 
            WHERE survey_question_id = ?
            ORDER BY sort_order
        ''', (q['id'],)).fetchall()
        questions_with_options.append({
            'question': q,
            'options': options
        })
    
    conn.close()
    
    return render_template('take_survey.html', survey=survey, questions=questions_with_options)

@app.route('/survey/submit/<int:survey_id>', methods=['POST'])
@login_required
def submit_survey(survey_id):
    """Отправка ответов на опрос"""
    conn = get_db()
    
    # Проверяем повторную отправку
    existing = conn.execute('''
        SELECT id FROM survey_responses 
        WHERE survey_id = ? AND user_id = ?
    ''', (survey_id, session['user_id'])).fetchone()
    
    if existing:
        conn.close()
        flash('Вы уже прошли этот опрос', 'info')
        return redirect(url_for('dashboard'))
    
    # Создаем запись ответа
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO survey_responses (survey_id, user_id, submitted_at)
        VALUES (?, ?, ?)
    ''', (survey_id, session['user_id'], datetime.now()))
    response_id = cursor.lastrowid
    
    # Получаем все вопросы опроса
    questions = conn.execute('''
        SELECT id, question_type FROM survey_questions WHERE survey_id = ?
    ''', (survey_id,)).fetchall()
    
    for q in questions:
        if q['question_type'] in ['single', 'rating', 'scale']:
            answer_option = request.form.get(f'question_{q["id"]}')
            if answer_option:
                conn.execute('''
                    INSERT INTO survey_answers (survey_response_id, survey_question_id, answer_option_id)
                    VALUES (?, ?, ?)
                ''', (response_id, q['id'], answer_option))
        
        elif q['question_type'] == 'multiple':
            answer_options = request.form.getlist(f'question_{q["id"]}')
            for option_id in answer_options:
                conn.execute('''
                    INSERT INTO survey_answers (survey_response_id, survey_question_id, answer_option_id)
                    VALUES (?, ?, ?)
                ''', (response_id, q['id'], option_id))
        
        elif q['question_type'] == 'text':
            answer_text = request.form.get(f'question_{q["id"]}')
            if answer_text:
                conn.execute('''
                    INSERT INTO survey_answers (survey_response_id, survey_question_id, answer_text)
                    VALUES (?, ?, ?)
                ''', (response_id, q['id'], answer_text))
    
    conn.commit()
    conn.close()
    
    flash('Спасибо за участие в опросе!', 'success')
    return redirect(url_for('dashboard'))

# ==================== УПРАВЛЕНИЕ ТЕСТАМИ (ДЛЯ ПРЕПОДАВАТЕЛЕЙ) ====================

@app.route('/teacher/tests')
@login_required
@role_required(['admin', 'organizer'])
def teacher_tests():
    """Управление тестами"""
    conn = get_db()
    tests = conn.execute('''
        SELECT t.*, 
               (SELECT COUNT(*) FROM questions WHERE test_id = t.id) as question_count,
               (SELECT COUNT(*) FROM results WHERE test_id = t.id) as attempts_count
        FROM tests t
        WHERE t.created_by = ?
        ORDER BY t.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()
    
    return render_template('teacher_tests.html', tests=tests)

@app.route('/teacher/test/create', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'organizer'])
def create_test():
    """Создание нового теста"""
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        category = request.form.get('category')
        time_limit = int(request.form.get('time_limit', 0))
        passing_score = int(request.form.get('passing_score', 70))
        attempts_allowed = int(request.form.get('attempts_allowed', 1))
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO tests (title, description, category, time_limit, passing_score, attempts_allowed, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (title, description, category, time_limit, passing_score, attempts_allowed, session['user_id']))
        test_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        flash('Тест успешно создан! Теперь вы можете добавить в него вопросы', 'success')
        return redirect(url_for('edit_test', test_id=test_id))
    
    return render_template('create_test.html')

@app.route('/teacher/test/<int:test_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'organizer'])
def edit_test(test_id):
    """Редактирование теста и добавление вопросов"""
    conn = get_db()
    
    test = conn.execute('''
        SELECT * FROM tests WHERE id = ? AND created_by = ?
    ''', (test_id, session['user_id'])).fetchone()
    
    if not test:
        conn.close()
        flash('Тест не найден', 'danger')
        return redirect(url_for('teacher_tests'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_test':
            # Обновление информации о тесте
            title = request.form.get('title')
            description = request.form.get('description')
            category = request.form.get('category')
            time_limit = int(request.form.get('time_limit', 0))
            passing_score = int(request.form.get('passing_score', 70))
            attempts_allowed = int(request.form.get('attempts_allowed', 1))
            is_active = 1 if request.form.get('is_active') else 0
            
            conn.execute('''
                UPDATE tests 
                SET title = ?, description = ?, category = ?, time_limit = ?, 
                    passing_score = ?, attempts_allowed = ?, is_active = ?
                WHERE id = ?
            ''', (title, description, category, time_limit, passing_score, attempts_allowed, is_active, test_id))
            conn.commit()
            flash('Информация о тесте обновлена', 'success')
        
        elif action == 'add_question':
            # Добавление вопроса
            question_text = request.form.get('question_text')
            question_type = request.form.get('question_type')
            points = int(request.form.get('points', 1))
            
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO questions (test_id, question_text, question_type, points)
                VALUES (?, ?, ?, ?)
            ''', (test_id, question_text, question_type, points))
            question_id = cursor.lastrowid
            
            # Добавление вариантов ответов
            if question_type in ['single', 'multiple']:
                answer_texts = request.form.getlist('answer_text[]')
                is_corrects = request.form.getlist('is_correct[]')
                
                for i, ans_text in enumerate(answer_texts):
                    if ans_text.strip():
                        is_correct = 1 if str(i) in is_corrects else 0
                        cursor.execute('''
                            INSERT INTO answers (question_id, answer_text, is_correct, sort_order)
                            VALUES (?, ?, ?, ?)
                        ''', (question_id, ans_text.strip(), is_correct, i))
            
            elif question_type == 'text':
                correct_answer = request.form.get('correct_answer')
                if correct_answer:
                    cursor.execute('''
                        INSERT INTO answers (question_id, answer_text, is_correct)
                        VALUES (?, ?, 1)
                    ''', (question_id, correct_answer.strip()))
            
            conn.commit()
            flash('Вопрос добавлен', 'success')
        
        elif action == 'delete_question':
            question_id = request.form.get('question_id')
            conn.execute('DELETE FROM questions WHERE id = ? AND test_id = ?', (question_id, test_id))
            conn.commit()
            flash('Вопрос удален', 'warning')
        
        return redirect(url_for('edit_test', test_id=test_id))
    
    # Получаем вопросы
    questions = conn.execute('''
        SELECT q.*,
               (SELECT COUNT(*) FROM answers WHERE question_id = q.id) as answers_count
        FROM questions q
        WHERE q.test_id = ?
        ORDER BY q.sort_order
    ''', (test_id,)).fetchall()
    
    conn.close()
    
    return render_template('edit_test.html', test=test, questions=questions)

# ==================== СТАТИСТИКА И АНАЛИТИКА ====================

@app.route('/teacher/stats/<int:test_id>')
@login_required
@role_required(['admin', 'organizer'])
def test_stats(test_id):
    """Статистика по тесту"""
    conn = get_db()
    
    test = conn.execute('''
        SELECT * FROM tests WHERE id = ? AND created_by = ?
    ''', (test_id, session['user_id'])).fetchone()
    
    if not test and session['role'] not in ['admin', 'organizer']:
        conn.close()
        flash('Нет доступа к статистике этого теста', 'danger')
        return redirect(url_for('teacher_tests'))
    
    # Общая статистика
    stats = conn.execute('''
        SELECT 
            COUNT(*) as total_attempts,
            AVG(percentage) as avg_score,
            MIN(percentage) as min_score,
            MAX(percentage) as max_score,
            SUM(CASE WHEN is_passed = 1 THEN 1 ELSE 0 END) as passed_count
        FROM results
        WHERE test_id = ? AND completed_at IS NOT NULL
    ''', (test_id,)).fetchone()
    
    # Результаты по пользователям
    results = conn.execute('''
        SELECT r.*, u.full_name, u.username
        FROM results r
        JOIN users u ON r.user_id = u.id
        WHERE r.test_id = ? AND r.completed_at IS NOT NULL
        ORDER BY r.completed_at DESC
        LIMIT 50
    ''', (test_id,)).fetchall()
    
    # Аналитика по вопросам
    question_stats = conn.execute('''
        SELECT 
            q.id,
            q.question_text,
            COUNT(DISTINCT r.id) as total_attempts,
            AVG(ua.is_correct) as correct_rate
        FROM questions q
        LEFT JOIN user_answers ua ON q.id = ua.question_id
        LEFT JOIN results r ON ua.result_id = r.id AND r.test_id = q.test_id
        WHERE q.test_id = ?
        GROUP BY q.id
    ''', (test_id,)).fetchall()
    
    conn.close()
    
    return render_template('test_stats.html', test=test, stats=stats, results=results, question_stats=question_stats)

# ==================== ЗАПУСК ПРИЛОЖЕНИЯ ====================

if __name__ == '__main__':
    # Создаем папку для шаблонов, если её нет
    if not os.path.exists('templates'):
        os.makedirs('templates')
    
    # Инициализируем базу данных
    init_db()
    print("База данных успешно инициализирована!")
    print("Тестовые пользователи:")
    print("  Администратор: admin / admin123")
    print("  Организатор: organizer / organizer123")
    print("  Сотрудник: medstaff1 / staff123")
    print("  Сотрудник 2: medstaff2 / staff123")
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=5000)