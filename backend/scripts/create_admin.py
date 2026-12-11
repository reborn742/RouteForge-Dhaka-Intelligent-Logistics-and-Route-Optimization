
import re
import sys
from getpass import getpass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import get_password_hash
from app.db.session import SessionLocal
from app.models.user import User


def main() -> None:
    print("\nRouteForge — Initial Administrator Setup")
    print("----------------------------------------")

    email = input("Administrator email: ").strip().lower()

    if len(email) > 254 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        print("Error: Enter a valid email address.")
        raise SystemExit(1)

    full_name = input("Full name: ").strip()

    if not full_name or len(full_name) > 120:
        print("Error: Full name must contain 1–120 characters.")
        raise SystemExit(1)

    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")

    if len(password) < 12:
        print("Error: Password must contain at least 12 characters.")
        raise SystemExit(1)

    if password != confirmation:
        print("Error: Passwords do not match.")
        raise SystemExit(1)

    if len(password.encode("utf-8")) > 1024:
        print("Error: Password is too long.")
        raise SystemExit(1)

    password_hash = get_password_hash(password)

    with SessionLocal() as db:
        try:
            existing_admin = db.scalar(
                select(User.id)
                .where(User.role == "admin")
                .limit(1)
            )

            if existing_admin is not None:
                print(
                    "Error: An administrator already exists. "
                    "Initial setup is disabled."
                )
                raise SystemExit(1)

            existing_email = db.scalar(
                select(User.id)
                .where(User.email == email)
                .limit(1)
            )

            if existing_email is not None:
                print("Error: This email address is already registered.")
                raise SystemExit(1)

            admin = User(
                email=email,
                full_name=full_name,
                password_hash=password_hash,
                role="admin",
                is_active=True,
            )

            db.add(admin)
            db.commit()
            db.refresh(admin)

            print("\nAdministrator created successfully.")
            print(f"User ID: {admin.id}")
            print(f"Email: {admin.email}")
            print(f"Role: {admin.role}")

        except IntegrityError:
            db.rollback()
            print("Error: Account creation failed due to a database conflict.")
            raise SystemExit(1)


if __name__ == "__main__":
    main()
