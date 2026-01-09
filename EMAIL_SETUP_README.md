# 📧 E-POSTA SİSTEMİ KURULUM KILAVUZU

## ✅ YAPILAN DEĞİŞİKLİKLER

### Frontend (index.html)

1. **Yazdır Butonu → E-posta Butonu**
   - Marka kartlarındaki yazdır butonu kaldırıldı
   - Yerine mor renkli e-posta butonu eklendi
   - Icon: `fa-envelope`

2. **E-posta Modal Eklendi**
   - Modern, profesyonel tasarım
   - 2 seçenek: "Kendime Gönder" (default) / "Müşteriye Gönder"
   - Dinamik önizleme sistemi
   - Müşterinin e-postası yoksa uyarı

3. **JavaScript Fonksiyonları**
   - `openEmailCertificateModal()` - Modal'ı aç
   - `closeEmailModal()` - Modal'ı kapat
   - `updateEmailPreview()` - Seçime göre önizleme güncelle
   - `sendCertificateEmail()` - E-posta gönder

### Backend (main.py)

1. **E-posta Kütüphaneleri Eklendi**
   ```python
   import smtplib
   from email.mime.text import MIMEText
   from email.mime.multipart import MIMEMultipart
   from email.mime.application import MIMEApplication
   ```

2. **Yeni Endpoint**
   ```
   POST /api/trademarks/{trademark_id}/send-certificate
   ```

3. **E-posta İçeriği**
   - **Kendime Gönder**: Basit konu + belge
   - **Müşteriye Gönder**: Profesyonel mesaj + belge
   - PDF ek dosya olarak eklenir

---

## 🚀 KULLANIM

### 1. Modal Açma
```javascript
openEmailCertificateModal(
    trademarkId,      // Marka ID
    trademarkName,    // Marka adı
    customerEmail,    // Müşteri e-postası
    customerName      // Müşteri adı
)
```

### 2. E-posta Seçenekleri

#### Kendime Gönder (Default)
- ✅ Kendi e-posta adresinize gönderilir
- 📧 `demo@markexpert.com`
- 📄 Konu: `{Marka Adı} - Tescil Belgesi`

#### Müşteriye Gönder
- ✅ Müşteri e-posta adresine gönderilir
- ⚠️ E-posta yoksa hata verir
- 📧 Gönderici: `noreply@markexpert.com.tr`
- 📄 Konu: `{Marka Adı} Markası Tescil Belgesi`

---

## ⚙️ GERÇEK E-POSTA SUNUCUSU İÇİN AYARLAR

### main.py'de Değiştirilmesi Gerekenler:

```python
# E-posta ayarları (20-30. satır civarı)
SMTP_SERVER = "smtp.gmail.com"              # Gmail kullanıyorsanız
SMTP_PORT = 587
SMTP_USER = "noreply@markexpert.com.tr"     # Gerçek e-posta adresiniz
SMTP_PASSWORD = "your-app-password"          # Gerçek şifreniz

# Demo modunu kapat (100. satır civarı)
# Bu satırları uncomment edin:
try:
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
except Exception as e:
    raise HTTPException(status_code=500, detail=f"E-posta gönderilemedi: {str(e)}")
```

### Gmail için Özel Ayarlar:

1. **2FA Etkinleştirin**
   - Google Hesap → Güvenlik → 2 Adımlı Doğrulama

2. **Uygulama Şifresi Oluşturun**
   - Google Hesap → Güvenlik → Uygulama şifreleri
   - "Mail" seçin → Şifre oluşturun
   - Bu şifreyi `SMTP_PASSWORD` olarak kullanın

3. **Alternatif: "Daha az güvenli uygulamalara izin ver"**
   - Önerilmez! Sadece test için.

### Profesyonel Çözüm: SendGrid / AWS SES

```python
# SendGrid örneği
import sendgrid
from sendgrid.helpers.mail import Mail, Attachment, FileContent, FileName

SENDGRID_API_KEY = "your-api-key"

message = Mail(
    from_email='noreply@markexpert.com.tr',
    to_emails=to_email,
    subject=subject,
    plain_text_content=body
)

# Belge ekle
with open(file_path, 'rb') as f:
    data = f.read()
    encoded = base64.b64encode(data).decode()

attachment = Attachment(
    FileContent(encoded),
    FileName(cert[1]),
    FileType('application/pdf')
)
message.attachment = attachment

sg = sendgrid.SendGridAPIClient(SENDGRID_API_KEY)
response = sg.send(message)
```

---

## 🎨 UI TASARIM

### Modal Görünümü
```
┌─────────────────────────────────────┐
│ 💜 Tescil Belgesi Gönder      [X]   │
├─────────────────────────────────────┤
│                                     │
│ ⚪ Kendime Gönder (Default)         │
│   └─ Kendi e-posta adresinize      │
│                                     │
│ ⚪ Müşteriye Gönder                 │
│   └─ Müvekkil e-posta adresine     │
│                                     │
│ ┌─────────────────────────────────┐ │
│ │ ℹ️ Alıcı: demo@markexpert.com   │ │
│ │ 📧 Konu: {Marka} - Tescil Belgesi│ │
│ └─────────────────────────────────┘ │
│                                     │
│ 📎 Tescil belgesi PDF ek olarak    │
│    eklenecektir.                    │
│                                     │
│ [İptal]  [✉️ Gönder]               │
└─────────────────────────────────────┘
```

