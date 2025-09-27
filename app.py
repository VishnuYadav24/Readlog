import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, g

# --- Configuration ---
app = Flask(__name__)
# IMPORTANT: Session requires a secret key to manage cookies securely.
app.secret_key = 'super_secret_dev_key_do_not_use_in_prod'
DATABASE = 'reading_log.db'

# FIX: Ensure session cookie works correctly on local development root path
app.config['SESSION_COOKIE_PATH'] = '/'

# --- Database Utility Functions ---

def get_db():
    """Connects to the database and ensures it's closed after request."""
    # Check if a connection exists on the global object 'g'
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row # Allows accessing columns by name
    return g.db

@app.teardown_appcontext
def close_connection(exception):
    """Closes the database connection at the end of the request."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    """Initializes the database schema."""
    # Use 'with app.app_context()' to run code outside of a request
    with app.app_context():
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                pages INTEGER,
                status TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            );
        """)
        db.commit()

# --- Authentication Logic ---

@app.route('/', methods=['GET'])
def index():
    """Redirects to login page or dashboard if logged in."""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        # --- DEBUG LOG ---
        print(f"--- Attempting LOGIN for user: {username} ---")
        # ---------------

        db = get_db()
        try:
            # Look up user
            # NOTE: Passwords must be hashed in a real application!
            user = db.execute('SELECT * FROM users WHERE username = ? AND password = ?', 
                              (username, password)).fetchone()
            
            if user:
                # SUCCESS: Set user_id in session and redirect to dashboard
                session['user_id'] = user['id']
                
                # --- DEBUG LOG ---
                print(f"--- LOGIN SUCCESS. Redirecting to dashboard (User ID: {user['id']}) ---")
                # ---------------
                
                # Using 302 (Found) which is standard for post-login redirects
                return redirect(url_for('dashboard'), code=302) 
            else:
                # FAILURE: Invalid credentials
                error = 'Invalid username or password.'
                # --- DEBUG LOG ---
                print("--- LOGIN FAILED: Invalid credentials ---")
                # ---------------
        except Exception as e:
            print(f"Login Database Error: {e}")
            error = 'A database error occurred during login. Check server logs.'
            
    # Render template for GET or failed POST requests
    return render_template('login.html', error=error, mode='login')

@app.route('/register', methods=['POST'])
def register():
    """Handles new user registration."""
    username = request.form.get('username')
    password = request.form.get('password')
    
    # --- DEBUG LOG ---
    print(f"--- Attempting REGISTER for user: {username} ---")
    # ---------------

    db = get_db()
    try:
        # 1. Attempt to insert new user
        # NOTE: In a real application, hash the password before inserting!
        db.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
        db.commit()
        
        # 2. Log the user in immediately after successful registration
        user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        
        if user:
            session['user_id'] = user['id']
            
            # --- DEBUG LOG ---
            print(f"--- REGISTER SUCCESS. Redirecting to dashboard (User ID: {user['id']}) ---")
            # ---------------
            
            return redirect(url_for('dashboard'), code=302)
        else:
            error = 'Registration successful, but failed to log in automatically.'
            return render_template('login.html', error=error, mode='login')

    except sqlite3.IntegrityError:
        # Catch if username (which is unique) already exists
        error = 'Username already exists. Please login instead.'
        # --- DEBUG LOG ---
        print(f"--- REGISTER FAILED: Username already exists ({username}) ---")
        # ---------------
        return render_template('login.html', error=error, mode='signup')
    except Exception as e:
        # Catch other database or runtime errors
        print(f"Registration Error: {e}")
        error = 'An unknown error occurred during registration. Check server logs.'
        return render_template('login.html', error=error, mode='signup')

@app.route('/logout')
def logout():
    """Logs the user out."""
    session.pop('user_id', None)
    return redirect(url_for('login'))

# --- CRUD Operations for Books ---

def get_user_books(user_id):
    """Retrieves all books for the logged-in user."""
    db = get_db()
    books = db.execute('SELECT * FROM books WHERE user_id = ? ORDER BY id DESC', (user_id,)).fetchall()
    # Convert Row objects to dicts for easier template rendering
    return [dict(book) for book in books]

@app.route('/dashboard')
def dashboard():
    """Main reading log view, requires login."""
    # Check if user_id is in the session (authenticated)
    if 'user_id' not in session:
        # If not, redirect to login page
        return redirect(url_for('login'))
        
    user_id = session['user_id']
    
    # --- DEBUG LOG (To verify session is active) ---
    print(f"--- DASHBOARD LOADED: User ID {user_id} found in session. ---")
    # -----------------------------------------------

    books = get_user_books(user_id)
    
    # Pass user_id and books to the template
    return render_template('dashboard.html', user_id=user_id, books=books)

@app.route('/add', methods=['POST'])
def add_book():
    """Handles creation of a new book entry (CREATE)."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    user_id = session['user_id']
    
    try:
        db = get_db()
        db.execute('INSERT INTO books (user_id, title, author, pages, status) VALUES (?, ?, ?, ?, ?)',
                   (user_id, 
                    request.form['title'], 
                    request.form['author'], 
                    request.form['pages'], 
                    request.form['status']))
        db.commit()
    except Exception as e:
        print(f"Error adding book: {e}")

    return redirect(url_for('dashboard'))

@app.route('/update/<int:book_id>', methods=['POST'])
def update_book(book_id):
    """Handles updating an existing book entry (UPDATE)."""
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    
    try:
        db = get_db()
        db.execute('UPDATE books SET title = ?, author = ?, pages = ?, status = ? WHERE id = ? AND user_id = ?',
                   (request.form['title'],
                    request.form['author'],
                    request.form['pages'],
                    request.form['status'],
                    book_id,
                    user_id))
        db.commit()
    except Exception as e:
        print(f"Error updating book: {e}")

    return redirect(url_for('dashboard'))

@app.route('/delete/<int:book_id>', methods=['POST'])
def delete_book(book_id):
    """Handles deleting a book entry (DELETE)."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    user_id = session['user_id']

    try:
        db = get_db()
        # Important: Ensure the book belongs to the user for security
        db.execute('DELETE FROM books WHERE id = ? AND user_id = ?', (book_id, user_id))
        db.commit()
    except Exception as e:
        print(f"Error deleting book: {e}")

    return redirect(url_for('dashboard'))


if __name__ == '__main__':
    # Initialize the database file if it doesn't exist
    init_db() 
    app.run(debug=True)
