"""Audit logging service for tracking all mutations, access events, and system changes."""

from typing import Optional, List
from sqlalchemy.orm import Session
from app.config import logger, sanitize_sensitive_text
from app.database.connection import get_db_session
from app.database.models import AuditLog


class AuditService:
    """Service to create and query audit records."""

    @staticmethod
    def log_action(
        action: str,
        entity_type: str,
        entity_id: Optional[str] = None,
        details: Optional[str] = None,
        user_id: Optional[int] = None,
        session: Optional[Session] = None,
    ) -> Optional[AuditLog]:
        """Record an immutable audit log entry.
        Supports both standalone transactions and joining an existing database session.
        """
        def _record(s: Session) -> AuditLog:
            safe_details = sanitize_sensitive_text(details) if details is not None else None
            log_entry = AuditLog(
                action=action,
                entity_type=entity_type,
                entity_id=str(entity_id) if entity_id is not None else None,
                details=safe_details,
                user_id=user_id,
            )
            s.add(log_entry)
            s.flush()
            logger.info(
                f"Audit Log [{action}] on [{entity_type}:{entity_id}] by User[{user_id}]"
            )
            return log_entry

        try:
            if session is not None:
                return _record(session)
            else:
                with get_db_session() as sess:
                    entry = _record(sess)
                    sess.expunge_all()
                    return entry
        except Exception as e:
            logger.error(f"Failed to record audit log for action {action}: {e}")
            return None

    @staticmethod
    def get_recent_logs(limit: int = 15) -> List[dict]:
        """Fetch the most recent audit logs for dashboard activity feed."""
        try:
            with get_db_session() as session:
                logs = (
                    session.query(AuditLog)
                    .order_by(AuditLog.timestamp.desc())
                    .limit(limit)
                    .all()
                )
                return [log.to_dict() for log in logs]
        except Exception as e:
            logger.error(f"Failed to query recent audit logs: {e}")
            return []

    @staticmethod
    def get_logs_for_entity(entity_type: str, entity_id: str) -> List[dict]:
        """Fetch audit trail for a specific entity."""
        try:
            with get_db_session() as session:
                logs = (
                    session.query(AuditLog)
                    .filter_by(entity_type=entity_type, entity_id=str(entity_id))
                    .order_by(AuditLog.timestamp.desc())
                    .all()
                )
                return [log.to_dict() for log in logs]
        except Exception as e:
            logger.error(f"Failed to query audit logs for entity {entity_type}:{entity_id}: {e}")
            return []
