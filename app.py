from flask import Flask, render_template, request, redirect, url_for, session, flash
import pymysql

app = Flask(__name__)
app.secret_key = 'your_professional_secret_key' 

# Database connection configuration
def get_db_connection(with_db=True):
    return pymysql.connect(
        host='127.0.0.1',
        port=3307,
        user='root',
        password='', 
        database='codeguide_db' if with_db else None,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True  # Keep this, but we will use db.commit() for safety
    )

@app.route('/')
def home():
    return render_template('home.html')

# --- UNIFIED AUTH ROUTE (Handles Login & Register) ---
@app.route('/login', methods=['GET', 'POST'])
@app.route('/register', methods=['GET', 'POST'])
def auth():
    if request.method == 'POST':
        db = get_db_connection()
        try:
            with db.cursor() as cursor:
                # CASE A: Registration
                if request.path == '/register':
                    name = request.form.get('username')
                    email = request.form.get('email')
                    password = request.form.get('password')
                    contact = request.form.get('contact', '')
                    age = request.form.get('age', 0)
                    gender = request.form.get('gender', 'Other')
                    qual = request.form.get('qualifications', '')
                    bio = request.form.get('bio', '')

                    sql = """INSERT INTO users 
                             (full_name, email, password, contact_info, gender, age, qualifications, bio) 
                             VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"""
                    cursor.execute(sql, (name, email, password, contact, gender, age, qual, bio))
                    db.commit() # Save the new user permanently
                    flash("Account created! Please sign in.", "success")
                    return redirect(url_for('auth'))

                # CASE B: Login
                elif request.path == '/login':
                    email = request.form.get('email')
                    password = request.form.get('password')
                    cursor.execute("SELECT * FROM users WHERE email = %s AND password = %s", (email, password))
                    user = cursor.fetchone()
                    
                    if user:
                        session['logged_in'] = True
                        session['user_id'] = user['id']
                        session['username'] = user['full_name'] 
                        return redirect(url_for('dashboard'))
                    else:
                        flash("Invalid Email or Password", "danger")
        except Exception as e:
            print(f"Auth Error: {e}")
            flash("A database error occurred. Please try again.", "danger")
        finally:
            db.close()

    return render_template('auth.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('auth'))
    
    db = get_db_connection()
    try:
        with db.cursor() as cursor:
            # 1. Fetch all languages for the dropdowns
            cursor.execute("SELECT * FROM languages ORDER BY category, lang_name")
            all_langs = cursor.fetchall()

            # 2. Fetch the logged-in user's skills
            cursor.execute("""
                SELECT ul.id, l.lang_name, ul.status, l.category 
                FROM user_languages ul 
                JOIN languages l ON ul.lang_id = l.id 
                WHERE ul.user_id = %s
            """, (session['user_id'],))
            my_skills = cursor.fetchall()

            # 3. NEW: Fetch Market Demand grouped by CATEGORY
            cursor.execute("""
                SELECT l.category as group_name, COUNT(ul.id) as mentor_count
                FROM languages l
                LEFT JOIN user_languages ul ON l.id = ul.lang_id AND ul.status > 2.0
                GROUP BY l.category
                ORDER BY mentor_count DESC
            """)
            chart_data = cursor.fetchall()
            
            # Prepare data for Chart.js
            # group_name will be 'Frontend', 'Backend', etc.
            labels = [row['group_name'] for row in chart_data]
            values = [row['mentor_count'] for row in chart_data]

    except Exception as e:
        print(f"Dashboard Error: {e}")
        labels, values = [], []
    finally:
        db.close()

    return render_template('dashboard.html', 
                           name=session['username'], 
                           langs=all_langs, 
                           skills=my_skills,
                           labels=labels,
                           values=values)
@app.route('/add_skill', methods=['POST'])
def add_skill():
    if 'logged_in' in session:
        lang_id = request.form.get('lang_id')
        rating = request.form.get('rating')
        u_id = session['user_id']

        if not lang_id:
            return redirect(url_for('dashboard'))

        db = get_db_connection()
        try:
            with db.cursor() as cursor:
                sql = "INSERT INTO user_languages (user_id, lang_id, status) VALUES (%s, %s, %s)"
                cursor.execute(sql, (u_id, lang_id, rating))
            db.commit() # Ensure the skill is saved before connection closes
        except Exception as e:
            print(f"Add Skill Error: {e}")
        finally:
            db.close()
    return redirect(url_for('dashboard'))

@app.route('/remove_skill/<int:skill_id>')
def remove_skill(skill_id):
    if 'logged_in' in session:
        db = get_db_connection()
        try:
            with db.cursor() as cursor:
                sql = "DELETE FROM user_languages WHERE id = %s AND user_id = %s"
                cursor.execute(sql, (skill_id, session['user_id']))
            db.commit()
        finally:
            db.close()
    return redirect(url_for('dashboard'))

@app.route('/find_matches')
def find_matches():
    if 'user_id' not in session:
        return redirect(url_for('auth'))
    
    u_id = session['user_id']
    db = get_db_connection()
    try:
        with db.cursor() as cursor:
            # Added u.gender, u.qualifications, and u.bio to the SELECT
            sql = """
                SELECT u.full_name, u.contact_info, u.gender, u.age, 
                       u.qualifications, u.bio, l.lang_name, ul_expert.status
                FROM users u
                JOIN user_languages ul_expert ON u.id = ul_expert.user_id
                JOIN user_languages ul_learner ON ul_expert.lang_id = ul_learner.lang_id
                JOIN languages l ON ul_expert.lang_id = l.id
                WHERE ul_learner.user_id = %s 
                AND ul_learner.status <= 2.0
                AND ul_expert.status >= 4.0
                AND u.id != %s
            """
            cursor.execute(sql, (u_id, u_id))
            matches = cursor.fetchall()
    finally:
        db.close()
    return render_template('matches.html', matches=matches)

@app.route('/search')
def search():
    if 'logged_in' not in session:
        return redirect(url_for('auth'))

    # Get search input from the user
    search_query = request.args.get('query', '')
    
    db = get_db_connection()
    try:
        with db.cursor() as cursor:
            # Optimized query to get all profile info for the search cards
            sql = """
                SELECT u.full_name, u.contact_info, u.gender, u.age, 
                       u.qualifications, u.bio, l.lang_name, l.category, ul.status
                FROM users u
                JOIN user_languages ul ON u.id = ul.user_id
                JOIN languages l ON ul.lang_id = l.id
                WHERE (u.full_name LIKE %s OR l.lang_name LIKE %s OR l.category LIKE %s)
                AND ul.status > 2.0
                AND u.id != %s
            """
            # Using wildcards for flexible searching
            formatted_query = f"%{search_query}%"
            
            cursor.execute(sql, (
                formatted_query, 
                formatted_query, 
                formatted_query, 
                session['user_id']
            ))
            
            results = cursor.fetchall()
            
    except Exception as e:
        print(f"Search Error: {e}")
        results = []
    finally:
        db.close()

    # Renders the new animated search_results.html
    return render_template('search_results.html', results=results, query=search_query)
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('auth'))

