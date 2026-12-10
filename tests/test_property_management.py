"""Unit tests for Property Profile Management.
Verifies Requirement 2 (Property creation), Requirement 3 (Property update), and Requirement 4 (Property deletion).
"""

import pytest
from app.services.property_service import PropertyService
from app.services.audit_service import AuditService
from app.utils.constants import AuditAction


@pytest.fixture
def sample_property_payload():
    return {
        "property_name": "Adyar Green Acres Plot 14",
        "address": "Door No. 12, 3rd Cross Street, Gandhi Nagar, Adyar, Chennai - 600020",
        "district": "Chennai",
        "taluk": "Mylapore",
        "village": "Adyar",
        "survey_number": "104",
        "subdivision_number": "2B",
        "patta_number": "Patta-4491",
        "extent": 2400.0,
        "extent_unit": "Grounds (2400 sq.ft)",
        "property_type": "Residential Vacant Plot",
        "owner_name": "Dr. R. Ramachandran",
        "remarks": "Parent document series from 1982 verified.",
    }


def test_property_creation(sample_property_payload):
    """Test 2: Verify property profile creation with auto-generated reference ID and validation."""
    prop = PropertyService.create_property(sample_property_payload)

    assert prop is not None, "Property creation returned None"
    assert prop.property_id is not None
    assert prop.property_reference.startswith("TN-CHE-"), f"Unexpected ref: {prop.property_reference}"
    assert prop.property_name == "Adyar Green Acres Plot 14"
    assert prop.district == "Chennai"
    assert prop.survey_number == "104"
    assert prop.owner_name == "Dr. R. Ramachandran"
    assert prop.extent == 2400.0

    # Test validation failure when required field is missing
    invalid_payload = sample_property_payload.copy()
    invalid_payload["property_name"] = ""
    with pytest.raises(ValueError, match="Property validation failed"):
        PropertyService.create_property(invalid_payload)


def test_property_update(sample_property_payload):
    """Test 3: Verify property profile details can be updated and persisted."""
    prop = PropertyService.create_property(sample_property_payload)

    update_payload = {
        "property_name": "Adyar Green Acres Villa (Updated)",
        "address": "Door No. 12/A, Updated Street, Adyar, Chennai - 600020",
        "district": "Chennai",
        "taluk": "Mylapore",
        "village": "Adyar",
        "survey_number": "104",
        "subdivision_number": "2B/1",
        "patta_number": "Patta-Updated-99",
        "extent": 2600.0,
        "extent_unit": "Sq. Ft",
        "property_type": "Residential Independent House / Villa",
        "owner_name": "Dr. R. Ramachandran & Mrs. S. Ramachandran",
        "remarks": "Updated remarks on structural approval.",
    }

    updated_prop = PropertyService.update_property(prop.property_id, update_payload)

    assert updated_prop.property_name == "Adyar Green Acres Villa (Updated)"
    assert updated_prop.subdivision_number == "2B/1"
    assert updated_prop.extent == 2600.0
    assert updated_prop.owner_name == "Dr. R. Ramachandran & Mrs. S. Ramachandran"
    assert updated_prop.remarks == "Updated remarks on structural approval."

    # Verify retrieval from fresh query
    fetched = PropertyService.get_property_by_id(prop.property_id)
    assert fetched.property_name == "Adyar Green Acres Villa (Updated)"


def test_property_deletion(sample_property_payload):
    """Test 4: Verify property profile deletion and audit recording."""
    prop = PropertyService.create_property(sample_property_payload)
    prop_id = prop.property_id

    # Delete property
    deleted = PropertyService.delete_property(prop_id)
    assert deleted is True, "Property deletion returned False"

    # Confirm it no longer exists
    fetched = PropertyService.get_property_by_id(prop_id)
    assert fetched is None, "Property still exists after deletion"

    # Check audit log for deletion
    logs = AuditService.get_recent_logs(limit=5)
    assert any(
        log["action"] == AuditAction.PROPERTY_DELETE and log["entity_id"] == str(prop_id)
        for log in logs
    ), "Deletion audit log entry not found"
