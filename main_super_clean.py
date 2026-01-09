"""
MarkExpert Backend API
FastAPI ile TPE Marka Takip Sistemi Backend'i

Kurulum:
pip install fastapi uvicorn pymupdf requests sqlalchemy python-multipart

Çalıştırma:
py main.py
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from typing import List, Optional
import requests
import fitz  # PyMuPDF
import re
from datetime import datetime
import sqlite3
from pathlib import Path
import os
import traceback
import hashlib
import secrets
import shutil

app = FastAPI(title="MarkExpert API", version="1.0.0")

# CORS ayarları (Frontend'den erişim için)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Production'da specific domain yap
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== Database Setup ====================
DB_PATH = "markexpert.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # TPE başvuruları tablosu
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tpe_applications (
            application_number TEXT PRIMARY KEY,
            application_date TEXT,
            applicant TEXT,
            trademark TEXT,
            classes TEXT,
            services TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Kullanıcı markaları tablosu
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_trademarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            customer_id INTEGER,
            name TEXT NOT NULL,
            applicant TEXT NOT NULL,
            sector TEXT,
            classes TEXT NOT NULL,
            application_date TEXT,
            renewal_date TEXT,
            country TEXT,
            contact_no TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        )
    ''')
    
    # Kullanıcılar tablosu (Login için)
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
    
    # Aktivite logları tablosu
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
    
    # Müşteriler tablosu
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            customer_type TEXT NOT NULL,
            full_name TEXT,
            company_name TEXT,
            phone TEXT,
            email TEXT,
            address TEXT,
            authorized_person TEXT,
            ownership_type TEXT,
            power_of_attorney_status TEXT,
            billing_name TEXT,
            tax_office TEXT,
            tax_number TEXT,
            billing_address TEXT,
            is_efatura INTEGER DEFAULT 0,
            tags TEXT,
            notes TEXT,
            special_status TEXT,
            payment_habits TEXT,
            delay_reminders TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    
    # Müşteri dosyaları tablosu
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customer_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            file_type TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_size INTEGER,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )
    ''')
    
    # Demo kullanıcı ekle
    cursor.execute('''
        INSERT OR IGNORE INTO users (email, password_hash, full_name, company, role, api_key)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        'demo@markexpert.com',
        hashlib.sha256('demo123'.encode()).hexdigest(),
        'Gökhan Yılmaz',
        'MarkExpert Technologies',
        'admin',
        'demo-api-key-123'
    ))
    
    conn.commit()
    conn.close()

init_db()

# ==================== Models ====================
class Trademark(BaseModel):
    name: str
    applicant: str
    customer_id: Optional[int] = None
    sector: Optional[str] = None
    classes: str
    application_date: Optional[str] = None
    renewal_date: Optional[str] = None

class SearchRequest(BaseModel):
    trademark: str
    threshold: float = 70.0

class SearchResult(BaseModel):
    trademark: str
    similarity_score: float
    similarity_reason: str
    application_number: str
    application_date: str
    applicant: str
    classes: str

class UserLogin(BaseModel):
    email: str
    password: str

class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    company: Optional[str]
    role: str
    api_key: str

class CustomerCreate(BaseModel):
    customer_type: str  # "individual" veya "company"
    full_name: Optional[str] = None
    company_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    authorized_person: Optional[str] = None
    ownership_type: Optional[str] = None  # "individual", "legal", "joint"
    power_of_attorney_status: Optional[str] = None  # "exists", "will_get", "e_devlet"
    billing_name: Optional[str] = None
    tax_office: Optional[str] = None
    tax_number: Optional[str] = None
    billing_address: Optional[str] = None
    is_efatura: bool = False
    tags: Optional[str] = None  # CSV: "VIP,Aktif,Yurtdışı"
    notes: Optional[str] = None
    special_status: Optional[str] = None
    payment_habits: Optional[str] = None
    delay_reminders: Optional[str] = None


# ==================== Helper Functions ====================

def log_activity(user_id: int, action_type: str, action_title: str, action_detail: str = None, icon_type: str = 'circle', icon_color: str = 'blue'):
    """Aktivite logu ekle"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (user_id, action_type, action_title, action_detail, icon_type, icon_color))
        
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"⚠️ Log activity hatası: {e}")

