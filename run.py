"""Development entry point for the Place Smart application.

Usage:
    flask --app run init-db        # create tables
    flask --app run seed-db        # load sample data
    python run.py                  # start the development server
"""

import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402  (must run after load_dotenv)

app = create_app(os.environ.get("FLASK_CONFIG", "development"))


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=app.config.get("DEBUG", False),
    )
