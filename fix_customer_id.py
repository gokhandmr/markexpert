import sqlite3

conn = sqlite3.connect('markexpert.db')
cursor = conn.cursor()

# Happy Center ID
cursor.execute("SELECT id FROM customers WHERE company_name LIKE '%Happy%'")
result = cursor.fetchone()
if result:
    happy_id = result[0]
    print(f"Happy Center ID: {happy_id}")
    
    # NULL customer_id olan markalari bul
    cursor.execute("SELECT id, name FROM trademarks WHERE customer_id IS NULL ORDER BY id DESC LIMIT 10")
    marks = cursor.fetchall()
    
    if marks:
        print(f"\n{len(marks)} marka bulundu, baglanıyor...")
        for m in marks:
            cursor.execute("UPDATE trademarks SET customer_id = ? WHERE id = ?", (happy_id, m[0]))
            print(f"  OK {m[1]} (ID:{m[0]}) -> Musteri {happy_id}")
        conn.commit()
        print("\nTamamlandi!")
    else:
        print("Tum markalar zaten bagli!")
else:
    print("Happy Center bulunamadi!")

conn.close()