class CustomerResponse(BaseModel):
    id: int
    user_id: int
    customer_type: str
    full_name: Optional[str]
    company_name: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    address: Optional[str]
    authorized_person: Optional[str]
    ownership_type: Optional[str]
    power_of_attorney_status: Optional[str]
    billing_name: Optional[str]
    tax_office: Optional[str]
    tax_number: Optional[str]
    billing_address: Optional[str]
    is_efatura: int
    tags: Optional[str]
    notes: Optional[str]
    special_status: Optional[str]
    payment_habits: Optional[str]
    delay_reminders: Optional[str]
    created_at: str
    updated_at: str

# ==================== PDF Parser ====================
class TPEParser:
    @staticmethod
    def download_pdf(url: str) -> bytes:
        """TPE'den PDF indir"""
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        return response.content
    
    @staticmethod
    def extract_text_from_pdf(pdf_bytes: bytes) -> str:
        """PDF'den metin çıkar"""
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()
        return text
    
    @staticmethod
    def parse_applications(text: str) -> List[dict]:
        """Marka başvurularını parse et"""
        applications = []
        blocks = re.split(r'(?=\(210\))', text)
        
        for block in blocks:
            if not block.strip() or '(210)' not in block:
                continue
            
            app = {}
            
            # (210) Başvuru numarası
            app_num = re.search(r'\(210\)\s*(\S+)', block)
            if app_num:
                app['application_number'] = app_num.group(1).strip()
            
            # (220) Başvuru tarihi
            app_date = re.search(r'\(220\)\s*([\d.]+)', block)
            if app_date:
                app['application_date'] = app_date.group(1).strip()
            
            # (731) Başvuru sahibi
            applicant = re.search(r'\(731\)\s*([^\(]+?)(?=\(|$)', block, re.DOTALL)
            if applicant:
                app['applicant'] = ' '.join(applicant.group(1).split())[:200]
            
            # (540) Marka
            trademark = re.search(r'\(540\)\s*([^\(]+?)(?=\(|$)', block)
            if trademark:
                app['trademark'] = trademark.group(1).strip().lower()
            
            # (511) Sınıflar
            classes = re.search(r'\(511\)\s*([\d\s,]+)', block)
            if classes:
                app['classes'] = classes.group(1).strip()
            
            # (510) Hizmetler
            services = re.search(r'\(510\)\s*([^\(]+?)(?=\(210\)|$)', block, re.DOTALL)
            if services:
                app['services'] = ' '.join(services.group(1).split())[:500]
            
            if 'trademark' in app and app['trademark']:
                applications.append(app)
        
        return applications

# ==================== Similarity Calculator ====================
class SimilarityCalculator:
    @staticmethod
    def levenshtein_distance(s1: str, s2: str) -> int:
        if len(s1) < len(s2):
            return SimilarityCalculator.levenshtein_distance(s2, s1)
        if len(s2) == 0:
            return len(s1)
        
        previous_row = range(len(s2) + 1)
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row
        
        return previous_row[-1]
    
    @staticmethod
    def calculate_similarity(trademark1: str, trademark2: str) -> dict:
        t1 = re.sub(r'\s+', '', trademark1.lower())
        t2 = re.sub(r'\s+', '', trademark2.lower())
        
        lev_distance = SimilarityCalculator.levenshtein_distance(t1, t2)
        max_len = max(len(t1), len(t2))
        lev_similarity = (1 - lev_distance / max_len) * 100 if max_len > 0 else 0
        
        # Substring kontrolü
        substring_match = t1 in t2 or t2 in t1
        
        # Prefix kontrolü
        prefix_len = min(4, len(t1), len(t2))
        prefix_match = t1[:prefix_len] == t2[:prefix_len] if prefix_len > 0 else False
        
        # Skor hesaplama
        score = lev_similarity
        if substring_match:
            score += 15
        if prefix_match:
            score += 10
        score = min(100, score)
        
        # Sebep
        reasons = []
        if score >= 95:
            reasons.append("Tam veya neredeyse tam eşleşme")
        if substring_match:
            reasons.append("Bir marka diğerinin içinde")
        if prefix_match:
            reasons.append("Başlangıç karakterleri aynı")
        if lev_distance <= 2:
            reasons.append(f"Sadece {lev_distance} karakter farkı")
        
        if not reasons:
            reasons.append("Fonetik ve yazılış benzerliği")
        
        return {
            'score': round(score, 2),
            'reason': ', '.join(reasons)
        }

