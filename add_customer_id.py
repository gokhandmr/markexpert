"""
Trademarks tablosuna customer_id sütunu ekle
"""
import sqlite3

DB_PATH = "markexpert.db"

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# customer_id sütunu var mı kontrol et
cursor.execute("PRAGMA table_info(trademarks)")
columns = [row[1] for row in cursor.fetchall()]

if 'customer_id' not in columns:
    print("✅ customer_id sütunu ekleniyor...")
    cursor.execute('''
        ALTER TABLE trademarks 
        ADD COLUMN customer_id INTEGER REFERENCES customers(id)
    ''')
    conn.commit()
    print("✅ Sütun eklendi!")
else:
    print("⚠️ customer_id sütunu zaten var")

conn.close()
print("✅ Migration tamamlandı!")
