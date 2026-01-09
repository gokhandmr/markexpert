import sqlite3

conn = sqlite3.connect('markexpert.db')
cursor = conn.cursor()

print("=== TEMİZLİK BAŞLIYOR ===")

# Önce sayıları göster
cursor.execute("SELECT COUNT(*) FROM customers")
print(f"Müşteri sayısı: {cursor.fetchone()[0]}")

cursor.execute("SELECT COUNT(*) FROM trademarks")
print(f"Marka sayısı: {cursor.fetchone()[0]}")

cursor.execute("SELECT COUNT(*) FROM similarity_searches")
print(f"Benzerlik araştırması: {cursor.fetchone()[0]}")

# Temizle
cursor.execute("DELETE FROM similar_trademarks")
cursor.execute("DELETE FROM similarity_searches")
cursor.execute("DELETE FROM trademark_certificates")
cursor.execute("DELETE FROM trademarks")
cursor.execute("DELETE FROM customer_files")
cursor.execute("DELETE FROM customers")
cursor.execute("DELETE FROM whatsapp_reminders")

conn.commit()

print("\n✅ TÜM VERİLER TEMİZLENDİ!")
print("Şimdi panelden yeni müşteri ve markalar ekleyebilirsin.")

conn.close()
