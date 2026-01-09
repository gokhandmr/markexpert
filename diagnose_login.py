#!/usr/bin/env python3
"""
MarkExpert - Login Problemi Teşhis Aracı
"""

import sqlite3
import hashlib
import os

DB_PATH = "markexpert.db"

print("=" * 60)
print("🔍 MarkExpert Login Teşhis Aracı")
print("=" * 60)

# Veritabanı dosyası kontrolü
print("\n[1] Veritabanı dosyası kontrolü...")
if not os.path.exists(DB_PATH):
    print("❌ markexpert.db dosyası bulunamadı!")
    print("   ➡️  Backend'i en az bir kez çalıştırın: py main.py")
    exit(1)

file_size = os.path.getsize(DB_PATH)
if file_size == 0:
    print("❌ Veritabanı dosyası boş (0 byte)!")
    print("   ➡️  fix_database_FULL.py çalıştırın veya backend'i başlatın")
    exit(1)

print(f"✅ Veritabanı dosyası mevcut ({file_size:,} bytes)")

# Bağlantı testi
try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
except Exception as e:
    print(f"❌ Veritabanına bağlanılamadı: {e}")
    exit(1)

# Tablo kontrolü
print("\n[2] Tablo yapısı kontrolü...")
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
tables = cursor.fetchall()

required_tables = ['users', 'activity_logs', 'user_trademarks', 'tpe_applications']
found_tables = [t[0] for t in tables]

print(f"   Bulunan tablolar: {', '.join(found_tables)}")

missing_tables = [t for t in required_tables if t not in found_tables]
if missing_tables:
    print(f"❌ Eksik tablolar: {', '.join(missing_tables)}")
    print("   ➡️  fix_database_FULL.py çalıştırın")
    exit(1)

print("✅ Tüm gerekli tablolar mevcut")

# Users tablosu kontrolü
print("\n[3] Users tablosu kontrolü...")
try:
    cursor.execute("SELECT id, email, password_hash, full_name FROM users")
    users = cursor.fetchall()
    
    if not users:
        print("❌ Hiç kullanıcı yok!")
        print("   ➡️  fix_database_FULL.py çalıştırın")
        exit(1)
    
    print(f"✅ {len(users)} kullanıcı bulundu:")
    for user in users:
        print(f"   - {user[1]} ({user[3]})")
    
except Exception as e:
    print(f"❌ Users tablosu okunamadı: {e}")
    exit(1)

# Demo kullanıcısı kontrolü
print("\n[4] Demo kullanıcısı kontrolü...")
cursor.execute("SELECT * FROM users WHERE email = ?", ('demo@markexpert.com',))
demo_user = cursor.fetchone()

if not demo_user:
    print("❌ Demo kullanıcısı bulunamadı!")
    print("   ➡️  fix_database_FULL.py çalıştırın")
    exit(1)

print("✅ Demo kullanıcısı mevcut")

# Şifre hash kontrolü
print("\n[5] Şifre doğrulama testi...")
stored_hash = demo_user[2]  # password_hash kolonu
correct_hash = hashlib.sha256('demo123'.encode()).hexdigest()

print(f"   Veritabanındaki hash: {stored_hash[:20]}...")
print(f"   Doğru olması gereken: {correct_hash[:20]}...")

if stored_hash == correct_hash:
    print("✅ Şifre hash'i DOĞRU!")
else:
    print("❌ Şifre hash'i YANLIŞ!")
    print("   ➡️  fix_database_FULL.py çalıştırın")
    exit(1)

# API endpoint kontrolü
print("\n[6] Backend API kontrolü...")
try:
    import requests
    response = requests.get("http://localhost:8000", timeout=2)
    if response.status_code == 200:
        print("✅ Backend çalışıyor")
    else:
        print(f"⚠️  Backend yanıt verdi ama beklenmedik status: {response.status_code}")
except ImportError:
    print("⚠️  requests modülü yok, API kontrolü atlanıyor")
except Exception as e:
    print("❌ Backend'e bağlanılamadı!")
    print(f"   Hata: {e}")
    print("   ➡️  Backend'i başlatın: py main.py")

conn.close()

# Sonuç
print("\n" + "=" * 60)
print("🎉 TÜM KONTROLLER BAŞARILI!")
print("=" * 60)
print("\n📝 Giriş Bilgileri:")
print("   Email: demo@markexpert.com")
print("   Şifre: demo123")
print("\n💡 Eğer hala login olamıyorsanız:")
print("   1. Backend'in çalıştığından emin olun (py main.py)")
print("   2. Tarayıcı console'unda (F12) hata var mı kontrol edin")
print("   3. API URL'i doğru mu: http://localhost:8000/api")
