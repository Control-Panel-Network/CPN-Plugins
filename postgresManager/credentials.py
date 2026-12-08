"""Private recoverable storage for the local PostgreSQL administrator login."""
import fcntl
import os
import secrets
import stat
import tempfile

from cryptography.fernet import Fernet


def _replace(path, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        directory = os.open(os.path.dirname(path), os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def admin_password(path, create=False):
    """Atomically upgrade legacy plaintext in place, never rotate on read failure."""
    directory = os.path.dirname(path)
    if not create and not os.path.exists(path):
        return ''
    os.makedirs(directory, mode=0o700, exist_ok=True)
    mode = os.stat(directory, follow_symlinks=False).st_mode
    if not stat.S_ISDIR(mode) or mode & 0o077:
        raise PermissionError('PostgreSQL credential directory must have mode 0700.')
    lock = os.open(path + '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock, 'rb+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            with open(path, 'rb') as current:
                data = current.read().strip()
            if not data:
                raise ValueError('Stored credential is empty.')
        except FileNotFoundError:
            if not create:
                return ''
            data = secrets.token_urlsafe(32).encode('ascii')
        encrypted = data.startswith(b'fernet:v1:')
        key_path = path + '.key'
        if not os.path.exists(key_path) and not encrypted:
            _replace(key_path, Fernet.generate_key())
        with open(key_path, 'rb') as key:
            cipher = Fernet(key.read())
        if encrypted:
            return cipher.decrypt(data[len(b'fernet:v1:'):]).decode('utf-8')
        password = data.decode('utf-8')
        _replace(path, b'fernet:v1:' + cipher.encrypt(data))
        return password
