"""File storage that encrypts everything at rest (identity documents are sensitive personal data)."""
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage


class EncryptedFileSystemStorage(FileSystemStorage):
    def _save(self, name, content):
        from .crypto import encrypt_bytes
        content.seek(0) if hasattr(content, "seek") else None
        data = content.read()
        return super()._save(name, ContentFile(encrypt_bytes(data)))

    def _open(self, name, mode="rb"):
        from .crypto import decrypt_bytes
        with super()._open(name, "rb") as fh:
            data = fh.read()
        f = ContentFile(decrypt_bytes(data), name=name)
        return f

    def url(self, name):  # never expose raw files through MEDIA_URL; served by permission-checked views
        raise NotImplementedError("Encrypted files are served through application views")
