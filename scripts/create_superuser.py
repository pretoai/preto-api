#!/usr/bin/env python3
"""Create superuser for admin access."""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import get_db_context
from app.core.security import hash_password
from app.repositories.user_repo import UserRepository


async def create_superuser(
    email: str,
    password: str,
    name: str = "Admin",
) -> None:
    """
    Create superuser account.

    Args:
        email: Superuser email
        password: Superuser password
        name: Superuser name
    """
    async with get_db_context() as db:
        user_repo = UserRepository(db)

        # Check if user exists
        existing_user = await user_repo.get_by_email(email)
        if existing_user:
            print(f"❌ User with email {email} already exists")
            return

        # Create superuser
        user = await user_repo.create(
            email=email,
            password_hash=hash_password(password),
            name=name,
            email_verified=True,
            is_superuser=True,
            is_active=True,
        )

        print(f"✅ Superuser created successfully!")
        print(f"   Email: {user.email}")
        print(f"   ID: {user.id}")
        print(f"   Name: {user.name}")


async def main() -> None:
    """Main function."""
    import getpass

    print("🔐 Create Superuser\n")

    email = input("Email: ").strip()
    if not email:
        print("❌ Email is required")
        return

    password = getpass.getpass("Password: ")
    if not password:
        print("❌ Password is required")
        return

    password_confirm = getpass.getpass("Confirm password: ")
    if password != password_confirm:
        print("❌ Passwords do not match")
        return

    name = input("Name (default: Admin): ").strip() or "Admin"

    await create_superuser(email, password, name)


if __name__ == "__main__":
    asyncio.run(main())
