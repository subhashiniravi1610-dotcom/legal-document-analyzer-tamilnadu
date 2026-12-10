"""Document processing, storage, integrity validation, and categorization service.
Enforces security checks on untrusted file uploads and preserves original files unmodified.
"""

from typing import Optional, List, Dict, Any
from sqlalchemy.orm import joinedload
from app.config import logger
from app.database.connection import get_db_session
from app.database.models import Document, Property
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.file_storage import FileStorageService
from app.services.file_integrity import FileIntegrityService
from app.utils.constants import AuditAction, DOCUMENT_CATEGORIES
from app.utils.validators import (
    validate_file_extension,
    validate_file_size,
    validate_file_content,
    sanitize_filename,
)


class DocumentService:
    """Service handling document lifecycle, security scanning, persistence, and verification."""

    def __init__(self):
        self.storage = FileStorageService()
        self.integrity = FileIntegrityService()

    def upload_document(
        self,
        property_id: int,
        original_filename: str,
        file_bytes: bytes,
        document_category: str,
        user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> Document:
        """Validate, hash, store, and record an uploaded property document."""
        if acting_role is not None or user_id is not None:
            AuthService.assert_property_access(property_id, user_id=user_id, role=acting_role)
        # 1. Verify property existence
        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                raise ValueError(f"Target property with ID {property_id} does not exist.")
            prop_ref = prop.property_reference

        # 2. Validate category
        if document_category not in DOCUMENT_CATEGORIES:
            raise ValueError(
                f"Invalid document category '{document_category}'. Must be one of registered categories."
            )

        # 3. Validate file extension & security
        is_ext_valid, ext, ext_err = validate_file_extension(original_filename)
        if not is_ext_valid:
            raise ValueError(f"Extension validation failed: {ext_err}")

        # 4. Validate file size
        is_size_valid, size_err = validate_file_size(file_bytes)
        if not is_size_valid:
            raise ValueError(f"File size validation failed: {size_err}")

        # 5. Deep content inspection (magic bytes + integrity)
        is_content_valid, content_err = validate_file_content(file_bytes, ext)
        if not is_content_valid:
            raise ValueError(f"File content security validation failed: {content_err}")

        # 6. Calculate cryptographic SHA-256 hash of original unmodified bytes
        sha256_hash = self.integrity.compute_sha256(file_bytes)

        # 7. Persist exact raw bytes to disk safely
        clean_filename = sanitize_filename(original_filename)
        stored_filename, storage_path, file_size = self.storage.save_file(
            file_bytes=file_bytes,
            original_filename=clean_filename,
        )

        # 8. Record in database
        with get_db_session() as session:
            new_doc = Document(
                property_id=property_id,
                original_filename=clean_filename,
                stored_filename=stored_filename,
                document_category=document_category,
                file_type=ext.lower(),
                file_size=file_size,
                storage_path=storage_path,
                sha256_hash=sha256_hash,
                upload_status="COMPLETED",
            )
            session.add(new_doc)
            session.flush()

            # Record audit log
            AuditService.log_action(
                action=AuditAction.DOCUMENT_UPLOAD,
                entity_type="DOCUMENT",
                entity_id=str(new_doc.document_id),
                details=f"Uploaded '{clean_filename}' ({document_category}) for Property [{prop_ref}]. SHA256: {sha256_hash[:16]}...",
                user_id=user_id,
                session=session,
            )

            session.refresh(new_doc)
            doc_id = new_doc.document_id

        return self.get_document_by_id(doc_id)

    def get_document_by_id(self, document_id: int) -> Optional[Document]:
        """Retrieve document record by ID."""
        with get_db_session() as session:
            doc = (
                session.query(Document)
                .options(joinedload(Document.property))
                .filter_by(document_id=document_id)
                .first()
            )
            if doc:
                session.expunge_all()
            return doc

    def get_documents_by_property(
        self,
        property_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> List[Document]:
        """Retrieve all documents associated with a property (with optional RBAC enforcement)."""
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(property_id, user_id=acting_user_id, role=acting_role)
        with get_db_session() as session:
            docs = (
                session.query(Document)
                .options(joinedload(Document.property))
                .filter_by(property_id=property_id)
                .order_by(Document.uploaded_at.desc())
                .all()
            )
            session.expunge_all()
            return docs

    def get_all_documents(
        self,
        category: Optional[str] = None,
        property_id: Optional[int] = None,
        search: Optional[str] = None,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> List[Document]:
        """Fetch documents permitted for caller's role with optional category, property, and keyword filtering."""
        with get_db_session() as session:
            query = session.query(Document).options(joinedload(Document.property))

            if property_id:
                query = query.filter(Document.property_id == property_id)

            if category and category.strip() and category != "All":
                query = query.filter(Document.document_category == category.strip())

            if search and search.strip():
                term = f"%{search.strip()}%"
                query = query.filter(Document.original_filename.ilike(term))

            docs = query.order_by(Document.uploaded_at.desc()).all()
            if acting_role is not None or acting_user_id is not None:
                docs = [
                    d for d in docs
                    if d.property and AuthService.can_access_property(
                        d.property, user_id=acting_user_id, role=acting_role
                    )
                ]
            session.expunge_all()
            return docs

    def get_document_file_bytes(
        self,
        document_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> bytes:
        """Securely read stored document bytes after enforcing RBAC and storage-root confinement."""
        doc = self.get_document_by_id(document_id)
        if not doc:
            raise FileNotFoundError(f"Document #{document_id} not found.")
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(
                doc.property_id, user_id=acting_user_id, role=acting_role
            )
        return self.storage.read_file(doc.storage_path)

    def delete_document(
        self,
        document_id: int,
        user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> bool:
        """Delete document from disk and database, with RBAC and audit logging."""
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                return False
            if acting_role is not None or user_id is not None:
                AuthService.assert_property_access(
                    doc.property_id, user_id=user_id, role=acting_role, require_delete=True
                )

            fname = doc.original_filename
            storage_path = doc.storage_path
            prop_ref = doc.property.property_reference if doc.property else "N/A"

            session.delete(doc)
            session.flush()

            AuditService.log_action(
                action=AuditAction.DOCUMENT_DELETE,
                entity_type="DOCUMENT",
                entity_id=str(document_id),
                details=f"Deleted document '{fname}' from Property [{prop_ref}].",
                user_id=user_id,
                session=session,
            )

        # Remove physical file from disk
        self.storage.delete_file(storage_path)
        return True

    def verify_document_integrity(
        self,
        document_id: int,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Perform on-demand cryptographic verification of stored file."""
        doc = self.get_document_by_id(document_id)
        if not doc:
            return {
                "is_valid": False,
                "status": "NOT_FOUND",
                "message": f"Document with ID {document_id} was not found.",
            }

        full_path = self.storage.resolve_path(doc.storage_path)
        result = self.integrity.verify_file_integrity(
            file_path=full_path,
            expected_hash=doc.sha256_hash,
        )

        # Audit the verification action
        AuditService.log_action(
            action=AuditAction.INTEGRITY_VERIFY,
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            details=f"Integrity check for '{doc.original_filename}': Status={result.get('status')}",
            user_id=user_id,
        )

        return result

    def get_document_category_distribution(self) -> Dict[str, int]:
        """Count uploaded documents grouped by category."""
        counts = {cat: 0 for cat in DOCUMENT_CATEGORIES}
        with get_db_session() as session:
            docs = session.query(Document.document_category).all()
            for (cat,) in docs:
                if cat in counts:
                    counts[cat] += 1
                else:
                    counts[cat] = 1
        return counts

    def get_total_document_count(self) -> int:
        """Return total number of documents uploaded."""
        with get_db_session() as session:
            return session.query(Document).count()

    # =========================================================================
    # Phase 2 Extension Interfaces (Document Intelligence Engine)
    # =========================================================================
    def extract_document_text(self, document_id: int, force_ocr: bool = False, ocr_engine_name: Optional[str] = None) -> dict:
        """Extract bilingual text from document using DocumentIntelligenceService.
        Processes PDF digitally or falls back to OCR for scanned pages and images.
        """
        from app.services.document_intelligence import DocumentIntelligenceService
        return DocumentIntelligenceService.process_document(
            document_id=document_id,
            force_ocr=force_ocr,
            ocr_engine_name=ocr_engine_name,
        )

    def analyze_document_clauses(self, document_id: int) -> dict:
        """Placeholder for Phase 2: LLM & Agentic AI Due Diligence analysis.
        Will extract encumbrances, guideline values, survey boundaries, and title covenants.
        """
        raise NotImplementedError(
            "Agentic AI analysis will be implemented in Phase 2 as per project specifications."
        )
