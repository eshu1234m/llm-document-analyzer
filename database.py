import sqlite3

DATABASE_FILE = 'documents.db'

def get_db_connection():
    """Establishes a connection to the SQLite database."""
    conn = sqlite3.connect(DATABASE_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """
    Initializes the database. This function is idempotent and can be
    safely run multiple times. It creates the 'documents' table if it
    does not already exist.
    """
    conn = get_db_connection()
    try:
        with conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    content TEXT NOT NULL,
                    doc_type TEXT,
                    confidence REAL,
                    missing_fields TEXT,
                    recommendations TEXT,
                    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
        print("Database initialized successfully.")
    except sqlite3.Error as e:
        print(f"An error occurred during database initialization: {e}")
    finally:
        conn.close()

def add_document(filename, content, doc_type, confidence, missing_fields, recommendations):
    """
    Adds a record of a processed document and its analysis to the database.
    Returns the ID of the newly inserted row.
    """
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO documents (filename, content, doc_type, confidence, missing_fields, recommendations)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (filename, content, doc_type, confidence, missing_fields, recommendations))
            conn.commit()
            return cursor.lastrowid
    except sqlite3.Error as e:
        print(f"Database error on insert: {e}")
        return None
    finally:
        conn.close()

