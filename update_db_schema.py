"""
Mevcut veritabanını yeni marka yapısına güncelleyen script
Eski markalar kaybolmaz, yeni kolonlar eklenir
"""
import sqlite3
import os

DB_PATH = "markexpert.db"

if not os.path.exists(DB_PATH):
    print(f"❌ {DB_PATH} bulunamadı!")
    print("İlk kez çalıştırılıyorsa backend'i başlatın, veritabanı otomatik oluşacak.")
    exit(1)

print(f"📊 Veritabanı bulundu: {DB_PATH}")
print("🔄 Güncelleme başlıyor...")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

try:
    # Önce mevcut yapıyı kontrol et
    cursor.execute("PRAGMA table_info(user_trademarks)")
    existing_columns = {col[1] for col in cursor.fetchall()}
    print(f"\n📋 Mevcut kolonlar: {existing_columns}")
    
    # Yeni kolonları ekle
    new_columns = {
        'applicant': 'TEXT',
        'application_date': 'TEXT',
        'country': 'TEXT',
        'contact_no': 'TEXT'
    }
    
    added = []
    for col_name, col_type in new_columns.items():
        if col_name not in existing_columns:
            try:
                cursor.execute(f"ALTER TABLE user_trademarks ADD COLUMN {col_name} {col_type}")
                added.append(col_name)
                print(f"  ✅ '{col_name}' kolonu eklendi")
            except sqlite3.OperationalError as e:
                print(f"  ⚠️  '{col_name}' eklenemedi: {e}")
        else:
            print(f"  ℹ️  '{col_name}' zaten var")
    
    # Eski kolonları kontrol et (registration_date, expiry_date kalmış olabilir)
    old_columns = {'registration_date', 'expiry_date'}
    remaining_old = old_columns.intersection(existing_columns)
    if remaining_old:
        print(f"\n⚠️  Eski kolonlar hala mevcut: {remaining_old}")
        print("   Bu kolonlar silindi ama eski datalar kaybolmaz")
    
    conn.commit()
    
    # Güncel yapıyı göster
    cursor.execute("PRAGMA table_info(user_trademarks)")
    all_columns = cursor.fetchall()
    
    print("\n📋 Güncel user_trademarks tablosu:")
    for col in all_columns:
        print(f"  - {col[1]} ({col[2]})")
    
    # Mevcut kayıtları göster
    cursor.execute("SELECT COUNT(*) FROM user_trademarks")
    count = cursor.fetchone()[0]
    print(f"\n💾 Toplam {count} marka kaydı mevcut")
    
    if added:
        print(f"\n✅ {len(added)} yeni kolon eklendi: {', '.join(added)}")
    else:
        print("\n✅ Tüm kolonlar zaten mevcut, güncelleme gerekmedi")
    
    print("\n🎉 İşlem tamamlandı! Backend'i yeniden başlatabilirsiniz.")
    
except Exception as e:
    print(f"\n❌ Hata oluştu: {e}")
    import traceback
    traceback.print_exc()
finally:
    conn.close()
