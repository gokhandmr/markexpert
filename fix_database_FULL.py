#!/usr/bin/env python3
"""
MarkExpert - Veritabanı Tam Kurulum ve Düzeltme
Bu script tüm tabloları oluşturur ve demo kullanıcısını ekler
"""

import sqlite3
import hashlib
from datetime import datetime

DB_PATH = "markexpert.db"

def init_full_database():
    """Tüm tabloları oluştur ve demo kullanıcısını ekle"""
    print("=" * 60)
    print("🔧 MarkExpert Veritabanı Kurulumu")
    print("=" * 60)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 1. Users tablosu
    print("\n[1/5] users tablosu oluşturuluyor...")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            company TEXT,
            role TEXT DEFAULT 'user',
            api_key TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    print("✅ users tablosu hazır")
    
    # 2. Activity logs tablosu
    print("\n[2/5] activity_logs tablosu oluşturuluyor...")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action_type TEXT NOT NULL,
            action_title TEXT NOT NULL,
            action_detail TEXT,
            icon_type TEXT,
            icon_color TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    print("✅ activity_logs tablosu hazır")
    
    # 3. User trademarks tablosu
    print("\n[3/5] user_trademarks tablosu oluşturuluyor...")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_trademarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER DEFAULT 1,
            name TEXT NOT NULL,
            applicant TEXT NOT NULL,
            sector TEXT,
            classes TEXT NOT NULL,
            application_date TEXT,
            renewal_date TEXT,
            country TEXT,
            contact_no TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    print("✅ user_trademarks tablosu hazır")
    
    # 4. TPE applications tablosu
    print("\n[4/5] tpe_applications tablosu oluşturuluyor...")
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tpe_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_number TEXT UNIQUE NOT NULL,
            application_date TEXT,
            applicant TEXT,
            trademark TEXT NOT NULL,
            classes TEXT,
            services TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    print("✅ tpe_applications tablosu hazır")
    
    # 5. Demo kullanıcısı ekle/güncelle
    print("\n[5/5] Demo kullanıcısı kontrol ediliyor...")
    cursor.execute("SELECT * FROM users WHERE email = ?", ('demo@markexpert.com',))
    demo_user = cursor.fetchone()
    
    password_hash = hashlib.sha256('demo123'.encode()).hexdigest()
    
    if demo_user:
        print("⚠️  Demo kullanıcısı mevcut, şifre güncelleniyor...")
        cursor.execute('''
            UPDATE users 
            SET password_hash = ?, full_name = ?, company = ?, role = ?, api_key = ?
            WHERE email = ?
        ''', (
            password_hash,
            'Gökhan Yılmaz',
            'MarkExpert Technologies',
            'admin',
            'demo-api-key-123',
            'demo@markexpert.com'
        ))
    else:
        print("➕ Demo kullanıcısı oluşturuluyor...")
        cursor.execute('''
            INSERT INTO users (email, password_hash, full_name, company, role, api_key)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            'demo@markexpert.com',
            password_hash,
            'Gökhan Yılmaz',
            'MarkExpert Technologies',
            'admin',
            'demo-api-key-123'
        ))
    
    conn.commit()
    print("✅ Demo kullanıcısı hazır")
    
    # Özet bilgi
    print("\n" + "=" * 60)
    print("📊 Veritabanı Özeti")
    print("=" * 60)
    
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = cursor.fetchall()
    print(f"\n✅ Toplam {len(tables)} tablo oluşturuldu:")
    for table in tables:
        cursor.execute(f"SELECT COUNT(*) FROM {table[0]}")
        count = cursor.fetchone()[0]
        print(f"   - {table[0]}: {count} kayıt")
    
    # Demo kullanıcı bilgisi
    cursor.execute("SELECT id, email, full_name, company, role FROM users WHERE email = 'demo@markexpert.com'")
    demo = cursor.fetchone()
    
    print("\n" + "=" * 60)
    print("🎉 Kurulum Başarılı!")
    print("=" * 60)
    print("\n📝 Giriş Bilgileri:")
    print(f"   ID: {demo[0]}")
    print(f"   Email: {demo[1]}")
    print(f"   Şifre: demo123")
    print(f"   İsim: {demo[2]}")
    print(f"   Şirket: {demo[3]}")
    print(f"   Rol: {demo[4]}")
    
    print("\n💡 Şimdi yapılacaklar:")
    print("   1. Backend'i başlat: py main.py")
    print("   2. Tarayıcıda index.html'i aç")
    print("   3. Login: demo@markexpert.com / demo123")
    
    conn.close()

if __name__ == "__main__":
    try:
        init_full_database()
    except Exception as e:
        print(f"\n❌ HATA: {e}")
        import traceback
        traceback.print_exc()