# ==================== API Endpoints ====================

@app.get("/")
def read_root():
    return {
        "name": "MarkExpert API",
        "version": "1.0.0", 
        "status": "active",
        "pdf_support": True
    }

@app.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard():
    """Dashboard HTML sayfası"""
    dashboard_path = Path("index.html")
    if dashboard_path.exists():
        return HTMLResponse(content=dashboard_path.read_text(encoding='utf-8'))
    return HTMLResponse(content="<h1>Dashboard bulunamadı. index.html dosyasını ana dizine koyun.</h1>")

@app.post("/api/auth/login", response_model=UserResponse)
async def login(credentials: UserLogin):
    """Kullanıcı girişi"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    cursor.execute(
        'SELECT * FROM users WHERE email = ? AND password_hash = ?',
        (credentials.email, password_hash)
    )
    user = cursor.fetchone()
    conn.close()
    
    if not user:
        raise HTTPException(status_code=401, detail="Geçersiz email veya şifre")
    
    return UserResponse(
        id=user[0],
        email=user[1],
        full_name=user[3],
        company=user[4],
        role=user[5],
        api_key=user[6]
    )

@app.post("/api/update-database")
async def update_database(background_tasks: BackgroundTasks):
    """TPE'den yeni bülteni indir ve veritabanını güncelle"""
    background_tasks.add_task(process_tpe_bulletin)
    return {"message": "Database güncelleme başlatıldı"}

