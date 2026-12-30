"""Secure access to uploaded documents.

Files live outside ``static/`` so they are only ever reachable through this
view, which enforces ownership on the server for every request:

* Placement Incharge and Super Admin may open any document (they verify them).
* A student may open only their **own** uploads.

Anything the browser can render safely (PDF, PNG, JPEG) is streamed inline so
the verification queue can show a preview; everything else is forced to
download. ``X-Content-Type-Options: nosniff`` stops the browser from
second-guessing the declared type.
"""

import os

from flask import Blueprint, abort, current_app, send_file
from flask_login import current_user, login_required

from app.extensions import db
from app.models.document import UploadedFile
from app.models.enums import Role
from app.services import storage

files_bp = Blueprint("files", __name__, url_prefix="/files")


def _may_view(upload: UploadedFile) -> bool:
    if current_user.role in (Role.OFFICER, Role.ADMIN):
        return True
    student = getattr(current_user, "student", None)
    return student is not None and upload.student_id == student.id


@files_bp.get("/<int:file_id>")
@login_required
def download(file_id):
    upload = db.session.get(UploadedFile, file_id)
    if upload is None or upload.is_deleted:
        abort(404)
    if not _may_view(upload):
        abort(403)

    try:
        path = upload.absolute_path(current_app.config["UPLOAD_DIR"])
    except ValueError:  # pragma: no cover - defensive
        abort(404)
    if not os.path.exists(path):  # pragma: no cover - disk out of sync
        abort(404)

    inline = storage.is_previewable(upload)
    response = send_file(
        path,
        mimetype=upload.mime_type or "application/octet-stream",
        as_attachment=not inline,
        download_name=upload.original_name,
        conditional=True,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
