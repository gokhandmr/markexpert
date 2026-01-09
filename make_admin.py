import sqlite3

# Veritabanına bağlan
conn = sqlite3.connect('markexpert.db')
cursor = conn.cursor()

# Test kullanıcısını bul ve admin yap
cursor.execute("""
    UPDATE users 
    SET is_organization_admin = TRUE 
    WHERE email = 'demo@markexpert.com'
""")

conn.commit()

# Kontrol et
cursor.execute("SELECT id, email, full_name, is_organization_admin FROM users WHERE email = 'demo@markexpert.com'")
user = cursor.fetchone()

if user:
    print(f"✅ Kullanıcı güncellendi:")
    print(f"   ID: {user[0]}")
    print(f"   Email: {user[1]}")
    print(f"   Ad Soyad: {user[2]}")
    print(f"   Organization Admin: {user[3]}")
else:
    print("❌ Kullanıcı bulunamadı!")

conn.close()
