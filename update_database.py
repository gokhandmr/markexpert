import sqlite3

DB_PATH = "markexpert.db"

try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # customer_id alanını ekle
    cursor.execute("ALTER TABLE user_trademarks ADD COLUMN customer_id INTEGER")
    
    conn.commit()
    print("✅ customer_id alanı başarıyla eklendi!")
    
except sqlite3.OperationalError as e:
    if "duplicate column name" in str(e):
        print("ℹ️ customer_id alanı zaten mevcut.")
    else:
        print(f"❌ Hata: {e}")
except Exception as e:
    print(f"❌ Beklenmeyen hata: {e}")
finally:
    conn.close()

print("\n✅ Veritabanı güncellendi! Şimdi backend'i başlatabilirsiniz:")
print("py main_WITH_CUSTOMER_LINK.py")
