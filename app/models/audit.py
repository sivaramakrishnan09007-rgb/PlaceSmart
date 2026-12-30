"""Append-only audit log.

Every consequential action is recorded here: weight publications, verification
decisions, drive edits, shortlist overrides, account lock/unlock, logins and
password resets. Rows are never updated or deleted by the application code.
"""

from app.extensions import db
from app.models.base import utcnow


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_email = db.Column(db.String(190), nullable=True)
    actor_role = db.Column(db.String(20), nullable=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(60), nullable=False, index=True)
    entity_id = db.Column(db.Integer, nullable=True, index=True)
    before = db.Column(db.JSON, nullable=True)
    after = db.Column(db.JSON, nullable=True)
    reason = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    actor = db.relationship("User", foreign_keys=[actor_user_id])

    @classmethod
    def record(cls, *, action, entity_type, actor=None, entity_id=None, before=None,
               after=None, reason=None, request=None):
        """Build (but do not commit) a log row. The caller owns the transaction."""
        entry = cls(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
            reason=reason,
        )
        if actor is not None:
            entry.actor_user_id = getattr(actor, "id", None)
            entry.actor_email = getattr(actor, "email", None)
            role = getattr(actor, "role", None)
            entry.actor_role = role.value if hasattr(role, "value") else role
        if request is not None:
            entry.ip_address = (request.headers.get("X-Forwarded-For", "")
                                .split(",")[0].strip() or request.remote_addr)
            entry.user_agent = (request.user_agent.string or "")[:255]
        return entry

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AuditLog {self.id} {self.action} {self.entity_type}#{self.entity_id}>"