def process_tpe_bulletin():
    """Arka planda PDF'i işle"""
    try:
        # Dosya yolları
        pdf_path = os.path.abspath("tpe_bulten.pdf")
        db_path = os.path.abspath(DB_PATH)

        print(f"📂 PDF yolu: {pdf_path}")
        print(f"🗂️  DB yolu: {db_path}")

        # PDF oku
        if not os.path.exists(pdf_path):
            print(f"❌ HATA: {pdf_path} bulunamadı!")
            return

        with open(pdf_path, 'rb') as f:
            pdf_bytes = f.read()
        
        print(f"📄 PDF boyutu: {len(pdf_bytes):,} bytes ({len(pdf_bytes)/1024/1024:.2f} MB)")
        print("🔄 PDF parse ediliyor...")

        # Metin çıkar + başvuruları parse et
        text = TPEParser.extract_text_from_pdf(pdf_bytes)
        applications = TPEParser.parse_applications(text)
        print(f"✅ Parse edilen başvuru sayısı: {len(applications)}")

        if len(applications) == 0:
            print("⚠️ UYARI: Hiç başvuru parse edilemedi!")
            print("📝 PDF formatı beklenen formatta değil olabilir:")
            print("   Beklenen: (210) başvuru no, (220) tarih, (540) marka, (731) başvuru sahibi")
            return

        # DB'ye yaz
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        inserted = 0
        updated = 0
        
        for app in applications:
            # Önce kontrol et, var mı?
            cur.execute("SELECT 1 FROM tpe_applications WHERE application_number = ?", 
                       (app.get('application_number'),))
            exists = cur.fetchone()
            
            cur.execute("""
                INSERT OR REPLACE INTO tpe_applications
                (application_number, application_date, applicant, trademark, classes, services)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                app.get('application_number'),
                app.get('application_date'),
                app.get('applicant'),
                app.get('trademark'),
                app.get('classes'),
                app.get('services')
            ))
            
            if exists:
                updated += 1
            else:
                inserted += 1

        conn.commit()
        conn.close()

        # Son durum
        size_after = os.path.getsize(db_path)
        print(f"💾 Yeni kayıt: {inserted}, Güncellenen: {updated}")
        print(f"📊 DB boyutu: {size_after:,} bytes ({size_after/1024:.2f} KB)")
        print("✅ Database güncellendi!")

    except Exception as e:
        print("❌ process_tpe_bulletin hatası:")
        print(traceback.format_exc())

@app.post("/api/search", response_model=List[SearchResult])
async def search_similar(request: SearchRequest):
    """Kullanıcının markasına benzer markaları ara"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT application_number, application_date, applicant, trademark, classes, services FROM tpe_applications")
    rows = cursor.fetchall()
    
    if not rows:
        conn.close()
        raise HTTPException(status_code=404, detail="Veritabanında kayıt yok. Önce /api/update-database çağırın")
    
    results = []
    for row in rows:
        app = {
            'application_number': row[0],
            'application_date': row[1],
            'applicant': row[2],
            'trademark': row[3],
            'classes': row[4]
        }
        
        similarity = SimilarityCalculator.calculate_similarity(
            request.trademark, 
            app['trademark']
        )
        
        if similarity['score'] >= request.threshold:
            results.append({
                'trademark': app['trademark'],
                'similarity_score': similarity['score'],
                'similarity_reason': similarity['reason'],
                'application_number': app['application_number'],
                'application_date': app['application_date'],
                'applicant': app['applicant'],
                'classes': app['classes']
            })
    
    # Aktivite logu ekle (en az 1 sonuç varsa)
    if results:
        max_similarity = max(r['similarity_score'] for r in results)
        cursor.execute('''
            INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            1,  # Default user
            'search',
            'Benzerlik tespit edildi',
            f'%{int(max_similarity)} eşleşme',
            'exclamation-circle',
            'amber'
        ))
        conn.commit()
    
    conn.close()
    
    # Benzerlik skoruna göre sırala
    results.sort(key=lambda x: x['similarity_score'], reverse=True)
    
    return results[:50]  # En fazla 50 sonuç döndür

@app.post("/api/search-with-classes")
async def search_with_class_matching(
    trademark: str, 
    user_classes: str, 
    threshold: float = 70.0, 
    match_classes: bool = False
):
    """Nice sınıf eşleşmesi ile benzerlik araması"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT application_number, application_date, applicant, trademark, classes FROM tpe_applications")
    rows = cursor.fetchall()
    
    if not rows:
        conn.close()
        raise HTTPException(status_code=404, detail="Veritabanında kayıt yok")
    
    # Helper: Sınıf numaralarını normalize et (4 -> 04, 25 -> 25)
    def normalize_class(cls: str) -> str:
        return cls.strip().zfill(2)
    
    # Kullanıcının sınıflarını parse et ve normalize et
    user_class_list = [normalize_class(c) for c in user_classes.split(',')]
    
    results = []
    for row in rows:
        app = {
            'application_number': row[0],
            'application_date': row[1],
            'applicant': row[2],
            'trademark': row[3],
            'classes': row[4]
        }
        
        # Benzerlik hesapla
        similarity = SimilarityCalculator.calculate_similarity(trademark, app['trademark'])
        
        if similarity['score'] >= threshold:
            # Sınıf kontrolü (eğer match_classes aktifse)
            if match_classes:
                # TPE sınıflarını da normalize et
                app_class_list = [normalize_class(c) for c in app['classes'].split(',')]
                has_class_match = any(uc in app_class_list for uc in user_class_list)
                
                if not has_class_match:
                    continue  # Sınıf eşleşmesi yok, atla
            
            results.append({
                'trademark': app['trademark'],
                'similarity_score': similarity['score'],
                'similarity_reason': similarity['reason'],
                'application_number': app['application_number'],
                'application_date': app['application_date'],
                'applicant': app['applicant'],
                'classes': app['classes']
            })
    
    # Aktivite logu ekle
    if results:
        max_similarity = max(r['similarity_score'] for r in results)
        cursor.execute('''
            INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            1,
            'search',
            'Benzerlik tespit edildi',
            f'%{int(max_similarity)} eşleşme (Sınıf eşleşmeli)' if match_classes else f'%{int(max_similarity)} eşleşme',
            'exclamation-circle',
            'amber'
        ))
        conn.commit()
    
    conn.close()
    
    # Benzerlik skoruna göre sırala
    results.sort(key=lambda x: x['similarity_score'], reverse=True)
    
    return results[:50]

