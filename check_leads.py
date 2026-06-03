import sqlite3
import os
from datetime import datetime

# --- Database Logic ---
def adapt_datetime(dt):
    return dt.isoformat()

def convert_datetime(s):
    return datetime.fromisoformat(s.decode())

sqlite3.register_adapter(datetime, adapt_datetime)
sqlite3.register_converter("TIMESTAMP", convert_datetime)

from dotenv import load_dotenv

load_dotenv()
DB_PATH = os.getenv("DB_FILE", "leads.db")

def check_db():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found at {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    c = conn.cursor()
    
    # 1. Total Count
    c.execute("SELECT COUNT(*) FROM leads")
    total = c.fetchone()[0]
    
    print(f"\n📊 TOTAL TWEETS SCANNED: {total}")
    
    if total == 0:
        conn.close()
        return

    # 2. Tier Breakdown
    print("\n--- Breakdown by Tier ---")
    c.execute("SELECT tier, COUNT(*) FROM leads GROUP BY tier ORDER BY COUNT(*) DESC")
    for tier, count in c.fetchall():
        icon = "💎" if "DIAMOND" in tier.upper() else "🥇" if "GOLD" in tier.upper() else "🗑️" if "TRASH" in tier.upper() else "❓"
        print(f"{icon} {tier}: {count}")
        
    # 3. Latest High-Value Leads
    print("\n--- Latest High-Value Leads ---")
    c.execute("SELECT content, user_handle, tier, timestamp FROM leads WHERE tier IN ('Diamond', 'DIAMOND', 'Gold', 'GOLD') ORDER BY timestamp DESC LIMIT 5")
    rows = c.fetchall()
    
    if not rows:
        print("No Diamond/Gold leads yet.")
    else:
        for r in rows:
            print(f"[{r[2]}] @{r[1]}: {r[0][:60]}... ({r[3]})")
            
    conn.close()

if __name__ == "__main__":
    check_db()
