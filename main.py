"""
MarkExpert Backend API
FastAPI ile TPE Marka Takip Sistemi Backend'i

Kurulum:
pip install fastapi uvicorn pymupdf requests sqlalchemy python-multipart

Çalıştırma:
py main.py
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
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
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication

# Opsiyonel import'lar - yoksa da çalışır
try:
    from twilio.rest import Client
    TWILIO_AVAILABLE = True
except ImportError:
    print("âš ï¸ Twilio paketi bulunamadı. WhatsApp devre dışı.")
    TWILIO_AVAILABLE = False
    Client = None

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("âš ï¸ python-dotenv paketi bulunamadı.")
    pass

try:
    from apscheduler.schedulers.background import BackgroundScheduler
except ImportError:
    print("âš ï¸ APScheduler paketi bulunamadı.")
    BackgroundScheduler = None

app = FastAPI(title="MarkExpert API", version="1.0.0")

# CORS ayarları (Frontend'den erişim için)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Production'da specific domain yap
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== TWILIO WHATSAPP CONFIGURATION ====================
TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID')
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN')
TWILIO_WHATSAPP_NUMBER = os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886')
WHATSAPP_ENABLED = os.getenv('WHATSAPP_ENABLED', 'true').lower() == 'true'

# Twilio client'ı başlat
twilio_client = None
if TWILIO_AVAILABLE and TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    try:
        twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        print("✅ Twilio WhatsApp client başlatıldı")
    except Exception as e:
        print(f"âš ï¸ Twilio başlatılamadı: {e}")
else:
    if not TWILIO_AVAILABLE:
        print("âš ï¸ Twilio paketi yüklü değil - WhatsApp devre dışı")
    else:
        print("âš ï¸ Twilio credentials eksik - WhatsApp devre dışı")

# ==================== Database Setup ====================
DB_PATH = "markexpert.db"

# ==================== DATA ISOLATION HELPERS ====================

def get_user_info(user_id: int) -> dict:
    """Kullanıcı bilgilerini getir"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('''
        SELECT u.*, o.name as org_name, o.max_users, o.subscription_plan
        FROM users u
        LEFT JOIN organizations o ON u.organization_id = o.id
        WHERE u.id = ?
    ''', (user_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        return None
    
    # sqlite3.Row'u dictionary'ye çevir
    row_dict = dict(row)
    
    # full_name yoksa email'den al
    if 'full_name' not in row_dict or not row_dict['full_name']:
        row_dict['full_name'] = row_dict['email'].split('@')[0]
    
    # org_name yoksa default
    if 'org_name' not in row_dict or not row_dict['org_name']:
        row_dict['org_name'] = 'MarkExpert'
    
    # subscription_plan yoksa default
    if 'subscription_plan' not in row_dict or not row_dict['subscription_plan']:
        row_dict['subscription_plan'] = 'Enterprise'
    
    # max_users yoksa default
    if 'max_users' not in row_dict or not row_dict['max_users']:
        row_dict['max_users'] = 1
    
    return {
        'id': row_dict['id'],
        'email': row_dict['email'],
        'full_name': row_dict['full_name'],
        'role': row_dict['role'],
        'organization_id': row_dict['organization_id'],
        'is_organization_admin': row_dict['is_organization_admin'],
        'org_name': row_dict['org_name'],
        'max_users': row_dict['max_users'],
        'subscription_plan': row_dict['subscription_plan']
    }

def get_accessible_organization_ids(user_id: int) -> List[int]:
    """
    Bu kullanıcının erişebileceği organization ID'lerini döndür
    - Super admin: Tüm organizasyonlar
    - Diğerleri: Sadece kendi organizasyonu
    """
    user = get_user_info(user_id)
    if not user:
        return []
    
    if user['role'] == 'super_admin':
        # Super admin tüm organizasyonları görebilir
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM organizations')
        org_ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        return org_ids
    
    # Diğerleri sadece kendi organizasyonunu görebilir
    return [user['organization_id']] if user['organization_id'] else []

def get_accessible_user_ids(user_id: int) -> List[int]:
    """
    Bu kullanıcının erişebileceği tüm user ID'lerini döndür
    - Super admin: Tüm kullanıcılar
    - Organization admin: Kendisi + alt kullanıcıları
    - Member: Sadece kendisi
    """
    user = get_user_info(user_id)
    if not user:
        return [user_id]
    
    if user['role'] == 'super_admin':
        # Tüm kullanıcılar
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM users')
        user_ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        return user_ids
    
    if user['is_organization_admin']:
        # Kendi organizasyonundaki tüm kullanıcılar
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM users WHERE organization_id = ?', 
                      (user['organization_id'],))
        user_ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        return user_ids
    
    # Normal member sadece kendini görebilir
    return [user_id]

def filter_by_organization(query: str, user_id: int, table_alias: str = '') -> str:
    """
    SQL sorgusuna organization filtresi ekle
    Örnek: filter_by_organization('SELECT * FROM customers', 1, 'c')
    Döner: 'SELECT * FROM customers c WHERE c.organization_id IN (1,2,3)'
    """
    org_ids = get_accessible_organization_ids(user_id)
    if not org_ids:
        return query + ' WHERE 1=0'  # Hiçbir şey gösterme
    
    prefix = f'{table_alias}.' if table_alias else ''
    org_list = ','.join(map(str, org_ids))
    
    if 'WHERE' in query.upper():
        return f"{query} AND {prefix}organization_id IN ({org_list})"
    else:
        return f"{query} WHERE {prefix}organization_id IN ({org_list})"

def check_organization_access(user_id: int, organization_id: int) -> bool:
    """Kullanıcının bu organizasyona erişimi var mı?"""
    accessible_orgs = get_accessible_organization_ids(user_id)
    return organization_id in accessible_orgs

def check_record_access(user_id: int, table: str, record_id: int) -> bool:
    """Kullanıcının bu kayda erişimi var mı?"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    cursor.execute(f'SELECT organization_id FROM {table} WHERE id = ?', (record_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row or not row[0]:
        return False
    
    return check_organization_access(user_id, row[0])

# ==================== AUTH DEPENDENCY ====================

async def get_current_user_id(x_user_id: Optional[str] = Header(None)) -> int:
    """
    Header'dan user_id al
    Frontend her istekte X-User-Id header'ı gönderecek
    """
    if not x_user_id:
        raise HTTPException(status_code=401, detail="User ID header eksik")
    
    try:
        return int(x_user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz User ID")

async def require_super_admin(current_user_id: int = Depends(get_current_user_id)) -> int:
    """
    Super admin yetkisi gerekli endpoint'ler için
    """
    user_info = get_user_info(current_user_id)
    if not user_info or user_info['role'] != 'super_admin':
        raise HTTPException(status_code=403, detail="Bu işlem için Super Admin yetkisi gerekli")
    return current_user_id

async def get_current_user(current_user_id: int = Depends(get_current_user_id)) -> dict:
    """
    Mevcut kullanıcının tam bilgilerini getir (organization dahil)
    """
    user_info = get_user_info(current_user_id)
    if not user_info:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    return user_info

# ==================== DATABASE INIT ====================

def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
            organization_id INTEGER,
            is_organization_admin INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (organization_id) REFERENCES organizations (id)
        )
    ''')
    
    # Organizations tablosu
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS organizations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            subscription_plan TEXT DEFAULT 'guest',
            max_users INTEGER DEFAULT 1,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Super Admin organizasyonu ekle
    cursor.execute('''
        INSERT OR IGNORE INTO organizations (id, name, subscription_plan, max_users, is_active)
        VALUES (999, 'Super Admin Organization', 'enterprise', 999, 1)
    ''')
    
    # Demo organizasyonu ekle (Pro plan)
    cursor.execute('''
        INSERT OR IGNORE INTO organizations (id, name, subscription_plan, max_users, is_active)
        VALUES (1, 'MarkExpert Technologies', 'pro', 3, 1)
    ''')
    
    # Super Admin kullanıcısı ekle
    cursor.execute('''
        INSERT OR IGNORE INTO users (email, password_hash, full_name, company, role, organization_id, is_organization_admin)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        'super@markexpert.com',
        hashlib.sha256('super123'.encode()).hexdigest(),
        'Super Admin',
        'MarkExpert',
        'super_admin',
        999,
        0
    ))
    
    # Demo kullanıcısı ekle (Organization Admin)
    cursor.execute('''
        INSERT OR IGNORE INTO users (email, password_hash, full_name, company, role, organization_id, is_organization_admin, api_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        'demo@markexpert.com',
        hashlib.sha256('demo123'.encode()).hexdigest(),
        'Gökhan Yılmaz',
        'MarkExpert Technologies',
        'organization_admin',
        1,
        1,
        'demo-api-key-123'
    ))
    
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
    
    # Marka tescil belgeleri tablosu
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
    organization_id: Optional[int] = None
    organization_name: Optional[str] = None
    is_organization_admin: Optional[bool] = False
    max_users: Optional[int] = 1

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
        # timeout=30 ile database locked sorununu önle
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (user_id, action_type, action_title, action_detail, icon_type, icon_color))
        
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"âš ï¸ Log activity hatası: {e}")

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
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row  # Column name ile erişim
    cursor = conn.cursor()
    
    password_hash = hashlib.sha256(credentials.password.encode()).hexdigest()
    cursor.execute('''
        SELECT u.id, u.email, u.full_name, u.company, u.role, u.api_key,
               u.organization_id, u.is_organization_admin,
               o.name as org_name, o.max_users
        FROM users u
        LEFT JOIN organizations o ON u.organization_id = o.id
        WHERE u.email = ? AND u.password_hash = ?
    ''', (credentials.email, password_hash))
    
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=401, detail="Geçersiz email veya şifre")
    
    return UserResponse(
        id=row['id'],
        email=row['email'],
        full_name=row['full_name'],
        company=row['company'],
        role=row['role'] if row['role'] else 'member',
        api_key=row['api_key'] if row['api_key'] else '',
        organization_id=row['organization_id'],
        organization_name=row['org_name'],
        is_organization_admin=bool(row['is_organization_admin']),
        max_users=row['max_users'] if row['max_users'] else 1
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

        print(f"ðŸ“‚ PDF yolu: {pdf_path}")
        print(f"ðŸ—‚ï¸  DB yolu: {db_path}")

        # PDF oku
        if not os.path.exists(pdf_path):
            print(f"âŒ HATA: {pdf_path} bulunamadı!")
            return

        with open(pdf_path, 'rb') as f:
            pdf_bytes = f.read()
        
        print(f"ðŸ“„ PDF boyutu: {len(pdf_bytes):,} bytes ({len(pdf_bytes)/1024/1024:.2f} MB)")
        print("ðŸ”„ PDF parse ediliyor...")

        # Metin çıkar + başvuruları parse et
        text = TPEParser.extract_text_from_pdf(pdf_bytes)
        applications = TPEParser.parse_applications(text)
        print(f"✅ Parse edilen başvuru sayısı: {len(applications)}")

        if len(applications) == 0:
            print("âš ï¸ UYARI: Hiç başvuru parse edilemedi!")
            print("ðŸ“ PDF formatı beklenen formatta değil olabilir:")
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
        print(f"ðŸ’¾ Yeni kayıt: {inserted}, Güncellenen: {updated}")
        print(f"ðŸ“Š DB boyutu: {size_after:,} bytes ({size_after/1024:.2f} KB)")
        print("✅ Database güncellendi!")

    except Exception as e:
        print("âŒ process_tpe_bulletin hatası:")
        print(traceback.format_exc())

@app.post("/api/search", response_model=List[SearchResult])
async def search_similar(request: SearchRequest):
    """Kullanıcının markasına benzer markaları ara"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
async def add_trademark(trademark: Trademark, current_user_id: int = Depends(get_current_user_id)):
    """Kullanıcı markası ekle"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Kullanıcının organizasyonunu al
    user_info = get_user_info(current_user_id)
    if not user_info or not user_info['organization_id']:
        raise HTTPException(status_code=403, detail="Organizasyon bilgisi bulunamadı")
    
    cursor.execute('''
        INSERT INTO user_trademarks 
        (user_id, customer_id, name, applicant, sector, classes, 
         application_date, renewal_date, organization_id, created_by_user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        current_user_id,
        trademark.customer_id,
        trademark.name,
        trademark.applicant,
        trademark.sector,
        trademark.classes,
        trademark.application_date,
        trademark.renewal_date,
        user_info['organization_id'],
        current_user_id
    ))
    
    trademark_id = cursor.lastrowid
    
    # Aktivite logu ekle
    cursor.execute('''
        INSERT INTO activity_logs (user_id, action_type, action_title, action_detail, icon_type, icon_color)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        current_user_id,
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
async def get_trademarks(current_user_id: int = Depends(get_current_user_id)):
    """Kullanıcının markalarını getir (organization bazlı)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Erişilebilir organization ID'leri
    org_ids = get_accessible_organization_ids(current_user_id)
    
    if not org_ids:
        return []
    
    placeholders = ','.join('?' * len(org_ids))
    cursor.execute(f'''
        SELECT * FROM user_trademarks 
        WHERE organization_id IN ({placeholders})
        ORDER BY created_at DESC
    ''', org_ids)
    
    rows = cursor.fetchall()
    conn.close()
    
    trademarks = []
    for row in rows:
        trademarks.append({
            'id': row['id'],
            'customer_id': row['customer_id'],
            'name': row['name'],
            'applicant': row['applicant'],
            'sector': row['sector'],
            'classes': row['classes'],
            'application_date': row['application_date'],
            'renewal_date': row['renewal_date'],
            'organization_id': row['organization_id'],
            'created_at': row['created_at']
        })
    
    return trademarks

@app.delete("/api/trademarks/{trademark_id}")
async def delete_trademark(trademark_id: int, current_user_id: int = Depends(get_current_user_id)):
    """Marka sil (yetki kontrolü ile)"""
    # Erişim kontrolü
    if not check_record_access(current_user_id, 'user_trademarks', trademark_id):
        raise HTTPException(status_code=403, detail="Bu markaya erişim yetkiniz yok")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_trademarks WHERE id = ?", (trademark_id,))
    conn.commit()
    conn.close()
    return {"message": "Marka silindi"}

@app.put("/api/trademarks/{trademark_id}")
async def update_trademark(trademark_id: int, trademark: Trademark, current_user_id: int = Depends(get_current_user_id)):
    """Marka güncelle (yetki kontrolü ile)"""
    # Erişim kontrolü
    if not check_record_access(current_user_id, 'user_trademarks', trademark_id):
        raise HTTPException(status_code=403, detail="Bu markaya erişim yetkiniz yok")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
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

@app.get("/api/user")
async def get_user_profile(current_user: dict = Depends(get_current_user)):
    """
    Mevcut kullanıcının profil bilgilerini getir
    Dashboard için kullanılır
    """
    return {
        "id": current_user['id'],
        "full_name": current_user['full_name'],
        "email": current_user['email'],
        "role": current_user['role'],
        "organization_id": current_user['organization_id'],
        "organization_name": current_user.get('org_name', 'MarkExpert'),
        "organization_plan": current_user.get('subscription_plan', 'Enterprise')
    }

@app.get("/api/stats")
async def get_stats(current_user: dict = Depends(get_current_user)):
    """İstatistikler - Organization bazlı"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    org_id = current_user['organization_id']
    
    # TPE başvuruları (organization bazlı)
    cursor.execute("SELECT COUNT(*) FROM tpe_applications")
    total_apps = cursor.fetchone()[0]
    
    # Kullanıcının markalarını say (organization bazlı)
    cursor.execute('''
        SELECT COUNT(*) 
        FROM user_trademarks ut
        JOIN customers c ON ut.customer_id = c.id
        WHERE c.organization_id = ?
    ''', (org_id,))
    total_user_trademarks = cursor.fetchone()[0]
    
    conn.close()
    
    return {
        "total_applications": total_apps,
        "total_trademarks": total_user_trademarks,
        "total_user_trademarks": total_user_trademarks,
        "last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

@app.get("/api/activities")
async def get_activities(
    limit: int = 10, 
    current_user: dict = Depends(get_current_user)
):
    """Son aktiviteleri getir - Organization bazlı"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    org_id = current_user['organization_id']
    
    # Organization'a ait kullanıcıların aktivitelerini getir
    cursor.execute('''
        SELECT a.action_type, a.action_title, a.action_detail, 
               a.icon_type, a.icon_color, a.created_at
        FROM activity_logs a
        JOIN users u ON a.user_id = u.id
        WHERE u.organization_id = ?
        ORDER BY a.created_at DESC
        LIMIT ?
    ''', (org_id, limit))
    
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

@app.get("/api/dashboard/risk-summary")
async def get_dashboard_risk_summary(current_user: dict = Depends(get_current_user)):
    """
    Organization'un genel risk özetini döndür
    Tüm müşterilerin tüm markalarının ortalama risk skoru
    """
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    org_id = current_user['organization_id']
    
    # Organization'a ait tüm müşterileri al
    cursor.execute('''
        SELECT id FROM customers WHERE organization_id = ?
    ''', (org_id,))
    customers = cursor.fetchall()
    
    total_risk = 0
    risk_count = 0
    high_risk_count = 0
    medium_risk_count = 0
    low_risk_count = 0
    
    # Her müşteri için
    for customer in customers:
        customer_id = customer['id']
        
        # Müşterinin markalarını al
        cursor.execute('''
            SELECT id FROM user_trademarks WHERE customer_id = ?
        ''', (customer_id,))
        trademarks = cursor.fetchall()
        
        # Her marka için son risk skorunu al
        for tm in trademarks:
            tm_id = tm['id']
            
            # Son benzerlik aramasını al
            cursor.execute('''
                SELECT risk_score 
                FROM similarity_searches 
                WHERE trademark_id = ? 
                ORDER BY created_at DESC 
                LIMIT 1
            ''', (tm_id,))
            
            last_search = cursor.fetchone()
            
            if last_search and last_search['risk_score'] is not None:
                score = last_search['risk_score']
                total_risk += score
                risk_count += 1
                
                # Risk seviyelerini kategorize et
                if score >= 70:
                    high_risk_count += 1
                elif score >= 40:
                    medium_risk_count += 1
                else:
                    low_risk_count += 1
    
    conn.close()
    
    # Ortalama risk skorunu hesapla
    avg_risk = round(total_risk / risk_count, 1) if risk_count > 0 else 0
    
    return {
        "avg_risk": avg_risk,
        "total_marks_with_risk": risk_count,
        "high_risk_count": high_risk_count,
        "medium_risk_count": medium_risk_count,
        "low_risk_count": low_risk_count
    }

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
async def create_customer(customer: CustomerCreate, current_user_id: int = Depends(get_current_user_id)):
    """Yeni müşteri ekle"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Kullanıcının organizasyonunu al
    user_info = get_user_info(current_user_id)
    if not user_info or not user_info['organization_id']:
        raise HTTPException(status_code=403, detail="Organizasyon bilgisi bulunamadı")
    
    try:
        cursor.execute('''
            INSERT INTO customers (
                organization_id, created_by_user_id,
                customer_type, full_name, company_name, phone, email, address,
                authorized_person, ownership_type, power_of_attorney_status,
                billing_name, tax_office, tax_number, billing_address, is_efatura,
                tags, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            user_info['organization_id'],
            current_user_id,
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
            customer.notes
        ))
        
        customer_id = cursor.lastrowid
        conn.commit()
        
        # Activity log ekle
        log_activity(
            current_user_id,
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
async def get_customers(current_user_id: int = Depends(get_current_user_id)):
    """Tüm müşterileri listele (organization bazlı filtreleme)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Erişilebilir organization ID'leri
    org_ids = get_accessible_organization_ids(current_user_id)
    
    if not org_ids:
        return []
    
    placeholders = ','.join('?' * len(org_ids))
    cursor.execute(f'''
        SELECT * FROM customers 
        WHERE organization_id IN ({placeholders})
        ORDER BY created_at DESC
    ''', org_ids)
    
    rows = cursor.fetchall()
    conn.close()
    
    customers = []
    for row in rows:
        customers.append({
            'id': row['id'],
            'customer_type': row['customer_type'],
            'full_name': row['full_name'],
            'company_name': row['company_name'],
            'phone': row['phone'],
            'email': row['email'],
            'address': row['address'],
            'authorized_person': row['authorized_person'],
            'ownership_type': row['ownership_type'],
            'power_of_attorney_status': row['power_of_attorney_status'],
            'billing_name': row['billing_name'],
            'tax_office': row['tax_office'],
            'tax_number': row['tax_number'],
            'billing_address': row['billing_address'],
            'is_efatura': row['is_efatura'],
            'tags': row['tags'],
            'notes': row['notes'],
            'organization_id': row['organization_id'],
            'created_at': row['created_at']
        })
    
    return customers

@app.put("/api/customers/{customer_id}")
async def update_customer(customer_id: int, customer: CustomerCreate, current_user_id: int = Depends(get_current_user_id)):
    """Müşteri güncelle (yetki kontrolü ile)"""
    # Erişim kontrolü
    if not check_record_access(current_user_id, 'customers', customer_id):
        raise HTTPException(status_code=403, detail="Bu müşteriye erişim yetkiniz yok")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    try:
        cursor.execute('''
            UPDATE customers SET
                customer_type = ?,
                full_name = ?,
                company_name = ?,
                phone = ?,
                email = ?,
                address = ?,
                authorized_person = ?,
                ownership_type = ?,
                power_of_attorney_status = ?,
                billing_name = ?,
                tax_office = ?,
                tax_number = ?,
                billing_address = ?,
                is_efatura = ?,
                tags = ?,
                notes = ?,
                special_status = ?,
                payment_habits = ?,
                delay_reminders = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (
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
            customer.is_efatura,
            customer.tags,
            customer.notes,
            customer.special_status,
            customer.payment_habits,
            customer.delay_reminders,
            customer_id
        ))
        
        conn.commit()
        conn.close()
        
        # Aktivite logu - commit sonrasi (database lock önlemek için)
        log_activity(current_user_id, "customer_update", "Müşteri güncellendi", 
                    customer.company_name or customer.full_name, "edit", "blue")
        
        return {"message": "Müşteri başarıyla güncellendi", "id": customer_id}
        
    except Exception as e:
        conn.rollback()
        conn.close()
        print(f"âŒ Müşteri güncelleme hatası: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Müşteri güncellenemedi: {str(e)}")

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
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Dosya yolunu URL formatına çevir (Windows backslash sorununu çöz)
        file_url = str(file_path).replace('\\', '/')
        
        cursor.execute('''
            INSERT INTO customer_files (customer_id, file_type, original_filename, stored_filename, file_path, file_size)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (customer_id, file_type, file.filename, secure_filename, file_url, file_size))
        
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
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
    conn = sqlite3.connect(DB_PATH, timeout=30)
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

# =========================
# TRADEMARK CERTIFICATE ENDPOINTS
# =========================

@app.post("/api/trademarks/{trademark_id}/certificate")
async def upload_certificate(trademark_id: int, file: UploadFile = File(...), customer_id: int = Form(...)):
    """Marka tescil belgesi yükle"""
    try:
        # Dosya boyutu kontrolü (max 10MB)
        file.file.seek(0, 2)
        file_size = file.file.tell()
        file.file.seek(0)
        
        if file_size > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Dosya boyutu 10MB'dan büyük olamaz")
        
        # Dosya uzantısı kontrolü
        allowed_extensions = ['.pdf', '.jpg', '.jpeg', '.png']
        file_extension = Path(file.filename).suffix.lower()
        if file_extension not in allowed_extensions:
            raise HTTPException(status_code=400, detail="Sadece PDF, JPG, PNG dosyaları yüklenebilir")
        
        # Uploads klasörünü oluştur
        upload_dir = Path("uploads/certificates")
        upload_dir.mkdir(parents=True, exist_ok=True)
        
        # Benzersiz dosya adı oluştur
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        stored_filename = f"cert_{trademark_id}_{customer_id}_{timestamp}{file_extension}"
        file_path = upload_dir / stored_filename
        
        # Dosyayı kaydet
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Veritabanına kaydet (eski belgeyi sil)
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Eski belgeyi sil
        cursor.execute('SELECT file_path FROM trademark_certificates WHERE trademark_id = ?', (trademark_id,))
        old_file = cursor.fetchone()
        if old_file:
            old_path = Path(old_file[0])
            if old_path.exists():
                old_path.unlink()
            cursor.execute('DELETE FROM trademark_certificates WHERE trademark_id = ?', (trademark_id,))
        
        # Yeni belgeyi ekle
        # Dosya yolunu URL formatına çevir (Windows backslash sorununu çöz)
        file_url = str(file_path).replace('\\', '/')
        
        cursor.execute('''
            INSERT INTO trademark_certificates 
            (trademark_id, customer_id, original_filename, stored_filename, file_path, file_size)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (trademark_id, customer_id, file.filename, stored_filename, file_url, file_size))
        
        conn.commit()
        certificate_id = cursor.lastrowid
        conn.close()
        
        # Activity log
        log_activity(1, 'certificate_upload', 'Tescil belgesi yüklendi', 
                    f"Trademark ID: {trademark_id}", 'upload', 'green')
        
        return {
            "message": "Tescil belgesi başarıyla yüklendi",
            "certificate_id": certificate_id,
            "file_path": str(file_path)
        }
        
    except Exception as e:
        print(f"âŒ Belge yükleme hatası: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Belge yüklenemedi: {str(e)}")

@app.get("/api/trademarks/{trademark_id}/certificate")
async def get_certificate(trademark_id: int):
    """Marka tescil belgesini getir"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT id, original_filename, file_path, file_size, uploaded_at
        FROM trademark_certificates 
        WHERE trademark_id = ?
    ''', (trademark_id,))
    
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="Tescil belgesi bulunamadı")
    
    return {
        'id': result[0],
        'original_filename': result[1],
        'file_path': result[2],
        'file_size': result[3],
        'uploaded_at': result[4]
    }

@app.delete("/api/trademarks/{trademark_id}/certificate")
async def delete_certificate(trademark_id: int):
    """Marka tescil belgesini sil"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    cursor.execute('SELECT file_path FROM trademark_certificates WHERE trademark_id = ?', (trademark_id,))
    result = cursor.fetchone()
    
    if not result:
        conn.close()
        raise HTTPException(status_code=404, detail="Belge bulunamadı")
    
    file_path = Path(result[0])
    
    # Veritabanından sil
    cursor.execute('DELETE FROM trademark_certificates WHERE trademark_id = ?', (trademark_id,))
    conn.commit()
    conn.close()
    
    # Fiziksel dosyayı sil
    if file_path.exists():
        file_path.unlink()
    
    # Activity log
    log_activity(1, 'certificate_delete', 'Tescil belgesi silindi', 
                f"Trademark ID: {trademark_id}", 'trash', 'red')
    
    return {"message": "Tescil belgesi başarıyla silindi"}


# ===== E-POSTA İLE TESCİL BELGESİ GÖNDERME =====

class EmailCertificateRequest(BaseModel):
    to_self: bool
    customer_email: Optional[str] = None
    customer_name: str
    trademark_name: str

@app.post("/api/trademarks/{trademark_id}/send-certificate")
async def send_certificate_email(trademark_id: int, request: EmailCertificateRequest):
    """Tescil belgesini e-posta ile gönder"""
    
    try:
        # Tescil belgesini getir
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT file_path, original_filename 
            FROM trademark_certificates 
            WHERE trademark_id = ?
        ''', (trademark_id,))
        
        cert = cursor.fetchone()
        conn.close()
        
        if not cert:
            raise HTTPException(status_code=404, detail="Tescil belgesi bulunamadı")
        
        file_path = Path(cert[0])
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Belge dosyası bulunamadı")
        
        # E-posta ayarları
        SMTP_SERVER = "smtp.gmail.com"  # Gerçek SMTP sunucunuz
        SMTP_PORT = 587
        SMTP_USER = "noreply@markexpert.com.tr"  # Gerçek e-posta adresiniz
        SMTP_PASSWORD = "your-app-password"  # Gerçek şifreniz
        
        # Alıcı belirle
        if request.to_self:
            to_email = "demo@markexpert.com"  # Kendi e-postanız
            subject = f"{request.trademark_name} - Tescil Belgesi"
            body = f"""
Sayın Kullanıcı,

{request.trademark_name} markasına ait tescil belgesi ekte yer almaktadır.

Bu belge MarkExpert sistemi üzerinden otomatik olarak gönderilmiştir.

Saygılarımızla,
MarkExpert Ekibi
            """
        else:
            if not request.customer_email:
                raise HTTPException(status_code=400, detail="Müşteri e-posta adresi bulunamadı")
            
            to_email = request.customer_email
            subject = f"{request.trademark_name} Markası Tescil Belgesi"
            body = f"""
Sayın {request.customer_name},

{request.trademark_name} markasına ait tescil belgesi ekte yer almaktadır.

Belgede herhangi bir sorun olması durumunda lütfen bizimle iletişime geçiniz.

Saygılarımızla,
MarkExpert Patent ve Marka Ofisi
            """
        
        # E-posta oluştur
        msg = MIMEMultipart()
        msg['From'] = SMTP_USER
        msg['To'] = to_email
        msg['Subject'] = subject
        
        # Mesaj gövdesi
        msg.attach(MIMEText(body, 'plain', 'utf-8'))
        
        # Belgeyi ekle
        with open(file_path, 'rb') as f:
            attachment = MIMEApplication(f.read())
            attachment.add_header('Content-Disposition', 'attachment', filename=cert[1])
            msg.attach(attachment)
        
        # E-posta gönder (gerçek SMTP için)
        # try:
        #     with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        #         server.starttls()
        #         server.login(SMTP_USER, SMTP_PASSWORD)
        #         server.send_message(msg)
        # except Exception as e:
        #     raise HTTPException(status_code=500, detail=f"E-posta gönderilemedi: {str(e)}")
        
        # Demo için başarılı dön (gerçekte yukarıdaki kodları uncomment edin)
        log_activity(
            1, 
            'email_sent', 
            'Tescil belgesi e-posta ile gönderildi',
            f"Trademark: {request.trademark_name}, To: {to_email}",
            'send',
            'purple'
        )
        
        return {
            "success": True,
            "message": f"E-posta {to_email} adresine gönderildi",
            "recipient": to_email,
            "subject": subject
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"E-posta hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ===== MÜŞTERİ BELGELERİ YÖNETİMİ =====

@app.put("/api/customers/files/{file_id}")
async def replace_customer_file(file_id: int, file: UploadFile = File(...)):
    """Müşteri belgesini değiştir"""
    
    # Dosya doğrulama
    validate_file(file)
    
    # Dosya boyutu kontrolü
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="Dosya boyutu 10MB'dan büyük olamaz")
    
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Eski dosyayı getir
        cursor.execute('SELECT file_path, customer_id FROM customer_files WHERE id = ?', (file_id,))
        old_file = cursor.fetchone()
        
        if not old_file:
            conn.close()
            raise HTTPException(status_code=404, detail="Belge bulunamadı")
        
        old_path = Path(old_file[0])
        customer_id = old_file[1]
        
        # Eski dosyayı sil
        if old_path.exists():
            old_path.unlink()
        
        # Yeni dosyayı kaydet
        customer_folder = UPLOAD_DIR / f"customer_{customer_id}"
        customer_folder.mkdir(parents=True, exist_ok=True)
        
        secure_filename = generate_secure_filename(file.filename)
        file_path = customer_folder / secure_filename
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Dosya yolunu URL formatına çevir
        file_url = str(file_path).replace('\\', '/')
        
        # Veritabanını güncelle
        cursor.execute('''
            UPDATE customer_files 
            SET original_filename = ?, stored_filename = ?, file_path = ?, file_size = ?, uploaded_at = ?
            WHERE id = ?
        ''', (file.filename, secure_filename, file_url, file_size, datetime.now(), file_id))
        
        conn.commit()
        conn.close()
        
        log_activity(1, 'file_replace', 'Belge değiştirildi', f"File ID: {file_id}", 'edit', 'blue')
        
        return {"success": True, "message": "Belge başarıyla değiştirildi"}
        
    except Exception as e:
        print(f"Belge değiştirme hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/customers/files/{file_id}")
async def delete_customer_file(file_id: int):
    """Müşteri belgesini sil"""
    
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Dosya bilgisini getir
        cursor.execute('SELECT file_path FROM customer_files WHERE id = ?', (file_id,))
        file_data = cursor.fetchone()
        
        if not file_data:
            conn.close()
            raise HTTPException(status_code=404, detail="Belge bulunamadı")
        
        file_path = Path(file_data[0])
        
        # Dosyayı sil
        if file_path.exists():
            file_path.unlink()
        
        # Veritabanından sil
        cursor.execute('DELETE FROM customer_files WHERE id = ?', (file_id,))
        conn.commit()
        conn.close()
        
        log_activity(1, 'file_delete', 'Belge silindi', f"File ID: {file_id}", 'delete', 'red')
        
        return {"success": True, "message": "Belge başarıyla silindi"}
        
    except Exception as e:
        print(f"Belge silme hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


class EmailDocumentRequest(BaseModel):
    to_self: bool
    customer_email: Optional[str] = None
    customer_name: str
    file_name: str

@app.post("/api/customers/files/{file_id}/send-email")
async def send_document_email(file_id: int, request: EmailDocumentRequest):
    """Müşteri belgesini e-posta ile gönder"""
    
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT file_path, original_filename 
            FROM customer_files 
            WHERE id = ?
        ''', (file_id,))
        
        file_data = cursor.fetchone()
        conn.close()
        
        if not file_data:
            raise HTTPException(status_code=404, detail="Belge bulunamadı")
        
        file_path = Path(file_data[0])
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Belge dosyası bulunamadı")
        
        # E-posta ayarları (demo mode)
        if request.to_self:
            to_email = "demo@markexpert.com"
            subject = f"{request.file_name} Belgesi"
            body = f"""
Sayın Kullanıcı,

{request.file_name} belgesi ekte yer almaktadır.

Bu belge MarkExpert sistemi üzerinden otomatik olarak gönderilmiştir.

Saygılarımızla,
MarkExpert Ekibi
            """
        else:
            if not request.customer_email:
                raise HTTPException(status_code=400, detail="Müşteri e-posta adresi bulunamadı")
            
            to_email = request.customer_email
            subject = f"{request.file_name} Belgesi"
            body = f"""
Sayın {request.customer_name},

{request.file_name} belgesi ekte yer almaktadır.

Belgede herhangi bir sorun olması durumunda lütfen bizimle iletişime geçiniz.

Saygılarımızla,
MarkExpert Patent ve Marka Ofisi
            """
        
        # Demo için log kaydet (gerçek e-posta gönderimi için SMTP kodlarını uncomment edin)
        log_activity(
            1, 
            'email_sent', 
            'Belge e-posta ile gönderildi',
            f"File: {request.file_name}, To: {to_email}",
            'send',
            'purple'
        )
        
        return {
            "success": True,
            "message": f"E-posta {to_email} adresine gönderildi",
            "recipient": to_email,
            "subject": subject
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"E-posta hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"E-posta hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ===== WHATSAPP HATIRLATICI SİSTEMİ =====

# WhatsApp hatırlatıcılar tablosunu oluştur
def init_whatsapp_reminders_table():
    """WhatsApp hatırlatıcılar tablosunu oluştur"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS whatsapp_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            reminder_datetime TEXT NOT NULL,
            phone_number TEXT,
            status TEXT DEFAULT 'pending',
            sent_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )
    ''')
    
    # =====================================================
    # BENZERLİK ARAŞTIRMA TABLOLARI
    # =====================================================
    
    # Benzerlik araştırmaları (her aramada bir kayıt)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS similarity_searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trademark_id INTEGER NOT NULL,
            search_date TEXT NOT NULL,
            bulletin_number TEXT,
            total_similar INTEGER DEFAULT 0,
            risk_score INTEGER DEFAULT 0,
            risk_level TEXT DEFAULT 'low',
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, organization_id INTEGER REFERENCES organizations(id),
            FOREIGN KEY (trademark_id) REFERENCES user_trademarks (id) ON DELETE CASCADE
        )
    ''')
    
    # Benzer markalar detayı (her benzer marka için bir kayıt)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS similar_trademarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            search_id INTEGER NOT NULL,
            similar_name TEXT NOT NULL,
            similar_app_number TEXT,
            similarity_score INTEGER,
            applicant TEXT,
            application_date TEXT,
            classes TEXT,
            status TEXT DEFAULT 'pending',
            action_taken TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (search_id) REFERENCES similarity_searches (id) ON DELETE CASCADE
        )
    ''')
    
    conn.commit()
    conn.close()

# Tabloyu oluştur
init_whatsapp_reminders_table()

class WhatsAppReminderRequest(BaseModel):
    customer_id: int
    customer_name: str
    subject: str
    reminder_datetime: str

def send_whatsapp_message_now(phone: str, message: str, reminder_id: int = None):
    """
    WhatsApp mesajı HEMEN gönder (Twilio ile)
    """
    try:
        if not twilio_client:
            print("âš ï¸ Twilio client başlatılmamış - Demo mode")
            return False
        
        # Telefon numarasını formatla
        if not phone.startswith('+'):
            # Türkiye için +90 ekle
            phone = phone.replace(' ', '').replace('(', '').replace(')', '').replace('-', '')
            if phone.startswith('0'):
                phone = '+90' + phone[1:]
            elif phone.startswith('90'):
                phone = '+' + phone
            else:
                phone = '+90' + phone
        
        print(f"ðŸ“± WhatsApp Gönderiliyor...")
        print(f"   Telefon: {phone}")
        print(f"   Mesaj: {message[:50]}...")
        
        # Twilio ile mesaj gönder
        msg = twilio_client.messages.create(
            from_=TWILIO_WHATSAPP_NUMBER,
            body=message,
            to=f'whatsapp:{phone}'
        )
        
        print(f"   ✅ Gönderildi! SID: {msg.sid}")
        
        # Eğer reminder_id varsa veritabanını güncelle
        if reminder_id:
            conn = sqlite3.connect(DB_PATH, timeout=30)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE whatsapp_reminders 
                SET status = 'sent', sent_at = ?
                WHERE id = ?
            ''', (datetime.now().isoformat(), reminder_id))
            conn.commit()
            conn.close()
        
        return True
        
    except Exception as e:
        print(f"   âŒ WhatsApp hatası: {e}")
        traceback.print_exc()
        
        # Hata durumunda veritabanını güncelle
        if reminder_id:
            try:
                conn = sqlite3.connect(DB_PATH, timeout=30)
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE whatsapp_reminders 
                    SET status = 'failed'
                    WHERE id = ?
                ''', (reminder_id,))
                conn.commit()
                conn.close()
            except:
                pass
        
        return False

@app.post("/api/whatsapp/reminder")
async def create_whatsapp_reminder(request: WhatsAppReminderRequest, background_tasks: BackgroundTasks):
    """WhatsApp hatırlatıcısı kur"""
    
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Müşterinin telefon numarasını al
        cursor.execute('SELECT phone FROM customers WHERE id = ?', (request.customer_id,))
        customer = cursor.fetchone()
        
        if not customer:
            conn.close()
            raise HTTPException(status_code=404, detail="Müşteri bulunamadı")
        
        phone_number = customer[0]
        
        if not phone_number:
            conn.close()
            raise HTTPException(status_code=400, detail="Müşterinin telefon numarası kayıtlı değil")
        
        # Hatırlatıcıyı kaydet
        cursor.execute('''
            INSERT INTO whatsapp_reminders 
            (customer_id, customer_name, subject, reminder_datetime, phone_number, status)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            request.customer_id,
            request.customer_name,
            request.subject,
            request.reminder_datetime,
            phone_number,
            'scheduled'
        ))
        
        reminder_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        # WhatsApp mesajını hazırla
        message = f"""ðŸ”” *MarkExpert Hatırlatma*

Sayın kullanıcımız,

*{request.customer_name}* firması için *{request.subject}* konulu hatırlatma mesajıdır.

MarkExpert iyi çalışmalar diler. ðŸš€"""
        
        # Mesaj kaydedildi, scheduler zamanı gelince gönderecek
        # (Test için hemen göndermek istersen alttaki satırı uncomment et)
        # send_whatsapp_message_now(phone_number, message, reminder_id)
        
        # Activity log
        log_activity(
            1, 
            'whatsapp_reminder', 
            'WhatsApp hatırlatıcısı zamanlandı',
            f"Müşteri: {request.customer_name}, Konu: {request.subject}, Tarih: {request.reminder_datetime}",
            'clock',
            'green'
        )
        
        return {
            "success": True,
            "message": f"WhatsApp hatırlatıcısı {request.reminder_datetime} için zamanlandı",
            "reminder_id": reminder_id,
            "phone": phone_number,
            "scheduled_time": request.reminder_datetime,
            "whatsapp_message": message,
            "sent_immediately": False  # Scheduler tarafından gönderilecek
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"WhatsApp hatırlatıcı hatası: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ===== WHATSAPP TEST ENDPOINT =====

@app.post("/api/whatsapp/test")
async def test_whatsapp(phone: str, message: str = "ðŸ”” MarkExpert Test Mesajı\n\nBu bir test mesajıdır. ✅"):
    """
    WhatsApp bağlantısını test et
    
    Kullanım:
    POST /api/whatsapp/test
    Body: {"phone": "5551234567", "message": "Test"}
    """
    try:
        if not twilio_client:
            return {
                "success": False,
                "error": "Twilio client başlatılmamış. .env dosyasını kontrol edin."
            }
        
        # Mesajı gönder
        success = send_whatsapp_message_now(phone, message)
        
        if success:
            return {
                "success": True,
                "message": "Test mesajı başarıyla gönderildi!",
                "phone": phone
            }
        else:
            return {
                "success": False,
                "error": "Mesaj gönderilemedi. Konsol loglarını kontrol edin."
            }
            
    except Exception as e:
        print(f"Test hatası: {e}")
        traceback.print_exc()
        return {
            "success": False,
            "error": str(e)
        }


# ===== WHATSAPP SCHEDULER =====

def check_pending_reminders():
    """Zamanı gelen hatırlatıcıları kontrol et ve gönder"""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Türkiye saati (UTC+3)
        import pytz
        turkey_tz = pytz.timezone('Europe/Istanbul')
        now = datetime.now(turkey_tz).isoformat()
        
        print(f"ðŸ• Kontrol: {now[:19]}")  # Debug için
        
        # Zamanı gelmiş, henüz gönderilmemiş hatırlatıcıları bul
        cursor.execute('''
            SELECT id, phone_number, customer_name, subject, reminder_datetime
            FROM whatsapp_reminders
            WHERE status = 'scheduled' 
            AND reminder_datetime <= ?
        ''', (now,))
        
        reminders = cursor.fetchall()
        conn.close()
        
        if reminders:
            print(f"\nâ° {len(reminders)} hatırlatıcı zamanı geldi, gönderiliyor...")
        
        for reminder in reminders:
            reminder_id, phone, customer_name, subject, scheduled_time = reminder
            
            # Mesajı hazırla
            message = f"""ðŸ”” *MarkExpert Hatırlatma*

Sayın kullanıcımız,

*{customer_name}* firması için *{subject}* konulu hatırlatma mesajıdır.

MarkExpert iyi çalışmalar diler. ðŸš€"""
            
            # Mesajı gönder
            print(f"   ðŸ“± Gönderiliyor: {customer_name} - {subject}")
            send_whatsapp_message_now(phone, message, reminder_id)
            
    except Exception as e:
        print(f"Scheduler hatası: {e}")
        traceback.print_exc()

# =====================================================
# BENZERLİK ARAŞTIRMA API ENDPOINTS
# =====================================================

class SimilaritySearchCreate(BaseModel):
    trademark_id: int
    bulletin_number: Optional[str] = None
    similar_marks: List[Dict[str, Any]]
    notes: Optional[str] = None

@app.post("/api/similarity/search")
async def save_similarity_search(
    data: SimilaritySearchCreate,
    current_user: dict = Depends(get_current_user)
):
    """Benzerlik araştırması sonucunu kaydet"""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # Marka bilgisini al
        cursor.execute('''
            SELECT name FROM user_trademarks WHERE id = ?
        ''', (data.trademark_id,))
        trademark_row = cursor.fetchone()
        trademark_name = trademark_row[0] if trademark_row else "Bilinmeyen Marka"
        
        total_similar = len(data.similar_marks)
        
        # Risk skorunu EN YÜKSEK benzerlik oranına göre hesapla
        if total_similar > 0:
            # Tüm benzerlik skorlarını al
            similarity_scores = [mark.get('score', 0) for mark in data.similar_marks]
            # En yüksek skoru al
            max_similarity = max(similarity_scores)
            risk_score = max_similarity  # Direkt benzerlik oranını kullan (0-100)
        else:
            risk_score = 0
        
        # Risk seviyesini belirle
        if risk_score >= 70:
            risk_level = 'high'      # %70+ benzerlik = YÜKsEK RİSK
        elif risk_score >= 40:
            risk_level = 'medium'    # %40-69 benzerlik = ORTA RİSK
        else:
            risk_level = 'low'       # %0-39 benzerlik = DÜŞÜK RİSK
        
        cursor.execute('''
            INSERT INTO similarity_searches 
            (trademark_id, search_date, bulletin_number, total_similar, risk_score, risk_level, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            data.trademark_id,
            datetime.now().isoformat(),
            data.bulletin_number,
            total_similar,
            risk_score,
            risk_level,
            data.notes
        ))
        
        search_id = cursor.lastrowid
        
        for mark in data.similar_marks:
            cursor.execute('''
                INSERT INTO similar_trademarks 
                (search_id, similar_name, similar_app_number, similarity_score, 
                 applicant, application_date, classes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                search_id,
                mark.get('name'),
                mark.get('app_number'),
                mark.get('score', 0),
                mark.get('applicant'),
                mark.get('application_date'),
                mark.get('classes')
            ))
        
        # AKTİVİTE LOG EKLE
        risk_emoji = '⚠️' if risk_level == 'high' else '⚡' if risk_level == 'medium' else '✅'
        
        # Detay mesajı: Sonuç sayısı + En yüksek benzerlik oranı
        if total_similar > 0:
            action_detail = f'{total_similar} benzer marka - En yüksek: %{int(risk_score)} - Risk: {risk_level.upper()}'
        else:
            action_detail = 'Benzer marka bulunamadı - Risk: LOW'
        
        cursor.execute('''
            INSERT INTO activity_logs 
            (user_id, action_type, action_title, action_detail, icon_type, icon_color, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            current_user['id'],
            'similarity_search',
            f'{trademark_name} benzerlik araması',
            action_detail,
            'search',
            'amber' if risk_level == 'high' else 'blue' if risk_level == 'medium' else 'green',
            datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        ))
        
        conn.commit()
        conn.close()
        
        return {
            "success": True,
            "search_id": search_id,
            "risk_score": risk_score,
            "risk_level": risk_level
        }
        
    except Exception as e:
        print(f"Benzerlik kayıt hatası: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/trademarks/{trademark_id}/similarity-history")
async def get_similarity_history(trademark_id: int):
    """Markanın benzerlik araştırma geçmişini getir"""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, search_date, bulletin_number, total_similar, risk_score, risk_level, notes
            FROM similarity_searches
            WHERE trademark_id = ?
            ORDER BY search_date DESC
        ''', (trademark_id,))
        
        searches = []
        for row in cursor.fetchall():
            search_id = row[0]
            
            cursor.execute('''
                SELECT similar_name, similar_app_number, similarity_score, 
                       applicant, application_date, classes, status, action_taken
                FROM similar_trademarks
                WHERE search_id = ?
                ORDER BY similarity_score DESC
            ''', (search_id,))
            
            similar_marks = [{
                "name": sm[0], "app_number": sm[1], "score": sm[2],
                "applicant": sm[3], "application_date": sm[4], 
                "classes": sm[5], "status": sm[6], "action_taken": sm[7]
            } for sm in cursor.fetchall()]
            
            searches.append({
                "id": row[0], "search_date": row[1], "bulletin_number": row[2],
                "total_similar": row[3], "risk_score": row[4], 
                "risk_level": row[5], "notes": row[6],
                "similar_marks": similar_marks
            })
        
        conn.close()
        return searches
        
    except Exception as e:
        print(f"Geçmiş getirme hatası: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/customers/{customer_id}/risk-summary")
async def get_customer_risk_summary(customer_id: int):
    """Müşterinin tüm markalarının risk özetini getir"""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        cursor = conn.cursor()
        
        # user_trademarks tablosundan marka ID'lerini al
        cursor.execute('SELECT id FROM user_trademarks WHERE customer_id = ?', (customer_id,))
        trademark_ids = [row[0] for row in cursor.fetchall()]
        
        if not trademark_ids:
            return {
                "total_marks": 0, "marks_with_risk": 0, "avg_risk": 0,
                "high_risk_count": 0, "medium_risk_count": 0, "low_risk_count": 0
            }
        
        placeholders = ','.join('?' * len(trademark_ids))
        cursor.execute(f'''
            SELECT ss.trademark_id, ss.total_similar, ss.risk_score, ss.risk_level
            FROM similarity_searches ss
            INNER JOIN (
                SELECT trademark_id, MAX(search_date) as max_date
                FROM similarity_searches
                WHERE trademark_id IN ({placeholders})
                GROUP BY trademark_id
            ) latest ON ss.trademark_id = latest.trademark_id AND ss.search_date = latest.max_date
        ''', trademark_ids)
        
        searches = cursor.fetchall()
        conn.close()
        
        marks_with_risk = len([s for s in searches if s[1] > 0])
        avg_risk = round(sum(s[2] for s in searches) / len(searches)) if searches else 0
        high = len([s for s in searches if s[2] >= 70])
        medium = len([s for s in searches if 40 <= s[2] < 70])
        low = len([s for s in searches if s[2] < 40])
        
        return {
            "total_marks": len(trademark_ids),
            "marks_with_risk": marks_with_risk,
            "avg_risk": avg_risk,
            "high_risk_count": high,
            "medium_risk_count": medium,
            "low_risk_count": low
        }
        
    except Exception as e:
        print(f"Risk özeti hatası: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Scheduler'ı başlat
if BackgroundScheduler:
    scheduler = BackgroundScheduler()
    # Her dakika kontrol et
    scheduler.add_job(check_pending_reminders, 'interval', minutes=1)
    scheduler.start()
    print("â° WhatsApp Scheduler başlatıldı (her dakika kontrol)")
else:
    print("âš ï¸ APScheduler bulunamadı - Otomatik gönderim devre dışı")


# =====================================================
# SUPER ADMIN API ENDPOINTS
# =====================================================

class OrganizationCreate(BaseModel):
    name: str
    subscription_plan: str = 'guest'
    max_users: int = 1

class OrganizationUpdate(BaseModel):
    name: Optional[str] = None
    subscription_plan: Optional[str] = None
    max_users: Optional[int] = None
    is_active: Optional[bool] = None

class UserCreate(BaseModel):
    email: str
    password: str
    full_name: str
    company: Optional[str] = None
    organization_id: Optional[int] = None
    role: str = 'member'
    is_organization_admin: bool = False

@app.get("/api/admin/organizations")
async def get_all_organizations(admin_id: int = Depends(require_super_admin)):
    """Tüm organizasyonları listele (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT o.*, COUNT(u.id) as user_count
        FROM organizations o
        LEFT JOIN users u ON o.id = u.organization_id
        GROUP BY o.id
        ORDER BY o.created_at DESC
    ''')
    
    rows = cursor.fetchall()
    conn.close()
    
    organizations = []
    for row in rows:
        organizations.append({
            'id': row['id'],
            'name': row['name'],
            'subscription_plan': row['subscription_plan'],
            'max_users': row['max_users'],
            'user_count': row['user_count'],
            'is_active': row['is_active'],
            'subscription_expires': row['subscription_expires'],
            'created_at': row['created_at']
        })
    
    return organizations

@app.post("/api/admin/organizations")
async def create_organization(org: OrganizationCreate, admin_id: int = Depends(require_super_admin)):
    """Yeni organizasyon oluştur (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO organizations (name, subscription_plan, max_users)
        VALUES (?, ?, ?)
    ''', (org.name, org.subscription_plan, org.max_users))
    
    org_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return {
        "message": "Organizasyon oluşturuldu",
        "id": org_id,
        "name": org.name
    }

@app.put("/api/admin/organizations/{org_id}")
async def update_organization(org_id: int, org: OrganizationUpdate, admin_id: int = Depends(require_super_admin)):
    """Organizasyon güncelle (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    updates = []
    params = []
    
    if org.name is not None:
        updates.append("name = ?")
        params.append(org.name)
    if org.subscription_plan is not None:
        updates.append("subscription_plan = ?")
        params.append(org.subscription_plan)
    if org.max_users is not None:
        updates.append("max_users = ?")
        params.append(org.max_users)
    if org.is_active is not None:
        updates.append("is_active = ?")
        params.append(org.is_active)
    
    if not updates:
        raise HTTPException(status_code=400, detail="Güncellenecek alan yok")
    
    params.append(org_id)
    query = f"UPDATE organizations SET {', '.join(updates)} WHERE id = ?"
    
    cursor.execute(query, params)
    conn.commit()
    conn.close()
    
    return {"message": "Organizasyon güncellendi"}

@app.get("/api/admin/users")
async def get_all_users(admin_id: int = Depends(require_super_admin)):
    """Tüm kullanıcıları listele (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT u.id, u.email, u.full_name, u.company, u.role, 
               u.organization_id, u.is_organization_admin, u.created_at,
               o.name as org_name
        FROM users u
        LEFT JOIN organizations o ON u.organization_id = o.id
        ORDER BY u.created_at DESC
    ''')
    
    rows = cursor.fetchall()
    conn.close()
    
    users = []
    for row in rows:
        users.append({
            'id': row['id'],
            'email': row['email'],
            'full_name': row['full_name'],
            'company': row['company'],
            'role': row['role'],
            'organization_id': row['organization_id'],
            'organization_name': row['org_name'],
            'is_organization_admin': row['is_organization_admin'],
            'created_at': row['created_at']
        })
    
    return users

@app.post("/api/admin/users")
async def create_user(user: UserCreate, admin_id: int = Depends(require_super_admin)):
    """Yeni kullanıcı oluştur (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Email kontrolü
    cursor.execute('SELECT id FROM users WHERE email = ?', (user.email,))
    if cursor.fetchone():
        raise HTTPException(status_code=400, detail="Bu email zaten kullanılıyor")
    
    # Password hash
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    cursor.execute('''
        INSERT INTO users 
        (email, password_hash, full_name, company, role, organization_id, is_organization_admin)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        user.email,
        password_hash,
        user.full_name,
        user.company,
        user.role,
        user.organization_id,
        user.is_organization_admin
    ))
    
    user_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return {
        "message": "Kullanıcı oluşturuldu",
        "id": user_id,
        "email": user.email
    }

@app.delete("/api/admin/users/{user_id}")
async def delete_user(user_id: int, admin_id: int = Depends(require_super_admin)):
    """Kullanıcı sil (Super Admin)"""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Silinecek kullanıcının rolünü kontrol et
    cursor.execute('SELECT role FROM users WHERE id = ?', (user_id,))
    user = cursor.fetchone()
    
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    
    if user[0] == 'super_admin':
        conn.close()
        raise HTTPException(status_code=403, detail="Super Admin kullanıcıları silinemez")
    
    cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
    conn.commit()
    conn.close()
    
    return {"message": "Kullanıcı silindi"}

@app.delete("/api/admin/organizations/{org_id}")
async def delete_organization(org_id: int, admin_id: int = Depends(require_super_admin)):
    """Organizasyon sil (Super Admin)"""
    if org_id == 999:  # Super Admin org silinemesin
        raise HTTPException(status_code=403, detail="Super Admin organizasyonu silinemez")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM organizations WHERE id = ?', (org_id,))
    conn.commit()
    conn.close()
    
    return {"message": "Organizasyon silindi"}



# ORGANIZATION ADMIN API ENDPOINTS

@app.get("/api/organization/users")
async def get_organization_users(current_user_id: int = Depends(get_current_user_id)):
    """Kendi organizasyonunun kullanıcılarını listele"""
    user_info = get_user_info(current_user_id)
    
    if not user_info or not user_info['organization_id']:
        raise HTTPException(status_code=403, detail="Organizasyon bulunamadı")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT id, email, full_name, company, role, is_organization_admin, created_at
        FROM users
        WHERE organization_id = ?
        ORDER BY created_at DESC
    ''', (user_info['organization_id'],))
    
    rows = cursor.fetchall()
    conn.close()
    
    users = []
    for row in rows:
        users.append({
            'id': row['id'],
            'email': row['email'],
            'full_name': row['full_name'],
            'company': row['company'],
            'role': row['role'],
            'is_organization_admin': row['is_organization_admin'],
            'created_at': row['created_at']
        })
    
    return users

@app.post("/api/organization/users")
async def create_organization_user(user: UserCreate, current_user_id: int = Depends(get_current_user_id)):
    """Organizasyonuna yeni kullanıcı ekle"""
    user_info = get_user_info(current_user_id)
    
    # Sadece organization admin ekleyebilir
    if not user_info or not user_info['is_organization_admin']:
        raise HTTPException(status_code=403, detail="Sadece Organization Admin kullanıcı ekleyebilir")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Kullanıcı limiti kontrolü
    cursor.execute('SELECT COUNT(*) FROM users WHERE organization_id = ?', (user_info['organization_id'],))
    current_count = cursor.fetchone()[0]
    
    if current_count >= user_info['max_users']:
        raise HTTPException(status_code=400, detail=f"Kullanıcı limiti doldu ({user_info['max_users']} kullanıcı)")
    
    # Email kontrolü
    cursor.execute('SELECT id FROM users WHERE email = ?', (user.email,))
    if cursor.fetchone():
        raise HTTPException(status_code=400, detail="Bu email zaten kullanılıyor")
    
    # Password hash
    password_hash = hashlib.sha256(user.password.encode()).hexdigest()
    
    # Super admin olmaya izin verme
    if user.role == 'super_admin':
        raise HTTPException(status_code=403, detail="Super admin oluşturamazsınız")
    
    cursor.execute('''
        INSERT INTO users 
        (email, password_hash, full_name, company, role, organization_id, is_organization_admin)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        user.email,
        password_hash,
        user.full_name,
        user.company,
        user.role if user.role != 'super_admin' else 'member',
        user_info['organization_id'],
        user.is_organization_admin
    ))
    
    user_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    return {
        "message": "Kullanıcı oluşturuldu",
        "id": user_id,
        "email": user.email
    }

