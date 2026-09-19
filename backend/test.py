import os
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv, find_dotenv

# 1. Direct path to .env file
ENV_PATH = Path(r"D:\PADDLE_OCR_2.0\backend\.env")

print("=" * 60)
print("POSTGRESQL DIRECT CONNECTION TEST")
print("=" * 60)

# 2. Check if .env exists and load it
if ENV_PATH.exists():
    print(f"[✓] .env file found at: {ENV_PATH}")
    load_dotenv(dotenv_path=ENV_PATH)
else:
    print(f"[!] Target path not found, searching with find_dotenv()...")
    found = find_dotenv()
    if found:
        print(f"[✓] Found .env at: {found}")
        load_dotenv(found)
    else:
        print("[X] ERROR: Could not locate .env file anywhere!")

# 3. Inspect Loaded Environment Variables
db_name = os.getenv("DB_NAME", "paddle_OCR")
db_user = os.getenv("DB_USER", "postgres")
db_pass = os.getenv("DB_PASSS")
db_port = os.getenv("DB_PORT", "5432")

print("\n--- Loaded Environment Variables ---")
print(f"DB_NAME : {db_name}")
print(f"DB_USER : {db_user}")
print(f"DB_PASSS: {'*****' if db_pass else 'NONE / EMPTY (CRITICAL ISSUE!)'}")
print(f"DB_PORT : {db_port}")
print("------------------------------------\n")

if not db_pass:
    print("[X] CRITICAL ERROR: 'DB_PASSS' key was not found or is empty inside .env!")
    print("    Check 'D:\\PADDLE_OCR_2.0\\backend\\.env' to ensure the key is DB_PASSS.")
    exit(1)

# 4. Attempt Connection via IPv4 (127.0.0.1)
print("Testing Connection 1: IPv4 (127.0.0.1)...")
try:
    conn_ipv4 = psycopg2.connect(
        dbname=db_name,
        user=db_user,
        password=db_pass,
        host="127.0.0.1",
        port=db_port,
        cursor_factory=RealDictCursor
    )
    cursor = conn_ipv4.cursor()
    cursor.execute("SELECT version();")
    ver = cursor.fetchone()
    print("[SUCCESS] Connected successfully via 127.0.0.1!")
    print(f"PostgreSQL Version: {list(ver.values())[0]}\n")
    cursor.close()
    conn_ipv4.close()
except Exception as e:
    print(f"[FAILED] 127.0.0.1 Connection Error: {e}\n")

# 5. Attempt Connection via Localhost (IPv6 / Socket)
print("Testing Connection 2: localhost (IPv6/Socket)...")
try:
    conn_localhost = psycopg2.connect(
        dbname=db_name,
        user=db_user,
        password=db_pass,
        host="localhost",
        port=db_port,
        cursor_factory=RealDictCursor
    )
    cursor = conn_localhost.cursor()
    cursor.execute("SELECT version();")
    ver = cursor.fetchone()
    print("[SUCCESS] Connected successfully via localhost!")
    cursor.close()
    conn_localhost.close()
except Exception as e:
    print(f"[FAILED] Localhost Connection Error: {e}\n")

print("=" * 60)