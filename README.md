# AI Legal Property Document Analyzer – Tamil Nadu
## Development Phase 1: Application Foundation

A production-grade LegalTech web application engineered to support preliminary property due diligence and title verification across Tamil Nadu revenue and registration jurisdictions.

---

## 🏛️ Executive Architectural Summary

In Phase 1 (Application Foundation), the platform establishes a secure, modular foundation for ingesting, categorizing, preserving, and verifying Tamil Nadu property documents. Original files are treated as untrusted inputs and preserved with bit-for-bit fidelity, cryptographically fingerprinted using SHA-256, and indexed against official revenue and survey parameters (District, Taluk, Village, Survey Number, Sub-division, and Patta).

> **Official Disclaimer:** This platform is an administrative and preliminary due-diligence assistance system. It does not authenticate or certify the legal validity, title marketability, or genuineness of uploaded documents. Official legal opinions must be obtained from an Advocate enrolled with the Bar Council of Tamil Nadu & Puducherry, accompanied by formal encumbrance searches on TNREGINET.

---

## 🛠️ Technology Stack

| Component | Technology | Description |
| :--- | :--- | :--- |
| **Frontend UI** | Streamlit | Responsive LegalTech interface with custom CSS styling |
| **Backend Core** | Python 3.11+ | Clean service-layer pattern with separation of concerns |
| **ORM & Database** | SQLAlchemy 2.0 | ANSI SQL abstraction (SQLite default, PostgreSQL ready) |
| **PDF Processing** | PyMuPDF (`pymupdf`) | High-speed PDF rendering, page navigation, and metadata parsing |
| **Image Processing** | Pillow & OpenCV | Deep image verification, format validation, and inspection |
| **Security & Hashing** | Python `hashlib` & `bcrypt` | SHA-256 file checksums & bcrypt credential protection |
| **Environment Config** | `python-dotenv` | Centralized 12-factor configuration via `.env` |
| **Logging** | Python `logging` | Centralized file and console audit-trail logging |
| **Test Suite** | `pytest` | 100% automated test coverage across all core requirements |

---

## 📂 Project Folder Structure

```
AI Document Analyzer  project/
├── app/
│   ├── __init__.py
│   ├── main.py                     # Streamlit application entrypoint & router
│   ├── config.py                   # Centralized configuration & logging setup
│   ├── database/
│   │   ├── __init__.py
│   │   ├── connection.py           # Engine & SessionLocal (SQLite + PostgreSQL)
│   │   ├── models.py               # ORM Models (Users, Properties, Documents, AuditLog)
│   │   └── init_db.py              # Schema migration & default seed script
│   ├── modules/
│   │   ├── __init__.py
│   │   ├── dashboard.py            # Module 1: Metric cards, category chart & activity
│   │   ├── property_management.py  # Module 2: Property profile CRUD & revenue fields
│   │   ├── document_upload.py      # Module 3 & 4: Multi-upload & 16 deed categories
│   │   ├── document_repository.py  # Module 5: Archive, preview, download, SHA-256 check
│   │   ├── analysis_reports.py     # Module 6: Phase 2 AI roadmap & preview
│   │   └── settings.py             # Module 7: Diagnostics & database health
│   ├── services/
│   │   ├── __init__.py
│   │   ├── audit_service.py        # Immutable system & change audit logging
│   │   ├── file_storage.py         # Safe on-disk file storage (unaltered bytes)
│   │   ├── file_integrity.py       # SHA-256 computation & tamper detection
│   │   ├── property_service.py     # Property business logic & query filters
│   │   └── document_service.py     # Document lifecycle & Phase 2 interface stubs
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── constants.py            # 16 deed categories, 38 TN districts, units
│   │   ├── validators.py           # Magic bytes, MIME checks, size & path traversal guards
│   │   └── helpers.py              # Unique ref generation, formatting, password hashing
│   └── storage/
│       └── originals/              # Protected storage for original uploaded documents
├── storage/
│   └── originals/                  # Root-level storage fallback
├── tests/
│   ├── __init__.py
│   ├── conftest.py                 # Pytest fixtures & isolated test database setup
│   ├── test_database.py            # Tests for DB initialization & audit logging
│   ├── test_property_management.py # Tests for Property CRUD & validation
│   ├── test_document_upload.py     # Tests for file upload, validation & association
│   └── test_file_integrity.py     # Tests for SHA-256 calculation & tamper detection
├── .env                            # Active environment configuration
├── .env.example                    # Environment template
├── .gitignore                      # Git exclusion rules
├── requirements.txt                # Python dependencies
└── README.md                       # Comprehensive system documentation
```

