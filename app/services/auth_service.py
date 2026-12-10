"""
Phase 12 Authentication, Session Management & Role-Based Access Control (RBAC) Service.

Provides:
- Secure bcrypt password verification & policy validation
- Server-tracked session tokens (SHA-256 hashed in DB) with expiration & logout revocation
- Brute-force lockout guard after repeated failed login attempts
- Role-based page and property/document/report access control across:
  Administrator, Legal Reviewer, Property Analyst, Standard User
"""

from __future__ import annotations

import datetime
import hashlib
import secrets
from typing import Any, Dict, List, Optional, Tuple

import app.config as config
from app.database.connection import get_db_session
from app.database.models import Property, User, UserSession, utc_now
from app.services.audit_service import AuditService
from app.utils.constants import AuditAction, USER_ROLES
from app.utils.helpers import hash_password, verify_password


ALL_PORTAL_PAGES: List[str] = [
    "Dashboard",
    "Property Management",
    "Upload Documents",
    "Document Repository",
    "Document Processing",
    "Document Translation",
    "Property Data Extraction",
    "Ownership Chain Analysis",
    "Legal Knowledge Base & Research",
    "Legal Validity & Authenticity",
    "Government Record Verification",
    "Legal Risk & Fraud Assessment",
    "Final Due-Diligence Report",
    "Validation & Security Audit",
    "Settings",
]

ROLE_ALLOWED_PAGES: Dict[str, List[str]] = {
    "Administrator": list(ALL_PORTAL_PAGES),
    "Legal Reviewer": [
        "Dashboard",
        "Property Management",
        "Document Repository",
        "Ownership Chain Analysis",
        "Legal Knowledge Base & Research",
        "Legal Validity & Authenticity",
        "Government Record Verification",
        "Legal Risk & Fraud Assessment",
        "Final Due-Diligence Report",
    ],
    "Property Analyst": [
        "Dashboard",
        "Property Management",
        "Upload Documents",
        "Document Repository",
        "Document Processing",
        "Document Translation",
        "Property Data Extraction",
        "Ownership Chain Analysis",
        "Legal Knowledge Base & Research",
        "Legal Validity & Authenticity",
        "Government Record Verification",
        "Legal Risk & Fraud Assessment",
        "Final Due-Diligence Report",
    ],
    "Standard User": [
        "Dashboard",
        "Property Management",
        "Upload Documents",
        "Document Repository",
        "Final Due-Diligence Report",
    ],
}


def _hash_session_token(raw_token: str) -> str:
    """Hash session token using SHA-256 + app SECRET_KEY before DB lookup/storage."""
    salted = f"{config.SECRET_KEY}:{raw_token}".encode("utf-8")
    return hashlib.sha256(salted).hexdigest()


