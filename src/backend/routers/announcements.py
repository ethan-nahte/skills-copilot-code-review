"""
Announcement endpoints for the High School Management System API
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..database import announcements_collection, teachers_collection

router = APIRouter(
    prefix="/announcements",
    tags=["announcements"]
)


class AnnouncementPayload(BaseModel):
    """Payload used to create or update an announcement."""

    title: str
    message: str
    starts_at: Optional[datetime] = None
    expires_at: datetime


def _require_signed_in_user(teacher_username: Optional[str]) -> Dict[str, Any]:
    """Ensure the request is made by a signed-in teacher or admin."""
    if not teacher_username:
        raise HTTPException(
            status_code=401,
            detail="Please sign in to manage announcements."
        )

    teacher = teachers_collection.find_one({"_id": teacher_username})
    if not teacher:
        raise HTTPException(status_code=401, detail="Invalid signed-in user.")

    return teacher


def _serialize_announcement(announcement: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a MongoDB announcement document into a JSON-friendly payload."""
    return {
        "id": str(announcement["_id"]),
        "title": announcement.get("title", ""),
        "message": announcement.get("message", ""),
        "starts_at": announcement.get("starts_at"),
        "expires_at": announcement.get("expires_at"),
        "created_at": announcement.get("created_at"),
        "updated_at": announcement.get("updated_at"),
        "created_by": announcement.get("created_by", "")
    }


def _validate_payload(payload: AnnouncementPayload) -> Dict[str, Any]:
    """Validate required announcement fields and date ordering."""
    title = payload.title.strip()
    message = payload.message.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Title is required.")

    if not message:
        raise HTTPException(status_code=400, detail="Message is required.")

    if payload.starts_at and payload.expires_at <= payload.starts_at:
        raise HTTPException(
            status_code=400,
            detail="Expiration date must be after the start date."
        )

    return {
        "title": title,
        "message": message,
        "starts_at": payload.starts_at,
        "expires_at": payload.expires_at
    }


def _announcement_lookup(announcement_id: str) -> Dict[str, Any]:
    """Support both ObjectId and string identifiers for announcements."""
    if ObjectId.is_valid(announcement_id):
        return {
            "$or": [
                {"_id": announcement_id},
                {"_id": ObjectId(announcement_id)}
            ]
        }

    return {"_id": announcement_id}


@router.get("/active", response_model=List[Dict[str, Any]])
def get_active_announcements() -> List[Dict[str, Any]]:
    """Get all currently active announcements for the public site banner."""
    now = datetime.utcnow()
    query = {
        "expires_at": {"$gt": now},
        "$or": [
            {"starts_at": {"$exists": False}},
            {"starts_at": None},
            {"starts_at": {"$lte": now}}
        ]
    }

    announcements = announcements_collection.find(query).sort([
        ("starts_at", 1),
        ("expires_at", 1),
        ("created_at", -1)
    ])

    return [_serialize_announcement(announcement) for announcement in announcements]


@router.get("", response_model=List[Dict[str, Any]])
@router.get("/", response_model=List[Dict[str, Any]])
def get_announcements(teacher_username: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Get every announcement for the signed-in announcement manager dialog."""
    _require_signed_in_user(teacher_username)

    announcements = announcements_collection.find({}).sort([
        ("expires_at", 1),
        ("created_at", -1)
    ])

    return [_serialize_announcement(announcement) for announcement in announcements]


@router.post("", response_model=Dict[str, Any])
@router.post("/", response_model=Dict[str, Any])
def create_announcement(
    payload: AnnouncementPayload,
    teacher_username: Optional[str] = Query(None)
) -> Dict[str, Any]:
    """Create a new announcement. Signed-in users only."""
    teacher = _require_signed_in_user(teacher_username)
    validated_payload = _validate_payload(payload)
    now = datetime.utcnow()

    document = {
        **validated_payload,
        "created_by": teacher.get("display_name", teacher_username or ""),
        "created_at": now,
        "updated_at": now
    }

    result = announcements_collection.insert_one(document)
    created_announcement = announcements_collection.find_one({"_id": result.inserted_id})

    return {
        "message": "Announcement created successfully.",
        "announcement": _serialize_announcement(created_announcement)
    }


@router.put("/{announcement_id}", response_model=Dict[str, Any])
def update_announcement(
    announcement_id: str,
    payload: AnnouncementPayload,
    teacher_username: Optional[str] = Query(None)
) -> Dict[str, Any]:
    """Update an existing announcement. Signed-in users only."""
    teacher = _require_signed_in_user(teacher_username)
    validated_payload = _validate_payload(payload)

    result = announcements_collection.update_one(
        _announcement_lookup(announcement_id),
        {
            "$set": {
                **validated_payload,
                "created_by": teacher.get("display_name", teacher_username or ""),
                "updated_at": datetime.utcnow()
            }
        }
    )

    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found.")

    updated_announcement = announcements_collection.find_one(
        _announcement_lookup(announcement_id)
    )

    return {
        "message": "Announcement updated successfully.",
        "announcement": _serialize_announcement(updated_announcement)
    }


@router.delete("/{announcement_id}", response_model=Dict[str, str])
def delete_announcement(
    announcement_id: str,
    teacher_username: Optional[str] = Query(None)
) -> Dict[str, str]:
    """Delete an announcement. Signed-in users only."""
    _require_signed_in_user(teacher_username)

    result = announcements_collection.delete_one(_announcement_lookup(announcement_id))
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found.")

    return {"message": "Announcement deleted successfully."}
