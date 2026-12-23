
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from flask import current_app
from werkzeug.utils import secure_filename


MAX_RESUME_BYTES = 5 * 1024 * 1024


def resume_directory():
    directory = Path(current_app.config["PRIVATE_UPLOAD_FOLDER"]).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def save_resume_upload(upload):
    if upload is None or not upload.filename:
        raise ValueError("Please select a PDF resume.")

    original = secure_filename(upload.filename)

    if not original or not original.lower().endswith(".pdf"):
        raise ValueError("Only PDF resumes are accepted.")

    stream = upload.stream

    try:
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(0)
    except (OSError, AttributeError):
        raise ValueError("The uploaded resume could not be read.")

    if size <= 0:
        raise ValueError("The selected resume is empty.")

    if size > MAX_RESUME_BYTES:
        raise ValueError("Resume size must not exceed 5 MB.")

    signature = stream.read(5)
    stream.seek(0)

    if signature != b"%PDF-":
        raise ValueError("The uploaded file is not a valid PDF document.")

    storage_name = f"{uuid4().hex}.pdf"
    destination = resume_directory() / storage_name
    upload.save(destination)

    return storage_name, original[:255], size


def resolve_resume_path(storage_name):
    if not storage_name or Path(storage_name).name != storage_name:
        raise ValueError("Invalid stored document reference.")

    if not storage_name.lower().endswith(".pdf"):
        raise ValueError("Invalid stored document type.")

    path = (resume_directory() / storage_name).resolve()

    if path.parent != resume_directory() or not path.is_file():
        raise FileNotFoundError("Resume document not found.")

    return path


def copy_resume_file(storage_name):
    source = resolve_resume_path(storage_name)
    new_name = f"{uuid4().hex}.pdf"
    destination = resume_directory() / new_name
    copyfile(source, destination)
    return new_name


def delete_resume_file(storage_name):
    if not storage_name:
        return

    try:
        path = resolve_resume_path(storage_name)
        path.unlink(missing_ok=True)
    except (ValueError, FileNotFoundError):
        pass