@app.post("/api/trademarks")
async def add_trademark(trademark: Trademark, user_id: int = 1):
    """Kullanıcı markası ekle"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO user_trademarks 
        (user_id, customer_id, name, applicant, sector, classes, application_date, renewal_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        user_id,
        trademark.customer_id,
        trademark.name,
        trademark.applicant,
        trademark.sector,
        trademark.classes,
        trademark.application_date,
        trademark.renewal_date
    ))
    
    trademark_id = cursor.lastrowid
    
    # Aktivite logu ekle
    cursor.execute('''
        INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        user_id,
        'add_trademark',
        'Yeni marka eklendi',
        trademark.name,
        'plus',
        'green'
    ))
    
    conn.commit()
    conn.close()
    
    return {
        "message": "Marka başarıyla eklendi",
        "id": trademark_id,
        "name": trademark.name,
        "applicant": trademark.applicant,
        "classes": trademark.classes
    }

@app.get("/api/trademarks")
async def get_trademarks(user_id: int = 1):
    """Kullanıcının markalarını getir"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM user_trademarks WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    
    trademarks = []
    for row in rows:
        # Yeni yapı: id, user_id, customer_id, name, applicant, sector, classes, application_date, renewal_date, created_at
        trademarks.append({
            'id': row[0],
            'user_id': row[1],
            'customer_id': row[2] if len(row) > 2 else None,
            'name': row[3] if len(row) > 3 else '',
            'applicant': row[4] if len(row) > 4 else '',
            'sector': row[5] if len(row) > 5 else None,
            'classes': row[6] if len(row) > 6 else '',
            'application_date': row[7] if len(row) > 7 else None,
            'renewal_date': row[8] if len(row) > 8 else None,
            'created_at': row[9] if len(row) > 9 else None
        })
    
    return trademarks

@app.delete("/api/trademarks/{trademark_id}")
async def delete_trademark(trademark_id: int):
    """Marka sil"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_trademarks WHERE id = ?", (trademark_id,))
    conn.commit()
    conn.close()
    return {"message": "Marka silindi"}

@app.put("/api/trademarks/{trademark_id}")
async def update_trademark(trademark_id: int, trademark: Trademark):
    """Marka güncelle"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        UPDATE user_trademarks 
        SET name = ?, applicant = ?, sector = ?, classes = ?, 
            application_date = ?, renewal_date = ?
        WHERE id = ?
    ''', (
        trademark.name,
        trademark.applicant,
        trademark.sector,
        trademark.classes,
        trademark.application_date,
        trademark.renewal_date,
        trademark_id
    ))
    
    # Aktivite logu ekle
    cursor.execute('''
        INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        1,
        'edit_trademark',
        'Marka güncellendi',
        trademark.name,
        'edit',
        'blue'
    ))
    
    conn.commit()
    conn.close()
    
    return {"message": "Marka güncellendi", "id": trademark_id}

