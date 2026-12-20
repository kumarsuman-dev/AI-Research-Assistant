from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import init_db
from app.main import app

# Ensure database tables and seed knowledge entries exist on serverless cold start
init_db()