class AuthService:
    """Centralized authentication, session management, and RBAC enforcement service."""

    @staticmethod
    def validate_password_strength(password: str) -> Tuple[bool, str]:
        """Enforce baseline password complexity for new/updated accounts."""
        if not password or len(password) < 8:
            return False, "Password must be at least 8 characters long."
        if not any(c.isdigit() for c in password) or not any(c.isalpha() for c in password):
            return False, "Password must contain both letters and numbers."
        return True, ""

    @staticmethod
    def create_user(
        name: str,
        email: str,
        password: str,
        role: str = "Standard User",
        acting_user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Create a new portal user with a validated role and bcrypt-hashed password."""
        clean_email = (email or "").strip().lower()
        clean_name = (name or "").strip()
        if not clean_name or not clean_email or "@" not in clean_email:
            raise ValueError("Valid full name and email address are required.")
        if role not in USER_ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(USER_ROLES)}")

        pw_ok, pw_err = AuthService.validate_password_strength(password)
        if not pw_ok:
            raise ValueError(pw_err)

        with get_db_session() as session:
            existing = session.query(User).filter_by(email=clean_email).first()
            if existing:
                raise ValueError(f"User with email '{clean_email}' already exists.")

            user = User(
                name=clean_name,
                email=clean_email,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
                failed_login_attempts=0,
            )
            session.add(user)
            session.flush()
            u_dict = user.to_dict()
            session.commit()

        AuditService.log_action(
            action=AuditAction.USER_CREATE,
            entity_type="USER",
            entity_id=str(u_dict["user_id"]),
            user_id=acting_user_id,
            details=f"Created user '{clean_email}' with role '{role}'.",
        )
        return u_dict

    @staticmethod
    def authenticate_user(email: str, password: str) -> Tuple[Optional[Dict[str, Any]], str]:
        """Authenticate email & password, enforce lockout, and issue a session token."""
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            return None, "Email and password are required."

        now = utc_now()
        with get_db_session() as session:
            user = session.query(User).filter_by(email=clean_email).first()
            if not user:
                AuditService.log_action(
                    action=AuditAction.USER_LOGIN_FAILED,
                    entity_type="USER",
                    entity_id=clean_email,
                    details=f"Failed login for unknown account '{clean_email}'.",
                    session=session,
                )
                return None, "Invalid email or password."

            if not getattr(user, "is_active", True):
                return None, "This user account has been deactivated by an Administrator."

            locked_until = getattr(user, "locked_until", None)
            if locked_until and locked_until > now:
                return None, "Account temporarily locked due to repeated failed attempts. Try again later."

            if not verify_password(password, user.password_hash):
                attempts = int(getattr(user, "failed_login_attempts", 0) or 0) + 1
                user.failed_login_attempts = attempts
                if attempts >= config.MAX_LOGIN_ATTEMPTS:
                    user.locked_until = now + datetime.timedelta(minutes=config.LOGIN_LOCKOUT_MINUTES)
                AuditService.log_action(
                    action=AuditAction.USER_LOGIN_FAILED,
                    entity_type="USER",
                    entity_id=str(user.user_id),
                    user_id=user.user_id,
                    details=f"Failed login attempt #{attempts} for '{clean_email}'.",
                    session=session,
                )
                return None, "Invalid email or password."

            # Reset failed attempts and issue fresh session token
            user.failed_login_attempts = 0
            user.locked_until = None

            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_session_token(raw_token)
            expires_at = now + datetime.timedelta(minutes=config.SESSION_TTL_MINUTES)

            role = getattr(user, "role", None) or "Standard User"
            sess_row = UserSession(
                session_token_hash=token_hash,
                user_id=user.user_id,
                role=role,
                created_at=now,
                last_activity_at=now,
                expires_at=expires_at,
                is_active=True,
            )
            session.add(sess_row)
            session.flush()

            user_info = {
                "user_id": user.user_id,
                "name": user.name,
                "email": user.email,
                "role": role,
                "session_token": raw_token,
                "expires_at": expires_at.isoformat(),
            }
            AuditService.log_action(
                action=AuditAction.USER_LOGIN,
                entity_type="USER",
                entity_id=str(user.user_id),
                user_id=user.user_id,
                details=f"Authenticated '{clean_email}' (Role={role}).",
                session=session,
            )
            return user_info, ""

    @staticmethod
    def validate_session(raw_token: Optional[str]) -> Optional[Dict[str, Any]]:
        """Verify session token exists, is active, user is active, and session is unexpired."""
        if not raw_token:
            return None

        token_hash = _hash_session_token(raw_token)
        now = utc_now()
        with get_db_session() as session:
            sess_row = (
                session.query(UserSession)
                .filter_by(session_token_hash=token_hash, is_active=True)
                .first()
            )
            if not sess_row or sess_row.revoked_at is not None:
                return None

            if sess_row.expires_at <= now:
                sess_row.is_active = False
                sess_row.revoked_at = now
                session.commit()
                return None

            user = session.query(User).filter_by(user_id=sess_row.user_id).first()
            if not user or not getattr(user, "is_active", True):
                sess_row.is_active = False
                sess_row.revoked_at = now
                session.commit()
                return None

            # Update rolling last_activity_at
            sess_row.last_activity_at = now
            return {
                "user_id": user.user_id,
                "name": user.name,
                "email": user.email,
                "role": getattr(user, "role", None) or sess_row.role,
                "expires_at": sess_row.expires_at.isoformat(),
            }

    @staticmethod
    def revoke_session(raw_token: Optional[str], user_id: Optional[int] = None) -> bool:
        """Logout / revoke an active server session immediately."""
        if not raw_token:
            return False

        token_hash = _hash_session_token(raw_token)
        now = utc_now()
        with get_db_session() as session:
            sess_row = session.query(UserSession).filter_by(session_token_hash=token_hash).first()
            if not sess_row:
                return False
            sess_row.is_active = False
            sess_row.revoked_at = now
            uid = user_id or sess_row.user_id
            AuditService.log_action(
                action=AuditAction.USER_LOGOUT,
                entity_type="USER",
                entity_id=str(uid),
                user_id=uid,
                details=f"Session #{sess_row.session_id} revoked via logout.",
                session=session,
            )
            return True

    @staticmethod
    def get_allowed_pages(role: Optional[str]) -> List[str]:
        """Return permitted navigation pages for the given RBAC role."""
        return ROLE_ALLOWED_PAGES.get(role or "", ROLE_ALLOWED_PAGES["Standard User"])

    @staticmethod
    def is_page_allowed(role: Optional[str], page_name: str) -> bool:
        """Check whether a role is authorized to open a portal module."""
        return page_name in AuthService.get_allowed_pages(role)

    @staticmethod
    def can_access_property(
        prop: Property,
        user_id: Optional[int],
        role: Optional[str],
        require_delete: bool = False,
    ) -> bool:
        """
        Enforce row-level access control on property records:
        - Administrator: full read/write/delete across all properties.
        - Legal Reviewer: full read & legal review across all properties; no destructive property deletion.
        - Property Analyst: read/analyze across portfolio; can delete only own created properties.
        - Standard User: strictly scoped to properties where created_by_user_id == user_id.
        """
        if role is None and user_id is None:
            # Internal automated pipeline context (no interactive user override)
            return True

        eff_role = role or "Standard User"
        if eff_role == "Administrator":
            return True

        if eff_role == "Standard User":
            is_owner = (user_id is not None) and (getattr(prop, "created_by_user_id", None) == user_id)
            return is_owner

        if eff_role == "Legal Reviewer":
            return not require_delete

        if eff_role == "Property Analyst":
            if not require_delete:
                return True
            return (user_id is not None) and (getattr(prop, "created_by_user_id", None) == user_id)

        return False

    @staticmethod
    def assert_property_access(
        property_id: int,
        user_id: Optional[int],
        role: Optional[str],
        require_delete: bool = False,
    ) -> None:
        """Raise PermissionError and log ACCESS_DENIED if user cannot access the property."""
        if role is None and user_id is None:
            return
        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                raise ValueError(f"Property with ID {property_id} not found.")
            allowed = AuthService.can_access_property(prop, user_id=user_id, role=role, require_delete=require_delete)
        if not allowed:
            AuditService.log_action(
                action=AuditAction.ACCESS_DENIED,
                entity_type="PROPERTY",
                entity_id=str(property_id),
                user_id=user_id,
                details=f"Blocked {'delete' if require_delete else 'read/access'} for Role '{role}' on Property #{property_id}.",
            )
            raise PermissionError(
                f"Access denied: Role '{role}' is not authorized to access Property #{property_id}."
            )

    @staticmethod
    def list_users(acting_role: str) -> List[Dict[str, Any]]:
        """List all portal users (Administrator only)."""
        if acting_role != "Administrator":
            raise PermissionError("Access denied: Administrator privileges required to list users.")
        with get_db_session() as session:
            users = session.query(User).order_by(User.user_id.asc()).all()
            return [u.to_dict() for u in users]

    @staticmethod
    def update_user_role_or_status(
        target_user_id: int,
        acting_user_id: int,
        acting_role: str,
        new_role: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Update role or active status (Administrator only)."""
        if acting_role != "Administrator":
            raise PermissionError("Access denied: Administrator privileges required.")
        if new_role is not None and new_role not in USER_ROLES:
            raise ValueError(f"Invalid role '{new_role}'.")

        with get_db_session() as session:
            u = session.query(User).filter_by(user_id=target_user_id).first()
            if not u:
                raise ValueError(f"User #{target_user_id} not found.")
            if new_role is not None:
                u.role = new_role
            if is_active is not None:
                u.is_active = bool(is_active)
                if not u.is_active:
                    # Revoke active sessions immediately when user is deactivated
                    session.query(UserSession).filter_by(user_id=target_user_id, is_active=True).update(
                        {"is_active": False, "revoked_at": utc_now()}
                    )
            res = u.to_dict()
            AuditService.log_action(
                action=AuditAction.USER_ROLE_CHANGE,
                entity_type="USER",
                entity_id=str(target_user_id),
                user_id=acting_user_id,
                details=f"Updated User #{target_user_id}: role={res['role']}, active={res['is_active']}.",
                session=session,
            )
            return res

    @staticmethod
    def change_password(
        user_id: int,
        current_password: str,
        new_password: str,
        keep_raw_token: Optional[str] = None,
    ) -> bool:
        """Allow an authenticated user to change their password after verifying the current one."""
        pw_ok, pw_err = AuthService.validate_password_strength(new_password)
        if not pw_ok:
            raise ValueError(pw_err)
        if current_password == new_password:
            raise ValueError("New password must differ from your current password.")

        keep_hash = _hash_session_token(keep_raw_token) if keep_raw_token else None
        now = utc_now()
        with get_db_session() as session:
            u = session.query(User).filter_by(user_id=user_id).first()
            if not u:
                raise ValueError("User account not found.")
            if not verify_password(current_password, u.password_hash):
                raise ValueError("Current password is incorrect.")

            u.password_hash = hash_password(new_password)
            u.failed_login_attempts = 0
            u.locked_until = None

            # Revoke other sessions upon password change
            q = session.query(UserSession).filter_by(user_id=user_id, is_active=True)
            if keep_hash:
                q = q.filter(UserSession.session_token_hash != keep_hash)
            q.update({"is_active": False, "revoked_at": now})

            AuditService.log_action(
                action=AuditAction.USER_PASSWORD_CHANGE,
                entity_type="USER",
                entity_id=str(user_id),
                user_id=user_id,
                details=f"Password updated for user '{u.email}'.",
                session=session,
            )
            return True

    @staticmethod
    def ensure_admin_from_env(
        email_env: str = "SEED_ADMIN_EMAIL",
        password_env: str = "SEED_ADMIN_PASSWORD",
        name: str = "System Administrator",
    ) -> Optional[Dict[str, Any]]:
        """Optionally create an Administrator from environment variables without hardcoding secrets."""
        import os
        seed_email = os.getenv(email_env, "").strip().lower()
        seed_pw = os.getenv(password_env, "").strip()
        if not seed_email or not seed_pw:
            return None
        with get_db_session() as session:
            existing = session.query(User).filter_by(email=seed_email).first()
            if existing:
                return existing.to_dict()
        return AuthService.create_user(
            name=name,
            email=seed_email,
            password=seed_pw,
            role="Administrator",
        )