@app.after_request
def add_header(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@app.route('/edit_profile', methods=['GET', 'POST'])
def edit_profile():
    if 'user_id' not in session:
        return redirect(url_for('auth'))

    db = get_db_connection()
    try:
        with db.cursor() as cursor:
            if request.method == 'POST':
                # Get data from the professional form
                f_name = request.form['full_name']
                contact = request.form['contact_info']
                gender = request.form['gender']
                age = request.form['age']
                qual = request.form['qualifications']
                bio = request.form['bio']

                # Update the database
                cursor.execute("""
                    UPDATE users 
                    SET full_name=%s, contact_info=%s, gender=%s, age=%s, qualifications=%s, bio=%s 
                    WHERE id=%s
                """, (f_name, contact, gender, age, qual, bio, session['user_id']))
                db.commit()
                return redirect(url_for('dashboard'))

            # For the GET request: Fetch current user data to fill the form
            cursor.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
            user_data = cursor.fetchone()
            
    finally:
        db.close()

    return render_template('edit_profile.html', user=user_data)

@app.route('/delete_account', methods=['POST'])
def delete_account():
    if 'user_id' in session:
        u_id = session['user_id']
        db = get_db_connection()
        try:
            with db.cursor() as cursor:
                # Delete user skills first (Foreign Key constraint)
                cursor.execute("DELETE FROM user_languages WHERE user_id = %s", (u_id,))
                # Delete user
                cursor.execute("DELETE FROM users WHERE id = %s", (u_id,))
            db.commit()
            session.clear()
            flash("Account deleted. We're sorry to see you go.", "info")
        finally:
            db.close()
    return redirect(url_for('home'))

if __name__ == '__main__':
    app.run(debug=True)