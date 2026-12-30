"""Uploaded files.

Files are written to ``UPLOAD_DIR`` (outside ``static/``) under a random name.
Only metadata lives in the database; the original file name is retained for
display only and is never used to build a path on disk.
"""

import os

from app.extensions import db
from app.models.base import TimestampMixin, enum_column
from app.models.enums import UploadKind


class UploadedFile(TimestampMixin, db.Model):
    __tablename__ = "uploaded_files"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True
    )
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    kind = enum_column(UploadKind, nullable=False, index=True)

    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(120), nullable=False, unique=True)
    relative_path = db.Column(db.String(255), nullable=False)
    extension = db.Column(db.String(10), nullable=False)
    mime_type = db.Column(db.String(120), nullable=True)
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    checksum_sha256 = db.Column(db.String(64), nullable=True, index=True)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)

    student = db.relationship("Student", back_populates="uploads")

    @property
    def size_kb(self) -> float:
        return round((self.size_bytes or 0) / 1024.0, 1)

    def absolute_path(self, upload_dir: str) -> str:
        """Resolve the on-disk path, refusing to escape ``upload_dir``."""
        root = os.path.abspath(upload_dir)
        candidate = os.path.abspath(os.path.join(root, self.relative_path))
        if os.path.commonpath([root, candidate]) != root:  # pragma: no cover - defensive
            raise ValueError("Resolved upload path escapes the upload directory")
        return candidate

    def __repr__(self) -> str:  # pragma: no cover
        return f"<UploadedFile {self.id} {self.kind.value} {self.original_name}>"