---

## 🗄️ Database Design & Schema

The database is built on SQLAlchemy 2.0 with foreign keys, cascading constraints, and indexes.

### 1. `users` Table
Stores administrative and legal officer identities with bcrypt password hashes.
- `user_id` (Integer, Primary Key)
- `name` (VARCHAR(100), NOT NULL)
- `email` (VARCHAR(255), UNIQUE, NOT NULL, INDEXED)
- `password_hash` (VARCHAR(255), NOT NULL)
- `created_at` (DATETIME, UTC)

### 2. `properties` Table
Captures Tamil Nadu revenue and registration jurisdictions.
- `property_id` (Integer, Primary Key)
- `property_reference` (VARCHAR(64), UNIQUE, NOT NULL, INDEXED) — e.g., `TN-CHE-20261123-7A8B`
- `property_name` (VARCHAR(255), NOT NULL)
- `address` (TEXT)
- `district` (VARCHAR(100), NOT NULL, INDEXED) — Supports all 38 Tamil Nadu districts
- `taluk` (VARCHAR(100)) — Revenue taluk (வட்டம்)
- `village` (VARCHAR(100)) — Revenue village (கிராமம்)
- `survey_number` (VARCHAR(100), NOT NULL, INDEXED) — புல எண்
- `subdivision_number` (VARCHAR(100)) — உட்பிரிவு எண்
- `patta_number` (VARCHAR(100)) — பட்டா எண்
- `extent` (FLOAT) — Extent of land
- `extent_unit` (VARCHAR(50)) — Units (Grounds, Cents, Sq. Ft, Acres, Hectares)
- `property_type` (VARCHAR(100)) — Residential Plot, Flat, Commercial, Agricultural, etc.
- `owner_name` (VARCHAR(255), NOT NULL, INDEXED)
- `remarks` (TEXT)
- `created_at` (DATETIME, UTC)
- `updated_at` (DATETIME, UTC)

### 3. `documents` Table
Preserves metadata, category, and SHA-256 checksums of original uploaded files.
- `document_id` (Integer, Primary Key)
- `property_id` (Integer, FK -> `properties.property_id` ON DELETE CASCADE, INDEXED)
- `original_filename` (VARCHAR(255), NOT NULL)
- `stored_filename` (VARCHAR(255), UNIQUE, NOT NULL) — UUID4-based safe filename
- `document_category` (VARCHAR(100), NOT NULL, INDEXED) — One of 16 Tamil Nadu deed types
- `file_type` (VARCHAR(20), NOT NULL) — `pdf`, `jpg`, `jpeg`, `png`
- `file_size` (BIGINT, NOT NULL) — In bytes
- `storage_path` (VARCHAR(500), NOT NULL) — Safe path inside storage directory
- `sha256_hash` (VARCHAR(64), NOT NULL, INDEXED) — 64-character lowercase hex digest
- `upload_status` (VARCHAR(50), NOT NULL) — `COMPLETED`
- `uploaded_at` (DATETIME, UTC, INDEXED)

### 4. `audit_logs` Table
Immutable operational and compliance audit trail.
- `log_id` (Integer, Primary Key)
- `user_id` (Integer, FK -> `users.user_id` ON DELETE SET NULL, NULLABLE)
- `action` (VARCHAR(100), NOT NULL, INDEXED) — `PROPERTY_CREATE`, `DOCUMENT_UPLOAD`, etc.
- `entity_type` (VARCHAR(100), NOT NULL) — `PROPERTY`, `DOCUMENT`, `SYSTEM`
- `entity_id` (VARCHAR(100), NULLABLE)
- `timestamp` (DATETIME, UTC, INDEXED)
- `details` (TEXT, NULLABLE)

---

## 🏷️ The 16 Legal Document Categories (Tamil Nadu)

