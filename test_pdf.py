import fitz
import os

PDF_PATH = "tpe_bulten.pdf"

if not os.path.exists(PDF_PATH):
    print(f"❌ PDF bulunamadı: {PDF_PATH}")
    print("Ana dizine tpe_bulten.pdf koyduğunuzdan emin olun!")
    exit(1)

print(f"✅ PDF bulundu: {PDF_PATH}")
print(f"📄 Dosya boyutu: {os.path.getsize(PDF_PATH)} bytes")

doc = fitz.open(PDF_PATH)
print(f"📖 Sayfa sayısı: {len(doc)}")

# İlk sayfayı oku
print("\n" + "="*80)
print("İLK SAYFANIN İLK 2000 KARAKTERİ:")
print("="*80)
first_page_text = doc[0].get_text()
print(first_page_text[:2000])

# Tüm sayfalardan örnek
print("\n" + "="*80)
print("TÜM SAYFALARDAN ÖRNEKLER (ilk 500 karakter):")
print("="*80)
for page_num in range(min(3, len(doc))):  # İlk 3 sayfa
    print(f"\n--- Sayfa {page_num + 1} ---")
    page_text = doc[page_num].get_text()
    print(page_text[:500])

doc.close()

print("\n" + "="*80)
print("Bu çıktıyı bana gönderin, regex pattern'i düzeltelim!")
print("="*80)
