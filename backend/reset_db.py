import os
from backend.db.session import init_db

db_path = "trading_lab.db"
if os.path.exists(db_path):
    print(f"Removing old {db_path}...")
    os.remove(db_path)

print("Initializing new database scheme...")
init_db()
print("Done!")