| # | Category Name | Tamil Name | Legal / Due Diligence Significance |
| :- | :--- | :--- | :--- |
| 1 | **Sale Deed** | கிரய பத்திரம் | Principal registered conveyance deed transferring ownership. |
| 2 | **Parent Deed** | தாய் பத்திரம் | Historical prior link documents establishing 30-year chain of title. |
| 3 | **Encumbrance Certificate (EC)** | வில்லங்கச் சான்றிதழ் | TNREGINET Form 15 certified copy verifying registered charges/mortgages. |
| 4 | **Patta** | பட்டா / சிட்டா | Revenue record of landholding issued by Tahsildar (Tamil Nadu e-Services). |
| 5 | **FMB Sketch** | புல வரைபடம் (Field Measurement Book) | Survey sketch depicting exact boundaries, dimensions, and sub-divisions. |
| 6 | **Gift Deed** | தான பத்திரம் | Voluntary transfer of immovable property without consideration. |
| 7 | **Settlement Deed** | செட்டில்மெண்ட் பத்திரம் | Family settlement deed creating life-interests or transfers among relatives. |
| 8 | **Partition Deed** | பாகப்பிரிவினை பத்திரம் | Division of ancestral / joint coparcenary property among legal heirs. |
| 9 | **Release Deed** | விடுதலை பத்திரம் | Relinquishment of rights by co-sharers in an undivided property. |
| 10 | **Mortgage Deed** | அடமான பத்திரம் | Simple or equitable mortgage creating legal charge in favor of lender. |
| 11 | **Power of Attorney** | பொது அதிகார பத்திரம் (PoA) | Authorization to represent or execute sale on behalf of the registered owner. |
| 12 | **Legal Heir Certificate** | வாரிசு சான்றிதழ் | Revenue certificate certifying lawful successors of deceased owner. |
| 13 | **Death Certificate** | இறப்புச் சான்றிதழ் | Municipal/Panchayat certificate certifying date of death of prior owner. |
| 14 | **Building Approval** | கட்டட அனுமதி வரைபடம் | Sanctioned building plan approval from CMDA, DTCP, or Corporation. |
| 15 | **Layout Approval** | மனைப்பிரிவு அனுமதி | Sanctioned layout plan from DTCP / CMDA for plotted developments. |
| 16 | **Other Documents** | பிற ஆவணங்கள் | Property tax receipts, EB receipts, water tax, and legal notices. |

---

## 🔒 Security & Data Integrity Features

1. **Untrusted Input Quarantine:** All uploaded documents are treated as untrusted binary blobs.
2. **Double Extension & Malicious Executable Defense:** Blocks `.exe`, `.bat`, `.sh`, `.cmd`, `.py`, `.vbs`, etc., including spoofed names like `deed.pdf.exe`.
3. **Magic Byte Content Verification:**
   - PDF files must start with `%PDF-` and be structurally parseable by PyMuPDF.
   - JPEG images must start with `\xff\xd8\xff` and verify via Pillow.
   - PNG images must start with `\x89PNG\r\n\x1a\n` and verify via Pillow.
4. **Path Traversal Protection:** Internal storage paths use UUID4 filenames (`doc_<uuid4>.<ext>`) and enforce boundary checks preventing directory traversal (`is_safe_path`).
5. **Bit-for-Bit Preservation:** Files are saved directly as original raw binary bytes without modification, re-compression, or watermarking.
6. **SHA-256 Cryptographic Verification:** Calculates and stores the 64-character SHA-256 hash at upload. The Repository module allows on-demand verification by reading raw disk bytes, immediately flagging any byte tampering (`status: TAMPERED`) or deleted files (`status: MISSING`).
7. **Credential Security:** Administrative credentials are encrypted using `bcrypt` with salt rounds.

---

## 🚀 Setup & Execution Instructions

### Prerequisites
- Python 3.10, 3.11, or 3.12 installed.
- Git.

### 1. Clone & Enter the Directory
```bash
git clone <repository-url>
cd "AI Document Analyzer  project"
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
Default SQLite database and storage paths are pre-configured:
```env
APP_NAME="AI Legal Property Document Analyzer – Tamil Nadu"
DATABASE_URL=sqlite:///./tn_legal_property.db
STORAGE_DIR=./storage/originals
MAX_UPLOAD_SIZE_MB=25
ALLOWED_EXTENSIONS=pdf,jpg,jpeg,png
LOG_LEVEL=INFO
LOG_FILE=./app.log
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Initialize Database
Initialize tables, create schema indexes, and seed the default Legal Officer profile:
```bash
python -m app.database.init_db
```
Default administrator account:
- **Email:** `officer@tnlegal.gov.in`
- **Password:** `TNDueDiligence@2026`

