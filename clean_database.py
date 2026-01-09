import sqlite3
import shutil
from datetime import datetime

DB_PATH = "markexpert.db"

# Yedek al
backup_name = f"markexpert_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
shutil.copy(DB_PATH, backup_name)
print(f"✅ Veritabanı yedeği alındı: {backup_name}")

try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # SQLite'da ALTER TABLE DROP COLUMN desteklenmediği için yeni tablo oluşturup kopyalayacağız
    
    print("\n📊 Mevcut user_trademarks yapısı kontrol ediliyor...")
    cursor.execute("PRAGMA table_info(user_trademarks)")
    columns = cursor.fetchall()
    print(f"   Kolonlar: {[col[1] for col in columns]}")
    
    # Yeni tablo oluştur (country ve contact_no olmadan)
    print("\n🔨 Yeni tablo oluşturuluyor...")
    cursor.execute('''
        CREATE TABLE user_trademarks_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            customer_id INTEGER,
            name TEXT NOT NULL,
            applicant TEXT NOT NULL,
            sector TEXT,
            classes TEXT NOT NULL,
            application_date TEXT,
            renewal_date TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        )
    ''')
    
    # Veriyi kopyala
    print("📦 Veriler yeni tabloya taşınıyor...")
    cursor.execute('''
        INSERT INTO user_trademarks_new 
        (id, user_id, customer_id, name, applicant, sector, classes, application_date, renewal_date, created_at)
        SELECT id, user_id, customer_id, name, applicant, sector, classes, application_date, renewal_date, created_at
        FROM user_trademarks
    ''')
    
    # Eski tabloyu sil
    print("🗑️  Eski tablo siliniyor...")
    cursor.execute("DROP TABLE user_trademarks")
    
    # Yeni tabloyu yeniden adlandır
    print("✏️  Yeni tablo adlandırılıyor...")
    cursor.execute("ALTER TABLE user_trademarks_new RENAME TO user_trademarks")
    
    conn.commit()
    
    # Kontrol et
    print("\n✅ İşlem tamamlandı!")
    cursor.execute("PRAGMA table_info(user_trademarks)")
    new_columns = cursor.fetchall()
    print(f"   Yeni kolonlar: {[col[1] for col in new_columns]}")
    
    cursor.execute("SELECT COUNT(*) FROM user_trademarks")
    count = cursor.fetchone()[0]
    print(f"   Toplam marka: {count}")
    
except Exception as e:
    print(f"\n❌ HATA: {e}")
    print(f"   Yedek dosyayı geri yükleyebilirsiniz: {backup_name}")
    conn.rollback()
finally:
    conn.close()

print("\n✅ Artık backend'i başlatabilirsiniz:")
print("py main_FINAL_CLEAN.py")
