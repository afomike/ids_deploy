"""
Run once to create the SQLite database and a default admin account:

    python3 init_db.py

Then log in with the printed credentials and change the password
(there's no self-registration — an analyst console shouldn't have public
sign-up, so add users this way or extend init_db.py with your own list).
"""
import getpass
import sys

from app import app
from models import db, User


def create_user(username, password, role="admin"):
    with app.app_context():
        db.create_all()

        existing = User.query.filter_by(username=username).first()
        if existing:
            print(f"User '{username}' already exists.")
            return

        user = User(username=username, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        print(f"Created {role} user '{username}'.")


if __name__ == "__main__":
    if len(sys.argv) >= 3:
        create_user(sys.argv[1], sys.argv[2])
    else:
        print("No username/password given — creating default admin (change this password immediately).")
        create_user("admin", "changeme123", role="admin")