### 5. Run the Application
Start the Streamlit application:
```bash
streamlit run app/main.py
```
Open your browser at `http://localhost:8501`.

---

## 🧪 Automated Testing Suite

The application includes an automated test suite verifying all 11 core functional and security specifications:

```bash
pytest -v
```

### Actual Test Execution Output:
```
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-8.4.2, pluggy-1.7.0
rootdir: D:\Gen AI\AI Document Analyzer  project
plugins: anyio-4.15.1, langsmith-0.14.12, cov-6.3.0
collected 11 items

tests/test_database.py::test_database_initialization PASSED              [  9%]
tests/test_database.py::test_audit_log_creation PASSED                   [ 18%]
tests/test_document_upload.py::test_document_upload_success PASSED       [ 27%]
tests/test_document_upload.py::test_invalid_file_rejection PASSED        [ 36%]
tests/test_document_upload.py::test_file_size_validation PASSED          [ 45%]
tests/test_document_upload.py::test_document_to_property_association PASSED [ 54%]
tests/test_file_integrity.py::test_sha256_hash_calculation PASSED        [ 63%]
tests/test_file_integrity.py::test_original_file_integrity_verification PASSED [ 72%]
tests/test_property_management.py::test_property_creation PASSED         [ 81%]
tests/test_property_management.py::test_property_update PASSED           [ 90%]
tests/test_property_management.py::test_property_deletion PASSED         [100%]

============================= 11 passed in 1.62s ==============================
```

### Test Requirements Traceability:
| # | Requirement | Test Case | Status |
| :- | :--- | :--- | :--- |
| 1 | Database initialisation | `test_database_initialization` | ✅ PASSED |
| 2 | Property creation | `test_property_creation` | ✅ PASSED |
| 3 | Property update | `test_property_update` | ✅ PASSED |
| 4 | Property deletion | `test_property_deletion` | ✅ PASSED |
| 5 | Document upload | `test_document_upload_success` | ✅ PASSED |
| 6 | Invalid file rejection | `test_invalid_file_rejection` | ✅ PASSED |
| 7 | File-size validation | `test_file_size_validation` | ✅ PASSED |
| 8 | SHA-256 hash calculation | `test_sha256_hash_calculation` | ✅ PASSED |
| 9 | Original file integrity verification | `test_original_file_integrity_verification` | ✅ PASSED |
| 10 | Document-to-property association | `test_document_to_property_association` | ✅ PASSED |
| 11 | Audit log creation | `test_audit_log_creation` | ✅ PASSED |

---

## 🐘 PostgreSQL Migration Guide

To switch from SQLite to PostgreSQL in production:
1. In PostgreSQL, create a database:
   ```sql
   CREATE DATABASE tn_legal_property_db;
   ```
2. Update `.env`:
   ```env
   DATABASE_URL=postgresql://postgres:your_password@localhost:5432/tn_legal_property_db
   ```
3. Install PostgreSQL driver:
   ```bash
   pip install psycopg2-binary
   ```
4. Run schema initialization:
   ```bash
   python -m app.database.init_db
   ```
All models, foreign keys, and indexes will automatically be provisioned in PostgreSQL without altering application code.

---

## 🔮 Phase 2 AI Roadmap Preview

The foundation includes clean service interfaces (`extract_document_text` and `analyze_document_clauses` in [`document_service.py`](file:///d:/Gen%20AI/AI%20Document%20Analyzer%20%20project/app/services/document_service.py#L235-L252)) ready to accept:
- **Bilingual Tamil & English OCR:** Custom layout detection for registered deeds (*கிரய பத்திரம்*) and computerized Patta/Chitta.
- **Agentic AI Title Flow:** Automatic 30-year chain of title reconstruction and discrepancy detection across parent deeds.
- **Guideline Value & EC Cross-Check:** Integration with TNREGINET encumbrance reconciliation.
