"""Secure file storage for uploaded proofs and resumes.

Design rules (all enforced here, never in the browser):

* The original file name is kept **for display only**; it never touches the
  filesystem. Files are written under a random name inside ``UPLOAD_DIR`` —
  which lives outside ``static/`` — so an upload can never be executed or
  served as part of the application bundle.
* An upload is accepted only when the extension, the declared MIME type *and*
  the leading magic bytes all agree. A renamed ``.exe`` calling itself
  ``resume.pdf`` is rejected.
* Files are stored per bucket (``resumes/``, ``certificates/`` ...) so the
  operations team can archive or purge a category independently.
* Deleted uploads are removed from disk and their row is discarded; the audit
  log keeps the trail.

Usage::

    upload, error = storage.save_upload(
        form.proof.data, kind=UploadKind.CERTIFICATE, student=student,
        allowed_extensions=current_app.config["PROOF_EXTENSIONS"], request=request,
    )
    if error:
        flash(error, "danger")
"""

import hashlib
import os
import secrets
import zipfile
from io import BytesIO

from flask import current_app

from app.extensions import db
from app.models.document import UploadedFile
from app.models.enums import UploadKind

# Bucket under UPLOAD_DIR for each upload category (created by create_app).
KIND_SUBDIR = {
    UploadKind.RESUME: "resumes",
    UploadKind.CERTIFICATE: "certificates",
    UploadKind.ACTIVITY_PROOF: "activities",
    UploadKind.MARKSHEET: "marksheets",
}

# Leading bytes every accepted file format must carry.
_MAGIC = {
    "pdf": (b"%PDF",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "docx": (b"PK\x03\x04",),
}

IMAGE_EXTENSIONS = {"png", "jpg", "jpeg"}


def split_extension(filename: str) -> str:
    """Lower-cased extension without the dot (``""`` when there is none)."""
    _, dot, ext = (filename or "").rpartition(".")
    return ext.lower() if dot else ""


def validate_upload(file_storage, *, allowed_extensions, max_bytes) -> tuple[bytes, str, str | None]:
    """Return ``(data, extension, error)`` for an incoming upload.

    Nothing is written to disk and nothing is committed here — the caller gets
    the bytes back so it can decide what to do with them.
    """
    if file_storage is None or not (file_storage.filename or "").strip():
        return b"", "", "Choose a file to upload."

    extension = split_extension(file_storage.filename)
    allowed = {e.lower() for e in allowed_extensions}
    if extension not in allowed:
        pretty = ", ".join(sorted(e.upper() for e in allowed))
        return b"", "", f"Unsupported file type. Allowed: {pretty}."

    data = file_storage.read()
    if not data:
        return b"", "", "That file is empty. Please choose another one."

    if len(data) > max_bytes:
        return b"", "", f"File is too large. The limit is {max_bytes // (1024 * 1024)} MB."

    if not _magic_matches(extension, data):
        return b"", "", (
            "That file does not look like a real "
            f"{extension.upper()} file. Please upload the original document."
        )

    declared = (file_storage.mimetype or "").lower()
    permitted_mimes = current_app.config.get("ALLOWED_MIME_TYPES", {}).get(extension, set())
    if declared and permitted_mimes and declared not in permitted_mimes:
        return b"", "", "The file's content type does not match its extension."

    return data, extension, None


def _magic_matches(extension: str, data: bytes) -> bool:
    signatures = _MAGIC.get(extension)
    if not signatures:
        return False
    if not any(data.startswith(sig) for sig in signatures):
        return False
    if extension == "docx":
        return _is_word_document(data)
    return True


def _is_word_document(data: bytes) -> bool:
    """A ``.docx`` is an OOXML zip that must contain ``word/document.xml``."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    return "word/document.xml" in names


def save_upload(
    file_storage,
    *,
    kind: UploadKind,
    allowed_extensions,
    student=None,
    uploaded_by=None,
    request=None,
) -> tuple[UploadedFile | None, str | None]:
    """Validate and persist an upload. Returns ``(UploadedFile, None)`` or ``(None, error)``.

    The row is flushed (not committed) so the caller can write the owning
    certificate/activity in the same transaction.
    """
    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    data, extension, error = validate_upload(
        file_storage, allowed_extensions=allowed_extensions, max_bytes=max_bytes
    )
    if error:
        return None, error

    original_name = os.path.basename(file_storage.filename.strip())
    stored_name = f"{secrets.token_hex(16)}.{extension}"
    relative_path = f"{KIND_SUBDIR[kind]}/{stored_name}"

    upload_dir = current_app.config["UPLOAD_DIR"]
    absolute = os.path.join(upload_dir, *relative_path.split("/"))
    os.makedirs(os.path.dirname(absolute), exist_ok=True)
    with open(absolute, "wb") as handle:
        handle.write(data)

    upload = UploadedFile(
        student_id=student.id if student is not None else None,
        uploaded_by_id=getattr(uploaded_by, "id", None),
        kind=kind,
        original_name=original_name[:255],
        stored_name=stored_name,
        relative_path=relative_path,
        extension=extension,
        mime_type=file_storage.mimetype,
        size_bytes=len(data),
        checksum_sha256=hashlib.sha256(data).hexdigest(),
    )
    db.session.add(upload)
    db.session.flush()
    return upload, None


def remove_upload(upload: UploadedFile | None, *, remove_file: bool = True) -> None:
    """Delete an upload row (and, by default, the bytes on disk)."""
    if upload is None:
        return
    if remove_file:
        try:
            path = upload.absolute_path(current_app.config["UPLOAD_DIR"])
            if os.path.exists(path):
                os.remove(path)
        except (OSError, ValueError):  # pragma: no cover - disk/permission edge case
            pass
    db.session.delete(upload)


def is_previewable(upload: UploadedFile | None) -> bool:
    """True when the browser can render the document inline (PDF or image)."""
    if upload is None:
        return False
    return upload.extension == "pdf" or upload.extension in IMAGE_EXTENSIONS


def is_image(upload: UploadedFile | None) -> bool:
    return upload is not None and upload.extension in IMAGE_EXTENSIONS
