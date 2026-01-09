#!/usr/bin/env python3
"""
MarkExpert - Nice Sınıf Normalize Script
Veritabanındaki 1-9 formatındaki sınıfları 01-09 formatına çevirir
"""

import sqlite3
import re

DB_PATH = "markexpert.db"

def normalize_classes(classes_str):
    """
    Sınıf string'ini normalize et
    Örnek: "1, 4, 25" -> "01, 04, 25"
    """
    if not classes_str:
        return classes_str
    
    # Virgülle ayrılmış sınıfları al
    classes = [c.strip() for c in classes_str.split(',')]
    
    # Her birini 2 basamağa tamamla
    normalized = [c.zfill(2) for c in classes]
    
    return ', '.join(normalized)

def main():
    print("🔄 MarkExpert - Nice Sınıf Normalize Script")
    print("=" * 50)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # user_trademarks tablosunu güncelle
    print("\n📋 Kullanıcı markaları kontrol ediliyor...")
    cursor.execute("SELECT id, name, classes FROM user_trademarks")
    user_trademarks = cursor.fetchall()
    
    user_updated = 0
    for tm_id, name, classes in user_trademarks:
        if classes:
            normalized = normalize_classes(classes)
            if normalized != classes:
                cursor.execute("UPDATE user_trademarks SET classes = ? WHERE id = ?", (normalized, tm_id))
                print(f"  ✅ {name}: {classes} → {normalized}")
                user_updated += 1
    
    # tpe_applications tablosunu güncelle
    print("\n📋 TPE başvuruları kontrol ediliyor...")
    cursor.execute("SELECT id, trademark, classes FROM tpe_applications")
    tpe_apps = cursor.fetchall()
    
    tpe_updated = 0
    for app_id, trademark, classes in tpe_apps:
        if classes:
            normalized = normalize_classes(classes)
            if normalized != classes:
                cursor.execute("UPDATE tpe_applications SET classes = ? WHERE id = ?", (normalized, app_id))
                if tpe_updated < 5:  # İlk 5 tanesini göster
                    print(f"  ✅ {trademark}: {classes} → {normalized}")
                tpe_updated += 1
    
    if tpe_updated > 5:
        print(f"  ... ve {tpe_updated - 5} tane daha")
    
    # Değişiklikleri kaydet
    conn.commit()
    conn.close()
    
    print("\n" + "=" * 50)
    print(f"✅ Tamamlandı!")
    print(f"   Kullanıcı markaları: {user_updated} güncelleme")
    print(f"   TPE başvuruları: {tpe_updated} güncelleme")
    print(f"   Toplam: {user_updated + tpe_updated} kayıt güncellendi")
    print("\n💡 Artık sınıf eşleşmeleri doğru çalışacak!")

if __name__ == "__main__":
    main()
