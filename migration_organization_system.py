"""
MarkExpert - Multi-Tenant Organization System Migration
Her firma kendi veritabanı alanında izole olarak çalışacak
"""
import sqlite3
from datetime import datetime

DB_PATH = "markexpert.db"

def run_migration():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    print("=" * 60)
    print("MARKEXPERT ORGANIZATION SYSTEM MIGRATION")
    print("=" * 60)
    
    # =====================================================
    # 1. ORGANIZATIONS TABLOSU (Firmalar)
    # =====================================================
    print("\n1. Organizations tablosu olusturuluyor...")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS organizations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            subscription_plan TEXT NOT NULL DEFAULT 'guest',
            max_users INTEGER NOT NULL DEFAULT 1,
            subscription_expires DATE,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    print("   ✓ Organizations tablosu hazir")
    
    # =====================================================
    # 2. USERS TABLOSUNA YENİ SÜTUNLAR EKLE
    # =====================================================
    print("\n2. Users tablosu guncelleniyor...")
    
    # Mevcut sütunları kontrol et
    cursor.execute("PRAGMA table_info(users)")
    existing_columns = [col[1] for col in cursor.fetchall()]
    
    if 'organization_id' not in existing_columns:
        cursor.execute('ALTER TABLE users ADD COLUMN organization_id INTEGER REFERENCES organizations(id)')
        print("   ✓ organization_id sutunu eklendi")
    
    if 'role' not in existing_columns:
        cursor.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'member'")
        print("   ✓ role sutunu eklendi")
    else:
        print("   ✓ role sutunu zaten var")
    
    if 'is_organization_admin' not in existing_columns:
        cursor.execute('ALTER TABLE users ADD COLUMN is_organization_admin BOOLEAN DEFAULT FALSE')
        print("   ✓ is_organization_admin sutunu eklendi")
    
    if 'parent_user_id' not in existing_columns:
        cursor.execute('ALTER TABLE users ADD COLUMN parent_user_id INTEGER REFERENCES users(id)')
        print("   ✓ parent_user_id sutunu eklendi")
    
    # =====================================================
    # 3. CUSTOMERS TABLOSUNA ORGANIZATION_ID EKLE
    # =====================================================
    print("\n3. Customers tablosu guncelleniyor...")
    cursor.execute("PRAGMA table_info(customers)")
    customer_columns = [col[1] for col in cursor.fetchall()]
    
    if 'organization_id' not in customer_columns:
        cursor.execute('ALTER TABLE customers ADD COLUMN organization_id INTEGER REFERENCES organizations(id)')
        print("   ✓ organization_id sutunu eklendi")
    
    if 'created_by_user_id' not in customer_columns:
        cursor.execute('ALTER TABLE customers ADD COLUMN created_by_user_id INTEGER REFERENCES users(id)')
        print("   ✓ created_by_user_id sutunu eklendi")
    
    # =====================================================
    # 4. USER_TRADEMARKS TABLOSUNA ORGANIZATION_ID EKLE
    # =====================================================
    print("\n4. User_trademarks tablosu guncelleniyor...")
    cursor.execute("PRAGMA table_info(user_trademarks)")
    trademark_columns = [col[1] for col in cursor.fetchall()]
    
    if 'organization_id' not in trademark_columns:
        cursor.execute('ALTER TABLE user_trademarks ADD COLUMN organization_id INTEGER REFERENCES organizations(id)')
        print("   ✓ organization_id sutunu eklendi")
    
    if 'created_by_user_id' not in trademark_columns:
        cursor.execute('ALTER TABLE user_trademarks ADD COLUMN created_by_user_id INTEGER REFERENCES users(id)')
        print("   ✓ created_by_user_id sutunu eklendi")
    
    # =====================================================
    # 5. SIMILARITY_SEARCHES TABLOSUNA ORGANIZATION_ID EKLE
    # =====================================================
    print("\n5. Similarity_searches tablosu guncelleniyor...")
    cursor.execute("PRAGMA table_info(similarity_searches)")
    similarity_columns = [col[1] for col in cursor.fetchall()]
    
    if 'organization_id' not in similarity_columns:
        cursor.execute('ALTER TABLE similarity_searches ADD COLUMN organization_id INTEGER REFERENCES organizations(id)')
        print("   ✓ organization_id sutunu eklendi")
    
    # =====================================================
    # 6. SUPER ADMIN ORGANIZASYONU OLUŞTUR
    # =====================================================
    print("\n6. Super Admin organizasyonu olusturuluyor...")
    cursor.execute('''
        INSERT OR IGNORE INTO organizations (id, name, subscription_plan, max_users, is_active)
        VALUES (999, 'MarkExpert Super Admin', 'super_admin', 999, TRUE)
    ''')
    print("   ✓ Super Admin organizasyonu olusturuldu (ID: 999)")
    
    # =====================================================
    # 7. SUPER ADMIN KULLANICISI OLUŞTUR
    # =====================================================
    print("\n7. Super Admin kullanicisi olusturuluyor...")
    
    import hashlib
    super_admin_password = hashlib.sha256('superadmin2025'.encode()).hexdigest()
    
    cursor.execute('''
        INSERT OR IGNORE INTO users 
        (id, email, password_hash, full_name, company, role, organization_id, is_organization_admin, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        999,
        'super@markexpert.com',
        super_admin_password,
        'Super Admin',
        'MarkExpert Technologies',
        'super_admin',
        999,
        True,
        datetime.now().isoformat()
    ))
    print("   ✓ Super Admin kullanicisi olusturuldu")
    print("   📧 Email: super@markexpert.com")
    print("   🔑 Sifre: superadmin2025")
    
    # =====================================================
    # 8. MEVCUT DEMO KULLANICIYI GÜNCELLE
    # =====================================================
    print("\n8. Demo kullanici guncelleniyor...")
    
    # Demo organizasyonu oluştur
    cursor.execute('''
        INSERT OR IGNORE INTO organizations (id, name, subscription_plan, max_users)
        VALUES (1, 'Demo Organization', 'pro', 3)
    ''')
    
    # Demo kullanıcısını güncelle
    cursor.execute('''
        UPDATE users 
        SET organization_id = 1, 
            role = 'organization_admin',
            is_organization_admin = TRUE
        WHERE email = 'demo@markexpert.com'
    ''')
    print("   ✓ Demo kullanici organization'a baglandi")
    
    # Mevcut müşterileri demo organization'a bağla
    cursor.execute('''
        UPDATE customers 
        SET organization_id = 1, 
            created_by_user_id = (SELECT id FROM users WHERE email = 'demo@markexpert.com')
        WHERE organization_id IS NULL
    ''')
    
    # Mevcut markaları demo organization'a bağla
    cursor.execute('''
        UPDATE user_trademarks 
        SET organization_id = 1,
            created_by_user_id = (SELECT id FROM users WHERE email = 'demo@markexpert.com')
        WHERE organization_id IS NULL
    ''')
    
    print("   ✓ Mevcut veriler demo organization'a baglandi")
    
    conn.commit()
    
    # =====================================================
    # 9. ÖZET BİLGİ
    # =====================================================
    print("\n" + "=" * 60)
    print("MIGRATION TAMAMLANDI!")
    print("=" * 60)
    
    cursor.execute("SELECT COUNT(*) FROM organizations")
    org_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM users")
    user_count = cursor.fetchone()[0]
    
    print(f"\n📊 Sistem Durumu:")
    print(f"   • Organizasyon sayisi: {org_count}")
    print(f"   • Kullanici sayisi: {user_count}")
    print(f"\n🔐 Giris Bilgileri:")
    print(f"   Super Admin: super@markexpert.com / superadmin2025")
    print(f"   Demo User: demo@markexpert.com / demo123")
    print("\n✅ Sistem cok-firmali (multi-tenant) yapisina gecti!")
    print("=" * 60)
    
    conn.close()

if __name__ == "__main__":
    try:
        run_migration()
    except Exception as e:
        print(f"\n❌ HATA: {e}")
        import traceback
        traceback.print_exc()
