import psycopg2
from config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, database=DB_NAME, user=DB_USER, password=DB_PASSWORD)
cur = conn.cursor()
cur.execute("ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS cover_letter TEXT;")
conn.commit()
cur.close()
conn.close()
print("Column added!")
