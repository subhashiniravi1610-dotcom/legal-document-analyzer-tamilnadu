"""Property Profile service for Tamil Nadu properties.
Implements CRUD operations, business logic, search filters, and audit trail generation.
"""

from typing import Optional, List, Dict, Any
from sqlalchemy import or_
from sqlalchemy.orm import selectinload
from app.config import logger
from app.database.connection import get_db_session
from app.database.models import Property, Document
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.file_storage import FileStorageService
from app.utils.constants import AuditAction
from app.utils.helpers import generate_property_reference
from app.utils.validators import validate_property_data


class PropertyService:
    """Business logic and database operations for property profiles."""

    @staticmethod
    def create_property(data: Dict[str, Any], user_id: Optional[int] = None) -> Property:
        """Create a new Property Profile with an auto-generated reference number."""
        is_valid, errors = validate_property_data(data)
        if not is_valid:
            raise ValueError(f"Property validation failed: {'; '.join(errors)}")

        district = data.get("district", "TN")
        prop_ref = data.get("property_reference") or generate_property_reference(district)

        # Parse numeric extent
        extent_val = None
        if data.get("extent") is not None and str(data.get("extent")).strip() != "":
            try:
                extent_val = float(data.get("extent"))
            except (ValueError, TypeError):
                extent_val = None

        with get_db_session() as session:
            # Check unique reference collision
            existing = session.query(Property).filter_by(property_reference=prop_ref).first()
            if existing:
                prop_ref = generate_property_reference(district)

            new_property = Property(
                property_reference=prop_ref,
                property_name=str(data.get("property_name", "")).strip(),
                address=str(data.get("address", "")).strip() or None,
                district=str(data.get("district", "")).strip(),
                taluk=str(data.get("taluk", "")).strip() or None,
                village=str(data.get("village", "")).strip() or None,
                survey_number=str(data.get("survey_number", "")).strip(),
                subdivision_number=str(data.get("subdivision_number", "")).strip() or None,
                patta_number=str(data.get("patta_number", "")).strip() or None,
                extent=extent_val,
                extent_unit=str(data.get("extent_unit", "")).strip() or None,
                property_type=str(data.get("property_type", "")).strip() or None,
                owner_name=str(data.get("owner_name", "")).strip(),
                created_by_user_id=user_id,
                remarks=str(data.get("remarks", "")).strip() or None,
            )

            session.add(new_property)
            session.flush()

            # Record Audit Log
            AuditService.log_action(
                action=AuditAction.PROPERTY_CREATE,
                entity_type="PROPERTY",
                entity_id=str(new_property.property_id),
                details=f"Created property '{new_property.property_name}' ({new_property.property_reference}) in {new_property.district}",
                user_id=user_id,
                session=session,
            )

            session.refresh(new_property)
            # Access attributes before closing session to avoid detached instance issues
            prop_id = new_property.property_id

        # Return fetched entity
        return PropertyService.get_property_by_id(prop_id)

    @staticmethod
    def get_property_by_id(
        property_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> Optional[Property]:
        """Fetch single property profile by primary key with optional RBAC check."""
        with get_db_session() as session:
            prop = (
                session.query(Property)
                .options(selectinload(Property.documents))
                .filter_by(property_id=property_id)
                .first()
            )
            if prop:
                if (acting_role is not None or acting_user_id is not None) and not AuthService.can_access_property(
                    prop, user_id=acting_user_id, role=acting_role
                ):
                    AuditService.log_action(
                        action=AuditAction.ACCESS_DENIED,
                        entity_type="PROPERTY",
                        entity_id=str(property_id),
                        user_id=acting_user_id,
                        details=f"Unauthorized property read blocked for Role '{acting_role}'.",
                    )
                    raise PermissionError(f"Access denied to Property #{property_id}.")
                for doc in prop.documents:
                    doc.property = prop
                session.expunge_all()
            return prop

    @staticmethod
    def get_property_by_reference(reference: str) -> Optional[Property]:
        """Fetch property profile by its unique reference ID."""
        with get_db_session() as session:
            prop = (
                session.query(Property)
                .options(selectinload(Property.documents))
                .filter_by(property_reference=reference.strip())
                .first()
            )
            if prop:
                for doc in prop.documents:
                    doc.property = prop
                session.expunge_all()
            return prop

    @staticmethod
    def get_all_properties(
        search: Optional[str] = None,
        district: Optional[str] = None,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> List[Property]:
        """Fetch all properties permitted for the caller's role with optional filters."""
        with get_db_session() as session:
            query = session.query(Property).options(selectinload(Property.documents))

            if district and district.strip() and district != "All":
                query = query.filter(Property.district == district.strip())

            if search and search.strip():
                term = f"%{search.strip()}%"
                query = query.filter(
                    or_(
                        Property.property_name.ilike(term),
                        Property.property_reference.ilike(term),
                        Property.survey_number.ilike(term),
                        Property.owner_name.ilike(term),
                        Property.village.ilike(term),
                        Property.taluk.ilike(term),
                        Property.patta_number.ilike(term),
                    )
                )

            properties = query.order_by(Property.created_at.desc()).all()
            if acting_role is not None or acting_user_id is not None:
                properties = [
                    p for p in properties
                    if AuthService.can_access_property(p, user_id=acting_user_id, role=acting_role)
                ]
            for prop in properties:
                for doc in prop.documents:
                    doc.property = prop
            session.expunge_all()
            return properties

    @staticmethod
    def update_property(
        property_id: int,
        data: Dict[str, Any],
        user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> Property:
        """Update an existing property profile."""
        if acting_role is not None or user_id is not None:
            AuthService.assert_property_access(property_id, user_id=user_id, role=acting_role)
        is_valid, errors = validate_property_data(data)
        if not is_valid:
            raise ValueError(f"Property update validation failed: {'; '.join(errors)}")

        extent_val = None
        if data.get("extent") is not None and str(data.get("extent")).strip() != "":
            try:
                extent_val = float(data.get("extent"))
            except (ValueError, TypeError):
                extent_val = None

        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                raise ValueError(f"Property with ID {property_id} not found.")

            # Update mutable fields
            prop.property_name = str(data.get("property_name", "")).strip()
            prop.address = str(data.get("address", "")).strip() or None
            prop.district = str(data.get("district", "")).strip()
            prop.taluk = str(data.get("taluk", "")).strip() or None
            prop.village = str(data.get("village", "")).strip() or None
            prop.survey_number = str(data.get("survey_number", "")).strip()
            prop.subdivision_number = str(data.get("subdivision_number", "")).strip() or None
            prop.patta_number = str(data.get("patta_number", "")).strip() or None
            prop.extent = extent_val
            prop.extent_unit = str(data.get("extent_unit", "")).strip() or None
            prop.property_type = str(data.get("property_type", "")).strip() or None
            prop.owner_name = str(data.get("owner_name", "")).strip()
            prop.remarks = str(data.get("remarks", "")).strip() or None

            session.flush()

            AuditService.log_action(
                action=AuditAction.PROPERTY_UPDATE,
                entity_type="PROPERTY",
                entity_id=str(prop.property_id),
                details=f"Updated property details for '{prop.property_name}' ({prop.property_reference})",
                user_id=user_id,
                session=session,
            )

        return PropertyService.get_property_by_id(property_id)

    @staticmethod
    def delete_property(
        property_id: int,
        user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> bool:
        """Delete a property profile and all its associated documents (DB + disk files)."""
        storage = FileStorageService()
        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                return False
            if (acting_role is not None or user_id is not None) and not AuthService.can_access_property(
                prop, user_id=user_id, role=acting_role, require_delete=True
            ):
                AuditService.log_action(
                    action=AuditAction.ACCESS_DENIED,
                    entity_type="PROPERTY",
                    entity_id=str(property_id),
                    user_id=user_id,
                    details=f"Unauthorized property delete blocked for Role '{acting_role}'.",
                )
                raise PermissionError(f"Access denied: Role '{acting_role}' cannot delete Property #{property_id}.")

            ref = prop.property_reference
            name = prop.property_name

            # Collect storage paths of associated documents to clean up on disk
            doc_paths = [doc.storage_path for doc in prop.documents]

            # Delete property (cascade will remove documents from DB)
            session.delete(prop)
            session.flush()

            # Record audit
            AuditService.log_action(
                action=AuditAction.PROPERTY_DELETE,
                entity_type="PROPERTY",
                entity_id=str(property_id),
                details=f"Deleted property '{name}' ({ref}) along with {len(doc_paths)} linked documents.",
                user_id=user_id,
                session=session,
            )

        # Clean up files from disk
        for path in doc_paths:
            storage.delete_file(path)

        return True

    @staticmethod
    def get_summary_metrics() -> Dict[str, Any]:
        """Aggregate total count and breakdown statistics for dashboard."""
        with get_db_session() as session:
            total_properties = session.query(Property).count()
            districts_represented = (
                session.query(Property.district).distinct().count()
            )
            return {
                "total_properties": total_properties,
                "districts_count": districts_represented,
            }
