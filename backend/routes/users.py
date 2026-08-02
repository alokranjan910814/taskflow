"""
routes/users.py
---------------
User management endpoints:
  GET    /users           — list all users (superuser only)
  GET    /users/me        — current user profile
  PATCH  /users/me        — update current user profile
  DELETE /users/me        — deactivate current user account
  GET    /users/{user_id} — get any user by ID
  DELETE /users/{user_id} — hard-delete a user (superuser only)
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import crud
from dependencies import (
    get_current_active_user,
    get_current_superuser,
    get_db,
)
from models import User
from schemas import UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])


# ──────────────────────────────────────────────
# Current-user routes  (must be above /{user_id})
# ──────────────────────────────────────────────

@router.get("/me", response_model=UserOut, summary="Get my profile")
def get_me(current_user: User = Depends(get_current_active_user)):
    """Return the authenticated user's own profile."""
    return current_user


@router.patch("/me", response_model=UserOut, summary="Update my profile")
def update_me(
    payload: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Update the authenticated user's own profile.
    Only the fields provided in the request body are changed.
    """
    # Prevent duplicate email
    if payload.email and payload.email != current_user.email:
        existing = crud.get_user_by_email(db, payload.email)
        if existing:
            raise HTTPException(status_code=400, detail="Email already in use")
    return crud.update_user(db, current_user, payload)


@router.delete("/me", status_code=204, summary="Deactivate my account")
def deactivate_me(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Soft-deactivate the authenticated user's account (sets is_active=False).
    The account is not permanently deleted.
    """
    from schemas import UserUpdate
    crud.update_user(db, current_user, UserUpdate())
    current_user.is_active = False
    db.commit()


# ──────────────────────────────────────────────
# Admin / lookup routes
# ──────────────────────────────────────────────

@router.get("", response_model=list[UserOut], summary="List all users (admin)")
def list_users(
    skip: int = 0,
    limit: int = 50,
    _: User = Depends(get_current_superuser),
    db: Session = Depends(get_db),
):
    """Return a paginated list of all registered users. Requires superuser."""
    return crud.get_users(db, skip=skip, limit=limit)


@router.get("/{user_id}", response_model=UserOut, summary="Get user by ID")
def get_user(
    user_id: int,
    _: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Fetch any user's public profile by their ID."""
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.delete("/{user_id}", status_code=204, summary="Delete user (admin)")
def delete_user(
    user_id: int,
    current_user: User = Depends(get_current_superuser),
    db: Session = Depends(get_db),
):
    """Permanently delete a user account. Requires superuser."""
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account this way")
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    crud.delete_user(db, user)
