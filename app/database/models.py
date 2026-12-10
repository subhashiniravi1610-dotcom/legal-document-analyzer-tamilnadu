"""SQLAlchemy ORM models for Tamil Nadu Property Document Analyzer.
Defines Users, Properties, Documents, and Audit_Logs tables.
"""

import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Float,
    BigInteger,
    DateTime,
    Boolean,
    ForeignKey,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utc_now() -> datetime.datetime:
    """Return timezone-naive UTC datetime for consistent database timestamps."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class User(Base):
    """User account model for authentication, access control and audit tracking."""

    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(40), default="Standard User", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    audit_logs = relationship("AuditLog", back_populates="user", cascade="all")

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class UserSession(Base):
    """Phase 12: Server-validated authenticated user sessions with strict expiration & revocation."""

    __tablename__ = "user_sessions"

    session_id = Column(Integer, primary_key=True, autoincrement=True)
    session_token_hash = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = Column(String(40), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    last_activity_at = Column(DateTime, default=utc_now, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "role": self.role,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_activity_at": self.last_activity_at.isoformat() if self.last_activity_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "is_active": self.is_active,
        }


class Property(Base):
    """Property Profile capturing revenue and registration details for Tamil Nadu properties."""

    __tablename__ = "properties"

    property_id = Column(Integer, primary_key=True, autoincrement=True)
    property_reference = Column(String(64), unique=True, nullable=False, index=True)
    property_name = Column(String(255), nullable=False)
    address = Column(Text, nullable=True)
    district = Column(String(100), nullable=False, index=True)
    taluk = Column(String(100), nullable=True)
    village = Column(String(100), nullable=True)
    survey_number = Column(String(100), nullable=False, index=True)
    subdivision_number = Column(String(100), nullable=True)
    patta_number = Column(String(100), nullable=True)
    extent = Column(Float, nullable=True)
    extent_unit = Column(String(50), nullable=True)
    property_type = Column(String(100), nullable=True)
    owner_name = Column(String(255), nullable=False, index=True)
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    remarks = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    documents = relationship(
        "Document",
        back_populates="property",
        cascade="all, delete-orphan",
        order_by="desc(Document.uploaded_at)",
    )
    extractions = relationship(
        "PropertyExtraction",
        back_populates="property",
        cascade="all, delete-orphan",
    )
    ownership_events = relationship(
        "OwnershipEvent",
        back_populates="property",
        cascade="all, delete-orphan",
    )
    ownership_relationships = relationship(
        "OwnershipRelationship",
        back_populates="property",
        cascade="all, delete-orphan",
    )
    ownership_analyses = relationship(
        "OwnershipAnalysis",
        back_populates="property",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_district_taluk_village", "district", "taluk", "village"),
        Index("idx_survey_subdivision", "survey_number", "subdivision_number"),
    )

    def to_dict(self) -> dict:
        return {
            "property_id": self.property_id,
            "property_reference": self.property_reference,
            "property_name": self.property_name,
            "address": self.address,
            "district": self.district,
            "taluk": self.taluk,
            "village": self.village,
            "survey_number": self.survey_number,
            "subdivision_number": self.subdivision_number,
            "patta_number": self.patta_number,
            "extent": self.extent,
            "extent_unit": self.extent_unit,
            "property_type": self.property_type,
            "owner_name": self.owner_name,
            "created_by_user_id": self.created_by_user_id,
            "remarks": self.remarks,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "document_count": len(self.documents) if self.documents else 0,
        }


class Document(Base):
    """Uploaded property document metadata, categorization, and integrity checksums."""

    __tablename__ = "documents"

    document_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), unique=True, nullable=False)
    document_category = Column(String(100), nullable=False, index=True)
    file_type = Column(String(20), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    storage_path = Column(String(500), nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    upload_status = Column(String(50), default="COMPLETED", nullable=False)
    uploaded_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    translated_pdf_path = Column(String(500), nullable=True)

    # Relationships
    property = relationship("Property", back_populates="documents")
    processing_records = relationship(
        "DocumentProcessing",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="desc(DocumentProcessing.started_at)",
    )
    extracted_pages = relationship(
        "ExtractedPage",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="ExtractedPage.page_number",
    )
    translations = relationship(
        "Translation",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    extractions = relationship(
        "PropertyExtraction",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    ownership_events = relationship(
        "OwnershipEvent",
        back_populates="document",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_doc_prop_category", "property_id", "document_category"),
    )

    def to_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "property_id": self.property_id,
            "original_filename": self.original_filename,
            "stored_filename": self.stored_filename,
            "document_category": self.document_category,
            "file_type": self.file_type,
            "file_size": self.file_size,
            "storage_path": self.storage_path,
            "sha256_hash": self.sha256_hash,
            "upload_status": self.upload_status,
            "uploaded_at": self.uploaded_at,
            "translated_pdf_path": self.translated_pdf_path,
            "property_reference": self.property.property_reference if self.property else "N/A",
            "property_name": self.property.property_name if self.property else "N/A",
        }


class AuditLog(Base):
    """Immutable record of system, property, and document operations."""

    __tablename__ = "audit_logs"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action = Column(String(100), nullable=False, index=True)
    entity_type = Column(String(100), nullable=False)
    entity_id = Column(String(100), nullable=True)
    timestamp = Column(DateTime, default=utc_now, nullable=False, index=True)
    details = Column(Text, nullable=True)

    # Relationships
    user = relationship("User", back_populates="audit_logs")

    def to_dict(self) -> dict:
        return {
            "log_id": self.log_id,
            "user_id": self.user_id,
            "action": self.action,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "timestamp": self.timestamp,
            "details": self.details,
            "user_name": self.user.name if self.user else "System",
        }


class DocumentProcessing(Base):
    """Overall document processing lifecycle, status, and page counts."""

    __tablename__ = "document_processing"

    processing_id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    processing_status = Column(String(50), default="PENDING", nullable=False)
    total_pages = Column(Integer, default=0, nullable=False)
    processed_pages = Column(Integer, default=0, nullable=False)
    failed_pages = Column(Integer, default=0, nullable=False)
    started_at = Column(DateTime, default=utc_now, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Relationships
    document = relationship("Document", back_populates="processing_records")

    def to_dict(self) -> dict:
        return {
            "processing_id": self.processing_id,
            "document_id": self.document_id,
            "processing_status": self.processing_status,
            "total_pages": self.total_pages,
            "processed_pages": self.processed_pages,
            "failed_pages": self.failed_pages,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "error_message": self.error_message,
        }


class ExtractedPage(Base):
    """Page-level extracted text, OCR metadata, and language detection."""

    __tablename__ = "extracted_pages"

    page_id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_number = Column(Integer, nullable=False, index=True)
    extracted_text = Column(Text, nullable=True)
    detected_language = Column(String(50), nullable=True)
    extraction_method = Column(String(50), nullable=False)
    ocr_engine = Column(String(100), nullable=True)
    confidence_score = Column(Float, nullable=True)
    extraction_status = Column(String(50), default="SUCCESS", nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # OCR Quality Control & Manual Review Fields
    reviewed_text = Column(Text, nullable=True)
    is_reviewed = Column(Boolean, default=False, nullable=False)
    reviewed_at = Column(DateTime, nullable=True)
    review_notes = Column(Text, nullable=True)

    # Translation Fields
    translated_text = Column(Text, nullable=True)
    translation_source = Column(String(50), nullable=True)  # "MANUALLY_REVIEWED_TEXT" or "RAW_OCR_TEXT"
    translation_status = Column(String(50), nullable=True)  # "COMPLETED", "WARNING_LOW_CONFIDENCE", "FAILED"
    translation_warning = Column(Text, nullable=True)
    translation_engine = Column(String(100), nullable=True)
    translated_at = Column(DateTime, nullable=True)

    # Relationships
    document = relationship("Document", back_populates="extracted_pages")
    translations = relationship(
        "Translation",
        back_populates="page",
        cascade="all, delete-orphan",
    )
    extractions = relationship(
        "PropertyExtraction",
        back_populates="page",
    )

    __table_args__ = (
        UniqueConstraint("document_id", "page_number", name="uq_doc_page_number"),
    )

    def to_dict(self) -> dict:
        return {
            "page_id": self.page_id,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "extracted_text": self.extracted_text,
            "detected_language": self.detected_language,
            "extraction_method": self.extraction_method,
            "ocr_engine": self.ocr_engine,
            "confidence_score": self.confidence_score,
            "extraction_status": self.extraction_status,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "reviewed_text": self.reviewed_text,
            "is_reviewed": bool(self.is_reviewed),
            "reviewed_at": self.reviewed_at,
            "review_notes": self.review_notes,
            "translated_text": self.translated_text,
            "translation_source": self.translation_source,
            "translation_status": self.translation_status,
            "translation_warning": self.translation_warning,
            "translation_engine": self.translation_engine,
            "translated_at": self.translated_at,
        }


class Translation(Base):
    """Page-level translation record with source provenance, provider metadata, and QC status."""

    __tablename__ = "translations"

    translation_id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_id = Column(
        Integer,
        ForeignKey("extracted_pages.page_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_language = Column(String(50), nullable=False)
    target_language = Column(String(50), default="English", nullable=False)
    original_extracted_text = Column(Text, nullable=False)
    translated_text = Column(Text, nullable=True)
    translation_status = Column(String(50), default="PENDING", nullable=False)  # COMPLETED, NOT_REQUIRED, FAILED, WARNING_LOW_CONFIDENCE
    translation_provider = Column(String(100), nullable=True)
    translation_model = Column(String(100), nullable=True)
    confidence_or_review_status = Column(String(50), nullable=True)
    requires_manual_review = Column(Boolean, default=False, nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    document = relationship("Document", back_populates="translations")
    page = relationship("ExtractedPage", back_populates="translations")

    __table_args__ = (
        UniqueConstraint("document_id", "page_id", name="uq_translation_doc_page"),
        Index("idx_trans_doc_status", "document_id", "translation_status"),
    )

    def to_dict(self) -> dict:
        trans_source = "MANUALLY_REVIEWED_TEXT" if self.confidence_or_review_status == "MANUALLY_REVIEWED" else "RAW_OCR_TEXT"
        warning = None
        try:
            if hasattr(self, "page") and self.page is not None:
                warning = getattr(self.page, "translation_warning", None)
        except Exception:
            warning = None

        return {
            "translation_id": self.translation_id,
            "document_id": self.document_id,
            "page_id": self.page_id,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "original_extracted_text": self.original_extracted_text,
            "translated_text": self.translated_text,
            "translation_status": self.translation_status,
            "translation_provider": self.translation_provider,
            "translation_model": self.translation_model,
            "confidence_or_review_status": self.confidence_or_review_status,
            "translation_source": trans_source,
            "translation_warning": warning,
            "requires_manual_review": bool(self.requires_manual_review),
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PropertyExtraction(Base):
    """Extracted property metadata field with source traceability, Tamil/English values,
    discrepancy detection, and legal verification workflow.
    """

    __tablename__ = "property_extractions"

    extraction_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_id = Column(
        Integer,
        ForeignKey("extracted_pages.page_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    page_number = Column(Integer, nullable=True)

    field_name = Column(String(100), nullable=False, index=True)
    field_label = Column(String(200), nullable=False)
    field_category = Column(
        String(100), nullable=False, default="GENERAL"
    )  # ADMINISTRATIVE, PARTIES, PROPERTY_SCHEDULE, BOUNDARIES, MEASUREMENTS, FINANCIAL, REGISTRATION, REFERENCE
    original_value = Column(Text, nullable=True)  # Tamil or source raw value
    english_value = Column(Text, nullable=True)   # Translated / standardized English value
    extracted_value = Column(Text, nullable=True) # Current effective value (used in reports/exports)
    source_text = Column(Text, nullable=True)     # Evidence snippet / supporting excerpt
    extraction_method = Column(
        String(50), default="HYBRID"
    )  # DETERMINISTIC_RULE, LLM_STRUCTURED, HYBRID, MANUAL
    confidence_score = Column(Float, default=1.0)
    review_status = Column(
        String(50), default="AI_EXTRACTED", index=True
    )  # AI_EXTRACTED, MANUALLY_CORRECTED, MANUALLY_VERIFIED, UNCERTAIN, NOT_AVAILABLE
    discrepancy_flag = Column(Boolean, default=False, nullable=False)
    discrepancy_details = Column(Text, nullable=True)
    manual_notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    property = relationship("Property", back_populates="extractions")
    document = relationship("Document", back_populates="extractions")
    page = relationship("ExtractedPage", back_populates="extractions")

    __table_args__ = (
        UniqueConstraint("document_id", "field_name", "page_number", name="uq_doc_field_page_extraction"),
        Index("idx_extraction_doc_cat", "document_id", "field_category"),
        Index("idx_extraction_review_status", "document_id", "review_status"),
    )

    def to_dict(self) -> dict:
        doc_filename = self.document.original_filename if (hasattr(self, "document") and self.document) else "N/A"
        return {
            "extraction_id": self.extraction_id,
            "property_id": self.property_id,
            "document_id": self.document_id,
            "document_name": doc_filename,
            "page_id": self.page_id,
            "page_number": self.page_number,
            "field_name": self.field_name,
            "field_label": self.field_label,
            "field_category": self.field_category,
            "original_value": self.original_value,
            "english_value": self.english_value,
            "extracted_value": self.extracted_value,
            "source_text": self.source_text,
            "extraction_method": self.extraction_method,
            "confidence_score": self.confidence_score,
            "review_status": self.review_status,
            "discrepancy_flag": bool(self.discrepancy_flag),
            "discrepancy_details": self.discrepancy_details,
            "manual_notes": self.manual_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class OwnershipEvent(Base):
    """Phase 6: Extracted ownership-related transaction or supporting legal/revenue event."""

    __tablename__ = "ownership_events"

    event_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_type = Column(String(100), nullable=False, index=True)
    is_ownership_transfer = Column(Boolean, default=True, nullable=False)
    transaction_date = Column(String(50), nullable=True, index=True)  # Normalized YYYY-MM-DD when parseable
    execution_date = Column(String(50), nullable=True)
    registration_date = Column(String(50), nullable=True)
    registration_number = Column(String(100), nullable=True, index=True)
    registration_year = Column(Integer, nullable=True)
    registration_office = Column(String(200), nullable=True)

    transferor_details = Column(Text, nullable=True)  # JSON list or formatted string
    transferee_details = Column(Text, nullable=True)  # JSON list or formatted string
    other_parties = Column(Text, nullable=True)

    survey_number = Column(String(100), nullable=True)
    subdivision_number = Column(String(100), nullable=True)
    village = Column(String(150), nullable=True)
    extent = Column(String(150), nullable=True)
    extent_unit = Column(String(100), nullable=True)
    parent_document_reference = Column(Text, nullable=True)

    source_page = Column(Integer, nullable=True)
    supporting_text = Column(Text, nullable=True)
    verification_status = Column(
        String(50), default="AI_EXTRACTED", nullable=False, index=True
    )  # AI_EXTRACTED, VERIFIED_AGAINST_DOCUMENT, MANUALLY_CORRECTED, FLAGGED_UNRESOLVED
    human_notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    property = relationship("Property", back_populates="ownership_events")
    document = relationship("Document", back_populates="ownership_events")
    relationships = relationship(
        "OwnershipRelationship",
        back_populates="event",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        doc_filename = self.document.original_filename if (hasattr(self, "document") and self.document) else "N/A"
        return {
            "event_id": self.event_id,
            "property_id": self.property_id,
            "document_id": self.document_id,
            "document_name": doc_filename,
            "transaction_type": self.transaction_type,
            "is_ownership_transfer": bool(self.is_ownership_transfer),
            "transaction_date": self.transaction_date,
            "execution_date": self.execution_date,
            "registration_date": self.registration_date,
            "registration_number": self.registration_number,
            "registration_year": self.registration_year,
            "registration_office": self.registration_office,
            "transferor_details": self.transferor_details,
            "transferee_details": self.transferee_details,
            "other_parties": self.other_parties,
            "survey_number": self.survey_number,
            "subdivision_number": self.subdivision_number,
            "village": self.village,
            "extent": self.extent,
            "extent_unit": self.extent_unit,
            "parent_document_reference": self.parent_document_reference,
            "source_page": self.source_page,
            "supporting_text": self.supporting_text,
            "verification_status": self.verification_status,
            "human_notes": self.human_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class OwnershipRelationship(Base):
    """Phase 6: Graph-ready party-to-event ownership relationship record."""

    __tablename__ = "ownership_relationships"

    relationship_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id = Column(
        Integer,
        ForeignKey("ownership_events.event_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    person_reference = Column(String(255), nullable=False, index=True)
    relationship_type = Column(String(100), nullable=False, index=True)
    supporting_document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
    )
    share_details = Column(String(150), default="Not Specified", nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    property = relationship("Property", back_populates="ownership_relationships")
    event = relationship("OwnershipEvent", back_populates="relationships")

    def to_dict(self) -> dict:
        return {
            "relationship_id": self.relationship_id,
            "property_id": self.property_id,
            "event_id": self.event_id,
            "person_reference": self.person_reference,
            "relationship_type": self.relationship_type,
            "supporting_document_id": self.supporting_document_id,
            "share_details": self.share_details,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class OwnershipAnalysis(Base):
    """Phase 6: Persisted Ownership Chain Analysis findings, missing links, and human review state."""

    __tablename__ = "ownership_analyses"

    analysis_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_status = Column(
        String(50), default="COMPLETED", nullable=False
    )  # COMPLETED, COMPLETED_WITH_GAPS, NEEDS_HUMAN_REVIEW, FAILED
    findings = Column(Text, nullable=True)  # JSON structured observations & safeguards
    missing_links = Column(Text, nullable=True)  # JSON list of missing parent docs & unexplained gaps
    conflicts = Column(Text, nullable=True)  # JSON list of overlapping/conflicting transactions & variations
    evidence_references = Column(Text, nullable=True)  # JSON list of source doc & page evidence
    graph_data = Column(Text, nullable=True)  # JSON serialized NetworkX nodes & edges
    human_review_status = Column(
        String(50), default="PENDING_REVIEW", nullable=False
    )  # PENDING_REVIEW, REVIEWED_AGAINST_DOCUMENTS, FLAGGED_FOR_COUNSEL
    human_review_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    property = relationship("Property", back_populates="ownership_analyses")

    def to_dict(self) -> dict:
        return {
            "analysis_id": self.analysis_id,
            "property_id": self.property_id,
            "analysis_status": self.analysis_status,
            "findings": self.findings,
            "missing_links": self.missing_links,
            "conflicts": self.conflicts,
            "evidence_references": self.evidence_references,
            "graph_data": self.graph_data,
            "human_review_status": self.human_review_status,
            "human_review_notes": self.human_review_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class LegalSource(Base):
    """Phase 7: Authoritative Legal Source Registry entry (Acts, Rules, GOs, Gazettes)."""

    __tablename__ = "legal_sources"

    source_id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(300), nullable=False)
    act_name = Column(String(255), nullable=False, index=True)
    jurisdiction = Column(String(100), nullable=False, index=True)  # Central, Tamil Nadu
    category = Column(String(100), default="Act", nullable=False)  # Act, Rules, Government Order, Gazette Notification
    source_url = Column(String(500), nullable=True)
    official_publisher = Column(String(200), nullable=True)  # India Code, TN Govt Gazette, TNREGINET, etc.

    publication_date = Column(String(50), nullable=True)
    commencement_date = Column(String(50), nullable=True)
    effective_from = Column(String(50), nullable=True, index=True)
    effective_to = Column(String(50), nullable=True, index=True)
    amendment_history = Column(Text, nullable=True)

    legal_status = Column(
        String(50), default="ENACTED_OPERATIVE", nullable=False, index=True
    )  # ENACTED_OPERATIVE, AMENDED, REPEALED, SUPERSEDED, DRAFT_NOT_OPERATIVE
    verification_status = Column(
        String(50), default="AWAITING_VERIFICATION", nullable=False, index=True
    )  # VERIFIED_OFFICIAL, AWAITING_VERIFICATION, FLAGGED_OUTDATED, UNOFFICIAL_REJECTED
    document_version = Column(String(50), default="1.0", nullable=True)
    file_path = Column(String(500), nullable=True)
    sha256_hash = Column(String(64), nullable=True)
    ingestion_status = Column(
        String(50), default="PENDING", nullable=False
    )  # PENDING, INDEXED, FAILED

    last_verified_at = Column(DateTime, nullable=True)
    reviewer_name = Column(String(200), nullable=True)
    review_comments = Column(Text, nullable=True)
    verification_history = Column(Text, nullable=True)  # JSON list of review audit entries
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    chunks = relationship(
        "LegalChunk",
        back_populates="source",
        cascade="all, delete-orphan",
    )
    amendments = relationship(
        "LegalAmendment",
        back_populates="source",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "act_name": self.act_name,
            "jurisdiction": self.jurisdiction,
            "category": self.category,
            "source_url": self.source_url,
            "official_publisher": self.official_publisher,
            "publication_date": self.publication_date,
            "commencement_date": self.commencement_date,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "amendment_history": self.amendment_history,
            "legal_status": self.legal_status,
            "verification_status": self.verification_status,
            "document_version": self.document_version,
            "file_path": self.file_path,
            "sha256_hash": self.sha256_hash,
            "ingestion_status": self.ingestion_status,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
            "reviewer_name": self.reviewer_name,
            "review_comments": self.review_comments,
            "verification_history": self.verification_history,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class LegalChunk(Base):
    """Phase 7: Hierarchical legal provision chunk with full statutory metadata."""

    __tablename__ = "legal_chunks"

    chunk_id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(
        Integer,
        ForeignKey("legal_sources.source_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    act_name = Column(String(255), nullable=True, index=True)
    chapter = Column(String(200), nullable=True)
    section_number = Column(String(100), nullable=True, index=True)
    rule_number = Column(String(100), nullable=True, index=True)
    subsection = Column(String(100), nullable=True)
    clause = Column(String(100), nullable=True)
    proviso = Column(String(100), nullable=True)
    explanation = Column(String(100), nullable=True)
    schedule = Column(String(100), nullable=True)
    hierarchy_path = Column(String(500), nullable=True)

    page_number = Column(Integer, default=None, nullable=True)
    extracted_text = Column(Text, nullable=False)
    language = Column(String(50), default="English", nullable=False)
    effective_from = Column(String(50), nullable=True, index=True)
    effective_to = Column(String(50), nullable=True, index=True)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    source = relationship("LegalSource", back_populates="chunks")

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "source_id": self.source_id,
            "act_name": self.act_name,
            "chapter": self.chapter,
            "section_number": self.section_number,
            "rule_number": self.rule_number,
            "subsection": self.subsection,
            "clause": self.clause,
            "proviso": self.proviso,
            "explanation": self.explanation,
            "schedule": self.schedule,
            "hierarchy_path": self.hierarchy_path,
            "page_number": self.page_number,
            "extracted_text": self.extracted_text,
            "language": self.language,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "metadata_json": self.metadata_json,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class LegalAmendment(Base):
    """Phase 7: Statutory amendment & commencement tracking for historical legal applicability."""

    __tablename__ = "legal_amendments"

    amendment_id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(
        Integer,
        ForeignKey("legal_sources.source_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amendment_reference = Column(String(255), nullable=False)
    publication_date = Column(String(50), nullable=True)
    commencement_date = Column(String(50), nullable=True, index=True)
    affected_sections = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    official_url = Column(String(500), nullable=True)
    legal_status = Column(String(50), default="ENACTED_OPERATIVE", nullable=False)
    verification_status = Column(String(50), default="AWAITING_VERIFICATION", nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relationships
    source = relationship("LegalSource", back_populates="amendments")

    def to_dict(self) -> dict:
        return {
            "amendment_id": self.amendment_id,
            "source_id": self.source_id,
            "amendment_reference": self.amendment_reference,
            "publication_date": self.publication_date,
            "commencement_date": self.commencement_date,
            "affected_sections": self.affected_sections,
            "description": self.description,
            "official_url": self.official_url,
            "legal_status": self.legal_status,
            "verification_status": self.verification_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class LegalResearchHistory(Base):
    """Phase 7: Persisted RAG research queries, retrieved citations, and human review status."""

    __tablename__ = "legal_research_history"

    research_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    question = Column(Text, nullable=False)
    transaction_date_filter = Column(String(50), nullable=True)
    jurisdiction_filter = Column(String(100), nullable=True)
    retrieved_sources = Column(Text, nullable=True)  # JSON list
    response = Column(Text, nullable=False)
    citation_references = Column(Text, nullable=True)  # JSON list
    review_status = Column(
        String(50), default="AI_GENERATED_PENDING_REVIEW", nullable=False
    )  # AI_GENERATED_PENDING_REVIEW, REVIEWED_BY_COUNSEL, INSUFFICIENT_EVIDENCE, FLAGGED_INACCURATE
    reviewer_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    def to_dict(self) -> dict:
        return {
            "research_id": self.research_id,
            "property_id": self.property_id,
            "question": self.question,
            "transaction_date_filter": self.transaction_date_filter,
            "jurisdiction_filter": self.jurisdiction_filter,
            "retrieved_sources": self.retrieved_sources,
            "response": self.response,
            "citation_references": self.citation_references,
            "review_status": self.review_status,
            "reviewer_notes": self.reviewer_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
class DocumentOfficialVerification(Base):
    """Records independent official verification attempts for uploaded property documents."""

    __tablename__ = "document_official_verifications"

    verification_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    official_source_name = Column(String(200), nullable=False)
    official_reference_number = Column(String(200), nullable=True)
    verification_status = Column(
        String(50), default="OFFICIAL VERIFICATION PENDING", nullable=False, index=True
    )
    verified_by = Column(String(200), nullable=True)
    verification_notes = Column(Text, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    def to_dict(self) -> dict:
        return {
            "verification_id": self.verification_id,
            "property_id": self.property_id,
            "document_id": self.document_id,
            "official_source_name": self.official_source_name,
            "official_reference_number": self.official_reference_number,
            "verification_status": self.verification_status,
            "verified_by": self.verified_by,
            "verification_notes": self.verification_notes,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PropertyAssessment(Base):
    """Property Legal Validity & Document Authenticity Assessment Report & Human Review record."""

    __tablename__ = "property_assessments"

    assessment_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    primary_category = Column(String(100), nullable=False)
    assessment_categories = Column(Text, nullable=False)
    registration_verification_status = Column(String(100), nullable=False)
    document_inventory_json = Column(Text, nullable=True)
    authenticity_results_json = Column(Text, nullable=True)
    consistency_results_json = Column(Text, nullable=True)
    findings_json = Column(Text, nullable=True)
    missing_documents_json = Column(Text, nullable=True)
    report_json = Column(Text, nullable=True)
    report_markdown = Column(Text, nullable=True)
    legal_safeguards_json = Column(Text, nullable=True)
    human_review_status = Column(
        String(50), default="AI_ASSESSMENT_PENDING_COUNSEL_REVIEW", nullable=False
    )
    reviewer_name = Column(String(200), nullable=True)
    review_comments = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    def to_dict(self) -> dict:
        return {
            "assessment_id": self.assessment_id,
            "property_id": self.property_id,
            "primary_category": self.primary_category,
            "assessment_categories": self.assessment_categories,
            "registration_verification_status": self.registration_verification_status,
            "document_inventory_json": self.document_inventory_json,
            "authenticity_results_json": self.authenticity_results_json,
            "consistency_results_json": self.consistency_results_json,
            "findings_json": self.findings_json,
            "missing_documents_json": self.missing_documents_json,
            "report_json": self.report_json,
            "report_markdown": self.report_markdown,
            "legal_safeguards_json": self.legal_safeguards_json,
            "human_review_status": self.human_review_status,
            "reviewer_name": self.reviewer_name,
            "review_comments": self.review_comments,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
class GovernmentVerification(Base):
    """Phase 8: Government Record Verification session/result with full audit & review state."""

    __tablename__ = "government_verifications"

    verification_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    official_document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="SET NULL"),
        nullable=True,
    )
    record_type = Column(String(100), nullable=False, index=True)
    source_name = Column(String(250), nullable=False)
    source_url = Column(String(500), nullable=True)
    verification_method = Column(String(100), nullable=False)
    verification_status = Column(
        String(80), default="VERIFICATION_PENDING", nullable=False, index=True
    )
    verification_date = Column(DateTime, default=utc_now, nullable=False)
    search_period_start = Column(String(50), nullable=True)
    search_period_end = Column(String(50), nullable=True)
    official_record_reference = Column(String(250), nullable=True)
    retrieved_data_json = Column(Text, nullable=True)
    findings = Column(Text, nullable=True)
    limitations = Column(Text, nullable=True)
    human_review_status = Column(
        String(60), default="HUMAN_REVIEW_REQUIRED", nullable=False, index=True
    )
    reviewer_name = Column(String(200), nullable=True)
    reviewer_comments = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    agent_trace_json = Column(Text, nullable=True)
    report_markdown = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    evidence_items = relationship(
        "GovernmentVerificationEvidence",
        back_populates="verification",
        cascade="all, delete-orphan",
        order_by="GovernmentVerificationEvidence.evidence_id.asc()",
    )

    def to_dict(self) -> dict:
        return {
            "verification_id": self.verification_id,
            "property_id": self.property_id,
            "document_id": self.document_id,
            "official_document_id": self.official_document_id,
            "record_type": self.record_type,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "verification_method": self.verification_method,
            "verification_status": self.verification_status,
            "verification_date": self.verification_date.isoformat() if self.verification_date else None,
            "search_period_start": self.search_period_start,
            "search_period_end": self.search_period_end,
            "official_record_reference": self.official_record_reference,
            "retrieved_data_json": self.retrieved_data_json,
            "findings": self.findings,
            "limitations": self.limitations,
            "human_review_status": self.human_review_status,
            "reviewer_name": self.reviewer_name,
            "reviewer_comments": self.reviewer_comments,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "agent_trace_json": self.agent_trace_json,
            "report_markdown": self.report_markdown,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class GovernmentVerificationEvidence(Base):
    """Phase 8: Field-level comparison evidence linking original documents to government records."""

    __tablename__ = "government_verification_evidence"

    evidence_id = Column(Integer, primary_key=True, autoincrement=True)
    verification_id = Column(
        Integer,
        ForeignKey("government_verifications.verification_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    page_number = Column(Integer, nullable=True)
    field_name = Column(String(120), nullable=True)
    document_value = Column(Text, nullable=True)
    government_record_value = Column(Text, nullable=True)
    comparison_result = Column(String(80), nullable=True)
    evidence_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    verification = relationship("GovernmentVerification", back_populates="evidence_items")

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "verification_id": self.verification_id,
            "source_document_id": self.source_document_id,
            "page_number": self.page_number,
            "field_name": self.field_name,
            "document_value": self.document_value,
            "government_record_value": self.government_record_value,
            "comparison_result": self.comparison_result,
            "evidence_text": self.evidence_text,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
class PropertyRiskAssessment(Base):
    """Phase 9: Integrated Property Legal Risk Assessment & Fraud Detection summary."""

    __tablename__ = "property_risk_assessments"

    risk_assessment_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    overall_risk_category = Column(String(100), nullable=False, index=True)
    risk_score = Column(Float, default=0.0, nullable=False)
    confidence_level = Column(String(50), default="MODERATE", nullable=False)
    scoring_methodology_json = Column(Text, nullable=True)
    seller_ownership_assessment_json = Column(Text, nullable=True)
    legal_research_findings_json = Column(Text, nullable=True)
    gov_verification_summary_json = Column(Text, nullable=True)
    missing_documents_json = Column(Text, nullable=True)
    report_json = Column(Text, nullable=True)
    report_markdown = Column(Text, nullable=True)
    report_pdf_path = Column(String(500), nullable=True)
    human_review_status = Column(
        String(60), default="PENDING_COUNSEL_REVIEW", nullable=False, index=True
    )
    assessment_date = Column(DateTime, default=utc_now, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    risk_findings = relationship(
        "PropertyRiskFinding",
        back_populates="risk_assessment",
        cascade="all, delete-orphan",
        order_by="PropertyRiskFinding.finding_id.asc()",
    )
    review_history = relationship(
        "RiskReviewHistory",
        back_populates="risk_assessment",
        cascade="all, delete-orphan",
        order_by="RiskReviewHistory.review_id.asc()",
    )

    def to_dict(self) -> dict:
        return {
            "risk_assessment_id": self.risk_assessment_id,
            "property_id": self.property_id,
            "overall_risk_category": self.overall_risk_category,
            "risk_score": self.risk_score,
            "confidence_level": self.confidence_level,
            "scoring_methodology_json": self.scoring_methodology_json,
            "seller_ownership_assessment_json": self.seller_ownership_assessment_json,
            "legal_research_findings_json": self.legal_research_findings_json,
            "gov_verification_summary_json": self.gov_verification_summary_json,
            "missing_documents_json": self.missing_documents_json,
            "report_json": self.report_json,
            "report_markdown": self.report_markdown,
            "report_pdf_path": self.report_pdf_path,
            "human_review_status": self.human_review_status,
            "assessment_date": self.assessment_date.isoformat() if self.assessment_date else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PropertyRiskFinding(Base):
    """Phase 9: Evidence-backed risk / fraud-indicator finding with transparent factor weight."""

    __tablename__ = "property_risk_findings"

    finding_id = Column(Integer, primary_key=True, autoincrement=True)
    risk_assessment_id = Column(
        Integer,
        ForeignKey("property_risk_assessments.risk_assessment_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    risk_category = Column(String(100), nullable=False, index=True)
    factor_key = Column(String(100), nullable=False, index=True)
    weight_applied = Column(Float, default=0.0, nullable=False)
    risk_description = Column(Text, nullable=False)
    supporting_evidence = Column(Text, nullable=True)
    document_name = Column(String(255), nullable=True)
    page_number = Column(String(50), nullable=True)
    related_record = Column(String(300), nullable=True)
    applicable_legal_provision = Column(Text, nullable=True)
    reason_for_concern = Column(Text, nullable=True)
    potential_implications = Column(Text, nullable=True)
    recommended_action = Column(Text, nullable=True)
    is_fraud_authenticity_indicator = Column(Boolean, default=False, nullable=False)
    human_review_status = Column(
        String(60), default="AI_OBSERVATION_PENDING_REVIEW", nullable=False, index=True
    )
    reviewer_comments = Column(Text, nullable=True)
    corrected_value = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    risk_assessment = relationship("PropertyRiskAssessment", back_populates="risk_findings")
    evidences = relationship(
        "RiskEvidence",
        back_populates="finding",
        cascade="all, delete-orphan",
        order_by="RiskEvidence.evidence_id.asc()",
    )

    def to_dict(self) -> dict:
        return {
            "finding_id": self.finding_id,
            "risk_assessment_id": self.risk_assessment_id,
            "property_id": self.property_id,
            "risk_category": self.risk_category,
            "factor_key": self.factor_key,
            "weight_applied": self.weight_applied,
            "risk_description": self.risk_description,
            "supporting_evidence": self.supporting_evidence,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "related_record": self.related_record,
            "applicable_legal_provision": self.applicable_legal_provision,
            "reason_for_concern": self.reason_for_concern,
            "potential_implications": self.potential_implications,
            "recommended_action": self.recommended_action,
            "is_fraud_authenticity_indicator": self.is_fraud_authenticity_indicator,
            "human_review_status": self.human_review_status,
            "reviewer_comments": self.reviewer_comments,
            "corrected_value": self.corrected_value,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class RiskEvidence(Base):
    """Phase 9: Provenance-linked source evidence from Phases 4-8 or Human Counsel Review."""

    __tablename__ = "risk_evidences"

    evidence_id = Column(Integer, primary_key=True, autoincrement=True)
    finding_id = Column(
        Integer,
        ForeignKey("property_risk_findings.finding_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_phase = Column(String(60), nullable=False)
    document_id = Column(
        Integer,
        ForeignKey("documents.document_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    document_name = Column(String(255), nullable=True)
    page_number = Column(Integer, nullable=True)
    evidence_excerpt = Column(Text, nullable=True)
    source_reference = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    finding = relationship("PropertyRiskFinding", back_populates="evidences")

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "finding_id": self.finding_id,
            "source_phase": self.source_phase,
            "document_id": self.document_id,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "evidence_excerpt": self.evidence_excerpt,
            "source_reference": self.source_reference,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RiskReviewHistory(Base):
    """Phase 9: Immutable audit trail of human counsel decisions, evidence additions, and corrections."""

    __tablename__ = "risk_review_history"

    review_id = Column(Integer, primary_key=True, autoincrement=True)
    risk_assessment_id = Column(
        Integer,
        ForeignKey("property_risk_assessments.risk_assessment_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    finding_id = Column(
        Integer,
        ForeignKey("property_risk_findings.finding_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewer_name = Column(String(200), nullable=False)
    decision = Column(String(80), nullable=False)
    previous_status = Column(String(80), nullable=True)
    new_status = Column(String(80), nullable=True)
    comments = Column(Text, nullable=True)
    added_evidence_text = Column(Text, nullable=True)
    corrected_data_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    risk_assessment = relationship("PropertyRiskAssessment", back_populates="review_history")

    def to_dict(self) -> dict:
        return {
            "review_id": self.review_id,
            "risk_assessment_id": self.risk_assessment_id,
            "finding_id": self.finding_id,
            "reviewer_name": self.reviewer_name,
            "decision": self.decision,
            "previous_status": self.previous_status,
            "new_status": self.new_status,
            "comments": self.comments,
            "added_evidence_text": self.added_evidence_text,
            "corrected_data_json": self.corrected_data_json,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
class DueDiligenceReport(Base):
    """Phase 10: Consolidated Final Property Due-Diligence Report with versioned history & exports."""

    __tablename__ = "due_diligence_reports"

    report_id = Column(Integer, primary_key=True, autoincrement=True)
    property_id = Column(
        Integer,
        ForeignKey("properties.property_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    report_reference = Column(String(80), nullable=False, index=True)
    report_version = Column(Integer, default=1, nullable=False)
    selected_document_ids = Column(Text, nullable=True)  # JSON list
    completeness_percentage = Column(Float, default=0.0, nullable=False)
    module_status_json = Column(Text, nullable=True)
    assessment_status = Column(String(100), nullable=False)
    overall_risk_category = Column(String(100), nullable=False)
    report_json = Column(Text, nullable=False)
    pdf_path = Column(String(500), nullable=True)
    docx_path = Column(String(500), nullable=True)
    assessment_date = Column(DateTime, default=utc_now, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    def to_dict(self) -> dict:
        return {
            "report_id": self.report_id,
            "property_id": self.property_id,
            "report_reference": self.report_reference,
            "report_version": self.report_version,
            "selected_document_ids": self.selected_document_ids,
            "completeness_percentage": self.completeness_percentage,
            "module_status_json": self.module_status_json,
            "assessment_status": self.assessment_status,
            "overall_risk_category": self.overall_risk_category,
            "report_json": self.report_json,
            "pdf_path": self.pdf_path,
            "docx_path": self.docx_path,
            "assessment_date": self.assessment_date.isoformat() if self.assessment_date else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
