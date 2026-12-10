"""
SPDX-FileCopyrightText: 2026 Nextcloud GmbH and Nextcloud contributors
SPDX-License-Identifier: AGPL-3.0-or-later
"""

import os
import tempfile


def directory_of(path):
    return os.path.dirname(os.path.abspath(path))


def temporary_prefix(path):
    """The name prefix of the temporary files that replace_file writes next to the file."""
    return f".{os.path.basename(path)}."


def replace_file(path, content, mtime=None):
    """Replaces the file in one step, so a reader gets either the old or the new file, never a part of one."""
    file = tempfile.NamedTemporaryFile(dir=directory_of(path), prefix=temporary_prefix(path), delete=False)
    try:
        with file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(file.name, 0o644)
        if mtime is not None:
            os.utime(file.name, (mtime, mtime))
        os.replace(file.name, path)
    except BaseException:
        os.unlink(file.name)
        raise
