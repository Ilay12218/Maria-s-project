# db_manager.py
# Manages all interactions with the database

from datetime import datetime
from mysql.connector import connect
import hashlib
from constants import DB_CONFIG
from datetime import datetime
from mysql.connector import connect, Error
from mysql.connector import errorcode

class DatabaseManager:
    def __init__(self, host, user, password, database=None):
        self.host = host
        self.user = user
        self.password = password
        self.database = database
        self.conn = None
        self._connect()

    def _connect(self):
        try:
            if self.database:
                self.conn = connect(
                    host=self.host,
                    user=self.user,
                    password=self.password,
                    database=self.database
                )
            else:
                self.conn = connect(
                    host=self.host,
                    user=self.user,
                    password=self.password
                )
        except Error as e:
            
            if getattr(e, "errno", None) == errorcode.ER_BAD_DB_ERROR and self.database:
                tmp = connect(host=self.host, user=self.user, password=self.password)
                cur = tmp.cursor()
                cur.execute(f"CREATE DATABASE {self.database}")
                tmp.commit()
                tmp.close()
                
                self.conn = connect(
                    host=self.host,
                    user=self.user,
                    password=self.password,
                    database=self.database
                )
            else:
                raise

    def reconnect(self, database=None):
        if self.conn:
            self.conn.close()
        if database:
            self.database = database
        self._connect()

    def show_databases(self):
        cursor = self.conn.cursor()
        cursor.execute("SHOW DATABASES")
        return [db[0] for db in cursor]

    def create_database(self, db_name):
        if db_name not in self.show_databases():
            cursor = self.conn.cursor()
            cursor.execute(f"CREATE DATABASE {db_name}")
            print(f"Database {db_name} created successfully.")

    def show_tables(self):
        cursor = self.conn.cursor()
        cursor.execute("SHOW TABLES")
        return [table[0] for table in cursor]

    def create_table(self, table_name, params):
        tables = self.show_tables()
        if table_name not in tables:
            cursor = self.conn.cursor()
            query = f"CREATE TABLE {table_name} {params}"
            cursor.execute(query)
            self.conn.commit()
            print(f"Table {table_name} created successfully.")

    def insert_row(self, table_name, column_names, column_types, column_values):
        cursor = self.conn.cursor()
        query = f"INSERT INTO {table_name} {column_names} VALUES {column_types}"
        cursor.execute(query, column_values)
        self.conn.commit()

    def get_all_rows(self, table_name):
        cursor = self.conn.cursor()
        cursor.execute(f"SELECT * FROM {table_name}")
        return cursor.fetchall()

    def get_rows_with_value(self, table_name, column_name, column_value):
        cursor = self.conn.cursor()
        query = f"SELECT * FROM {table_name} WHERE {column_name} = %s"
        cursor.execute(query, (column_value,))
        return cursor.fetchall()

    # 🔑 New helpers for login
    def hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def verify_user(self, username, password):
        tables = self.show_tables()
        if "users" not in tables:
            return False, "NO_TABLE"

        cursor = self.conn.cursor()
        cursor.execute("SELECT password_hash FROM users WHERE username = %s", (username,))
        row = cursor.fetchone()

        if not row:
            # User not found → create
            self.insert_row("users", "(username, password_hash)", "(%s, %s)", (username, self.hash_password(password)))
            return True, "NEW_USER"

        stored_hash = row[0]
        if stored_hash == self.hash_password(password):
            return True, "OK"
        else:
            return False, "BAD_PASS"