### Marka Kartı Butonları
```
┌──────────────────────────────┐
│ 🔄 Değiştir                  │
│ 👁️  Görüntüle                │
│ ✉️  E-posta Gönder (YENİ!)  │
│ 🗑️  Sil                      │
└──────────────────────────────┘
```

---

## 📝 E-POSTA ŞABLONLARİ

### Kendime Gönder
```
Konu: {Marka Adı} - Tescil Belgesi

Sayın Kullanıcı,

{Marka Adı} markasına ait tescil belgesi ekte yer almaktadır.

Bu belge MarkExpert sistemi üzerinden otomatik olarak gönderilmiştir.

Saygılarımızla,
MarkExpert Ekibi
```

### Müşteriye Gönder
```
Konu: {Marka Adı} Markası Tescil Belgesi

Sayın {Müşteri Adı},

{Marka Adı} markasına ait tescil belgesi ekte yer almaktadır.

Belgede herhangi bir sorun olması durumunda lütfen bizimle iletişime geçiniz.

Saygılarımızla,
MarkExpert Patent ve Marka Ofisi

---
Bu e-posta noreply@markexpert.com.tr adresinden gönderilmiştir.
```

---

## 🧪 TEST

### 1. Frontend Test
```bash
# Backend'i başlat
py main.py

# Tarayıcıda:
1. Müşteri detay sayfası
2. Marka kartına git
3. ✉️ E-posta butonu
4. Modal açılır ✅
5. "Kendime Gönder" seç
6. [Gönder] butonu
7. Başarı mesajı ✅
```

### 2. Backend Test (Demo Mode)
```bash
# Terminal'de:
POST http://localhost:8000/api/trademarks/1/send-certificate
Body: {
    "to_self": true,
    "customer_email": null,
    "customer_name": "Test Müşteri",
    "trademark_name": "TEST MARKA"
}

Response: {
    "success": true,
    "message": "E-posta demo@markexpert.com adresine gönderildi",
    "recipient": "demo@markexpert.com",
    "subject": "TEST MARKA - Tescil Belgesi"
}
```

### 3. Müşteriye Gönder Test
```javascript
// Modal'da "Müşteriye Gönder" seç
// Müşteri e-postası varsa: ✅ Gönder
// Müşteri e-postası yoksa: ❌ Hata mesajı
```

---

## ⚠️ HATA DURMLARI

### 1. Müşteri E-postası Yok
```javascript
// Frontend kontrolü
if (!toSelf && !currentEmailData.customerEmail) {
    showNotification('error', 'Bu müşterinin kayıtlı e-posta adresi yok!');
    return;
}
```

### 2. Tescil Belgesi Yok
```python
# Backend kontrolü
if not cert:
    raise HTTPException(status_code=404, detail="Tescil belgesi bulunamadı")
```

### 3. SMTP Hatası
```python
# Gerçek SMTP kullanılırsa
try:
    server.send_message(msg)
except Exception as e:
    raise HTTPException(status_code=500, detail=f"E-posta gönderilemedi: {str(e)}")
```

---

## 📊 ACTIVITY LOG

E-posta gönderme işlemi activity log'a kaydedilir:

```python
log_activity(
    1,                                          # User ID
    'email_sent',                               # Action type
    'Tescil belgesi e-posta ile gönderildi',   # Description
    f"Trademark: {trademark_name}, To: {to_email}", # Details
    'send',                                     # Icon
    'purple'                                    # Color
)
```

---

## 🎯 ÖZELLİKLER

✅ Modal tasarımı
✅ 2 seçenek (kendime/müşteriye)
✅ Dinamik önizleme
✅ E-posta yoksa uyarı
✅ PDF ek dosya
✅ Activity log kaydı
✅ Hata yönetimi
✅ Responsive tasarım
✅ Icon gösterimi
✅ Başarı bildirimleri

---

## 📦 GEREKLİ PAKETLER

```bash
# Python tarafı (zaten yüklü)
pip install fastapi uvicorn

# E-posta için ek paket gerekmez (built-in)
# Ancak SendGrid kullanacaksanız:
pip install sendgrid
```

---

## 🔐 GÜVENLİK

### Production İçin Öneriler:

1. **SMTP Şifrelerini .env'de saklayın**
   ```python
   from dotenv import load_dotenv
   load_dotenv()
   
   SMTP_PASSWORD = os.getenv('SMTP_PASSWORD')
   ```

2. **Rate Limiting ekleyin**
   ```python
   from slowapi import Limiter
   
   @app.post("/api/trademarks/{trademark_id}/send-certificate")
   @limiter.limit("5/minute")  # Dakikada 5 e-posta
   async def send_certificate_email(...):
   ```

3. **E-posta doğrulama**
   ```python
   import re
   
   def is_valid_email(email):
       pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
       return re.match(pattern, email) is not None
   ```

---

## 📞 DESTEK

Sorun olursa:
1. Backend loglarını kontrol edin
2. SMTP ayarlarını doğrulayın
3. Müşteri e-posta adresini kontrol edin
4. Tescil belgesinin yüklenmiş olduğundan emin olun

**Happy Mailing! 📧✨**