@app.delete("/api/organization/users/{user_id}")
async def delete_organization_user(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    """Organizasyonundan kullanıcı sil"""
    user_info = get_user_info(current_user_id)
    
    # Sadece organization admin silebilir
    if not user_info or not user_info['is_organization_admin']:
        raise HTTPException(status_code=403, detail="Sadece Organization Admin kullanıcı silebilir")
    
    # Kendini silemesin
    if user_id == current_user_id:
        raise HTTPException(status_code=400, detail="Kendinizi silemezsiniz")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    
    # Aynı organizasyondan mı kontrol et
    cursor.execute('SELECT organization_id FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    
    if not row or row[0] != user_info['organization_id']:
        raise HTTPException(status_code=403, detail="Bu kullanıcıyı silemezsiniz")
    
    cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
    conn.commit()
    conn.close()
    
    return {"message": "Kullanıcı silindi"}

@app.get("/api/organization/info")
async def get_organization_info(current_user_id: int = Depends(get_current_user_id)):
    """Kendi organizasyon bilgilerini getir"""
    user_info = get_user_info(current_user_id)
    
    if not user_info or not user_info['organization_id']:
        raise HTTPException(status_code=403, detail="Organizasyon bulunamadı")
    
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT o.*, COUNT(u.id) as user_count
        FROM organizations o
        LEFT JOIN users u ON o.id = u.organization_id
        WHERE o.id = ?
        GROUP BY o.id
    ''', (user_info['organization_id'],))
    
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="Organizasyon bulunamadı")
    
    return {
        'id': row['id'],
        'name': row['name'],
        'subscription_plan': row['subscription_plan'],
        'max_users': row['max_users'],
        'user_count': row['user_count'],
        'is_active': row['is_active']
    }


if __name__ == "__main__":
    import uvicorn
    print("ðŸš€ MarkExpert API başlatılıyor...")
    print("ðŸŒ http://localhost:8000")
    print("ðŸ“š Docs: http://localhost:8000/docs")
    print("ðŸŽ¨ Dashboard: http://localhost:8000/dashboard")
    print("ðŸ”‘ Demo: demo@markexpert.com / demo123")
    if twilio_client:
        print("✅ WhatsApp: Aktif (Twilio)")
    else:
        print("âš ï¸ WhatsApp: Devre Dışı")
    uvicorn.run(app, host="0.0.0.0", port=8000)