@app.get("/api/stats")
async def get_stats():
    """İstatistikler"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM tpe_applications")
    total_apps = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM user_trademarks")
    total_user_trademarks = cursor.fetchone()[0]
    
    conn.close()
    
    return {
        "total_applications": total_apps,
        "total_trademarks": total_user_trademarks,
        "total_user_trademarks": total_user_trademarks,
        "last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

@app.get("/api/activities")
async def get_activities(limit: int = 10, user_id: int = 1):
    """Son aktiviteleri getir"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT action_type, action_title, action_detail, icon_type, icon_color, created_at
        FROM activity_logs
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT ?
    ''', (user_id, limit))
    
    rows = cursor.fetchall()
    conn.close()
    
    activities = []
    for row in rows:
        # Zaman farkını hesapla
        created_at = datetime.strptime(row[5], '%Y-%m-%d %H:%M:%S')
        time_diff = datetime.now() - created_at
        
        if time_diff.seconds < 60:
            time_ago = f'{time_diff.seconds} saniye önce'
        elif time_diff.seconds < 3600:
            time_ago = f'{time_diff.seconds // 60} dk önce'
        elif time_diff.seconds < 86400:
            time_ago = f'{time_diff.seconds // 3600} saat önce'
        else:
            time_ago = f'{time_diff.days} gün önce'
        
        activities.append({
            'action_type': row[0],
            'action_title': row[1],
            'action_detail': row[2],
            'icon_type': row[3],
            'icon_color': row[4],
            'time_ago': time_ago
        })
    
    return activities

# ==================== CUSTOMERS ENDPOINTS ====================

# Upload klasörü
UPLOAD_DIR = Path("uploads/customers")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# İzin verilen dosya tipleri
ALLOWED_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.docx', '.doc'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

def generate_secure_filename(original_filename: str) -> str:
    """Güvenli dosya adı oluştur"""
    ext = Path(original_filename).suffix.lower()
    random_hash = secrets.token_urlsafe(16)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return f"{timestamp}_{random_hash}{ext}"

def validate_file(file: UploadFile) -> bool:
    """Dosya doğrulama"""
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"İzin verilmeyen dosya tipi: {ext}")
    return True

@app.post("/api/customers")
async def create_customer(customer: CustomerCreate):
    """Yeni müşteri ekle"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    try:
        cursor.execute('''
            INSERT INTO customers (
                user_id, customer_type, full_name, company_name, phone, email, address,
                authorized_person, ownership_type, power_of_attorney_status,
                billing_name, tax_office, tax_number, billing_address, is_efatura,
                tags, notes, special_status, payment_habits, delay_reminders
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            1,  # Demo user_id (gerçekte token'dan alınacak)
            customer.customer_type,
            customer.full_name,
            customer.company_name,
            customer.phone,
            customer.email,
            customer.address,
            customer.authorized_person,
            customer.ownership_type,
            customer.power_of_attorney_status,
            customer.billing_name,
            customer.tax_office,
            customer.tax_number,
            customer.billing_address,
            1 if customer.is_efatura else 0,
            customer.tags,
            customer.notes,
            customer.special_status,
            customer.payment_habits,
            customer.delay_reminders
        ))
        
        customer_id = cursor.lastrowid
        conn.commit()
        
        # Activity log ekle
        log_activity(
            1,  # user_id
            'customer_add',
            'Yeni müşteri eklendi',
            customer.company_name or customer.full_name,
            'user-plus',
            'green'
        )
        
        return {"id": customer_id, "message": "Müşteri başarıyla eklendi"}
        
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.get("/api/customers")
async def get_customers():
    """Tüm müşterileri listele"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM customers WHERE user_id = ? ORDER BY created_at DESC', (1,))
    rows = cursor.fetchall()
    conn.close()
    
    customers = []
    for row in rows:
        customers.append({
            'id': row[0],
            'user_id': row[1],
            'customer_type': row[2],
            'full_name': row[3],
            'company_name': row[4],
            'phone': row[5],
            'email': row[6],
            'address': row[7],
            'authorized_person': row[8],
            'ownership_type': row[9],
            'power_of_attorney_status': row[10],
            'billing_name': row[11],
            'tax_office': row[12],
            'tax_number': row[13],
            'billing_address': row[14],
            'is_efatura': row[15],
            'tags': row[16],
            'notes': row[17],
            'special_status': row[18],
            'payment_habits': row[19],
            'delay_reminders': row[20],
            'created_at': row[21],
            'updated_at': row[22]
        })
    
    return customers

@app.post("/api/customers/{customer_id}/upload")
async def upload_customer_file(
    customer_id: int,
    file: UploadFile = File(...),
    file_type: str = Form(...)  # "power_of_attorney", "id_document", "logo", "contract"
):
    """Müşteri için dosya yükle"""
    
    # Dosya doğrulama
    validate_file(file)
    
    # Dosya boyutu kontrolü
    file.file.seek(0, 2)  # Dosyanın sonuna git
    file_size = file.file.tell()
    file.file.seek(0)  # Başa dön
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="Dosya boyutu 10MB'dan büyük olamaz")
    
    # Müşteri klasörü oluştur
    customer_folder = UPLOAD_DIR / f"customer_{customer_id}"
    customer_folder.mkdir(parents=True, exist_ok=True)
    
    # Güvenli dosya adı oluştur
    secure_filename = generate_secure_filename(file.filename)
    file_path = customer_folder / secure_filename
    
    # Dosyayı kaydet
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Veritabanına kaydet
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO customer_files (customer_id, file_type, original_filename, stored_filename, file_path, file_size)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (customer_id, file_type, file.filename, secure_filename, str(file_path), file_size))
        
        file_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        # Activity log
        log_activity(1, 'file_upload', 'Dosya yüklendi', f"{file_type}: {file.filename}", 'upload', 'blue')
        
        return {
            "id": file_id,
            "message": "Dosya başarıyla yüklendi",
            "filename": secure_filename,
            "size": file_size
        }
        
    except Exception as e:
        # Hata durumunda dosyayı sil
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/customers/{customer_id}/files")
async def get_customer_files(customer_id: int):
    """Müşterinin dosyalarını listele"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM customer_files WHERE customer_id = ? ORDER BY uploaded_at DESC', (customer_id,))
    rows = cursor.fetchall()
    conn.close()
    
    files = []
    for row in rows:
        files.append({
            'id': row[0],
            'customer_id': row[1],
            'file_type': row[2],
            'original_filename': row[3],
            'stored_filename': row[4],
            'file_path': row[5],
            'file_size': row[6],
            'uploaded_at': row[7]
        })
    
    return files

