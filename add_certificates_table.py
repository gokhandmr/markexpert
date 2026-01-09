#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MarkExpert - Tescil Belgesi Tablosu Ekleme
Bu script marka tescil belgelerini saklamak için yeni tablo ekler
"""

import sqlite3
import shutil
from datetime import datetime
from pathlib import Path

DB_PATH = "markexpert.db"

def add_certificates_table():
    print("="*50)
    print("  MarkExpert - Tescil Belgesi Tablosu Ekleme")
    print("="*50)
    print()
    
    # Veritabanı yedeği al
    backup_name = f"markexpert_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    print(f"📦 Veritabanı yedeği alınıyor: {backup_name}")
    shutil.copy(DB_PATH, backup_name)
    print("✅ Yedekleme tamamlandı!\n")
    
    # Veritabanına bağlan
    print("🔌 Veritabanına bağlanılıyor...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    try:
        # Tescil belgesi tablosunu oluştur
        print("📋 trademark_certificates tablosu oluşturuluyor...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trademark_certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trademark_id INTEGER NOT NULL,
                customer_id INTEGER NOT NULL,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_size INTEGER,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (trademark_id) REFERENCES user_trademarks (id) ON DELETE CASCADE,
                FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
            )
        ''')
        
        conn.commit()
        print("✅ Tablo başarıyla oluşturuldu!")
        
        # Uploads klasörünü oluştur
        upload_dir = Path("uploads/certificates")
        upload_dir.mkdir(parents=True, exist_ok=True)
        print(f"✅ Upload klasörü oluşturuldu: {upload_dir}")
        
        # Tablo bilgisini göster
        cursor.execute("PRAGMA table_info(trademark_certificates)")
        columns = cursor.fetchall()
        
        print("\n📊 Tablo Yapısı:")
        print("-" * 50)
        for col in columns:
            print(f"  {col[1]:20s} {col[2]:15s} {'NOT NULL' if col[3] else ''}")
        
        print("\n" + "="*50)
        print("✅ İŞLEM BAŞARIYLA TAMAMLANDI!")
        print("="*50)
        print("\n🎉 Artık markalara tescil belgesi yükleyebilirsiniz!")
        print("📍 Belgeler buraya kaydedilecek: uploads/certificates/")
        print()
        
    except Exception as e:
        print(f"\n❌ HATA: {str(e)}")
        conn.rollback()
        print("\n⚠️  Hata oluştu, değişiklikler geri alındı.")
        print(f"💾 Yedek dosyayı geri yükleyebilirsiniz: {backup_name}")
        
    finally:
        conn.close()
        print("🔌 Veritabanı bağlantısı kapatıldı.")

if __name__ == "__main__":
    add_certificates_table()
