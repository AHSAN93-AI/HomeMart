"""Seed script: creates one demo user per role (passwords from environment variables)."""

from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from app import create_app
from backend.demo_seed import seed_into_app

BASE_DIR = Path(__file__).resolve().parent


def seed_database(with_demo_data: bool = False) -> None:
    env_path = BASE_DIR / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=False)

    app = create_app()
    created_users = seed_into_app(app, with_demo_data=with_demo_data, quiet=False)
    print(f"Seed complete ({created_users} new users created).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed HomeMart Secure database.")
    parser.add_argument(
        "--with-demo-data",
        action="store_true",
        help="Also seed 100 demo products, customers, suppliers, bills, orders, documents, and security events.",
    )
    args = parser.parse_args()
    seed_database(with_demo_data=args.with_demo_data)


if __name__ == "__main__":
    main()