@app.get("/api/customers/{customer_id}/files/{file_id}/download")
async def download_customer_file(customer_id: int, file_id: int):
    """Müşteri dosyasını indir"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT file_path, original_filename 
        FROM customer_files 
        WHERE id = ? AND customer_id = ?
    ''', (file_id, customer_id))
    
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    
    file_path, original_filename = result
    
    if not Path(file_path).exists():
        raise HTTPException(status_code=404, detail="Dosya sistemde bulunamadı")
    
    return FileResponse(
        path=file_path,
        filename=original_filename,
        media_type='application/octet-stream'
    )

@app.delete("/api/customers/{customer_id}/files/{file_id}")
async def delete_customer_file(customer_id: int, file_id: int):
    """Müşteri dosyasını sil"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Dosya bilgisini al
    cursor.execute('SELECT file_path FROM customer_files WHERE id = ? AND customer_id = ?', (file_id, customer_id))
    result = cursor.fetchone()
    
    if not result:
        conn.close()
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    
    file_path = Path(result[0])
    
    # Veritabanından sil
    cursor.execute('DELETE FROM customer_files WHERE id = ?', (file_id,))
    conn.commit()
    conn.close()
    
    # Fiziksel dosyayı sil
    if file_path.exists():
        file_path.unlink()
    
    # Activity log
    log_activity(1, 'file_delete', 'Dosya silindi', f"File ID: {file_id}", 'trash', 'red')
    
    return {"message": "Dosya başarıyla silindi"}

if __name__ == "__main__":
    import uvicorn
    print("🚀 MarkExpert API başlatılıyor...")
    print("🌐 http://localhost:8000")
    print("📚 Docs: http://localhost:8000/docs")
    print("🎨 Dashboard: http://localhost:8000/dashboard")
    print("🔑 Demo: demo@markexpert.com / demo123")
    uvicorn.run(app, host="0.0.0.0", port=8000)
