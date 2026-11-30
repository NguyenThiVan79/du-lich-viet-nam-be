"""Initial roles and administrator; caller owns the transaction."""

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.role import Role
from app.models.user import User
from app.schemas.user import UserRegister
from app.services.auth_service import hash_password


def bootstrap_access(db: Session, admin: UserRegister | None = None):
    roles = {}
    created_roles = []
    for name in ("user", "admin"):
        role = db.query(Role).filter(Role.name == name).first()
        if role is None:
            role = Role(name=name)
            db.add(role)
            db.flush()
            created_roles.append(name)
        roles[name] = role

    created_admin = False
    if admin is not None:
        matches = db.query(User).filter(or_(
            User.email == str(admin.email), User.username == admin.username,
        )).all()
        if matches:
            if (len(matches) != 1 or matches[0].email != str(admin.email)
                    or matches[0].username != admin.username
                    or matches[0].role_id != roles["admin"].id
                    or not matches[0].is_active):
                raise ValueError("Identity conflicts with an existing account; no account was changed.")
        else:
            db.add(User(
                full_name=admin.full_name, username=admin.username,
                email=str(admin.email), hashed_password=hash_password(admin.password),
                role_id=roles["admin"].id, is_active=True,
            ))
            db.flush()
            created_admin = True
    return {"created_roles": created_roles, "created_admin": created_admin}
