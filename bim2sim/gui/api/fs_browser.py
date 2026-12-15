"""
Folder/file browser API for the frontend.

A browser cannot show a native folder dialog that returns a full path, but
the GUI server runs on the user's own machine, so it can list the file
system itself. The frontend uses this for a small picker dialog (project
folder, IFC file, weather file, working directory).

GET  /api/fs/list?path=<dir>&files=.ifc,.ifcxml
        Subfolders of <dir> (and files with the given extensions).
        Without a path: the starting points (drives, home, ...).
POST /api/fs/mkdir   {path, name}    Create a new subfolder.

Only meaningful for the local-tool case (server and user on one machine).
"""

import logging
import os
import string
import sys
from pathlib import Path

from flask import jsonify, request

from . import api_bp

logger = logging.getLogger(__name__)

MAX_ENTRIES = 1500


def _roots() -> list:
    """Starting points: drives on Windows, / and home elsewhere."""
    roots = []
    home = Path.home()
    roots.append({'name': 'Home', 'path': str(home)})

    try:
        from bim2sim.gui.api.global_settings import get_workspace_dir
        workspace = get_workspace_dir()
        if workspace and workspace.exists():
            roots.append({'name': 'Working directory', 'path': str(workspace)})
    except Exception:
        pass

    if sys.platform.startswith('win'):
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if os.path.exists(drive):
                roots.append({'name': drive, 'path': drive})
    else:
        roots.append({'name': '/', 'path': '/'})
    return roots


@api_bp.route('/fs/list', methods=['GET'])
def fs_list():
    """List subfolders (and optionally files) of a directory."""
    raw_path = (request.args.get('path') or '').strip()
    extensions = [
        e.strip().lower() for e in (request.args.get('files') or '').split(',')
        if e.strip()
    ]

    if not raw_path:
        return jsonify({'path': '', 'parent': None, 'entries': [],
                        'roots': _roots()})

    try:
        path = Path(raw_path).expanduser()
        # A file path (or a path that does not exist yet): start at the
        # nearest existing folder
        while not path.is_dir() and path != path.parent:
            path = path.parent
        if not path.is_dir():
            return jsonify({'path': '', 'parent': None, 'entries': [],
                            'roots': _roots()})

        entries = []
        truncated = False
        try:
            with os.scandir(path) as it:
                for entry in it:
                    if entry.name.startswith('.'):
                        continue
                    try:
                        is_dir = entry.is_dir()
                    except OSError:
                        continue
                    if is_dir:
                        entries.append({'name': entry.name,
                                        'path': entry.path, 'is_dir': True})
                    elif extensions and ('*' in extensions or
                                         entry.name.lower().endswith(
                                             tuple(extensions))):
                        entries.append({'name': entry.name,
                                        'path': entry.path, 'is_dir': False})
                    if len(entries) >= MAX_ENTRIES:
                        truncated = True
                        break
        except PermissionError:
            return jsonify({
                'path': str(path),
                'parent': str(path.parent) if path.parent != path else None,
                'entries': [], 'roots': _roots(),
                'error': 'No permission to read this folder'
            })

        entries.sort(key=lambda e: (not e['is_dir'], e['name'].lower()))
        return jsonify({
            'path': str(path),
            'parent': str(path.parent) if path.parent != path else None,
            'entries': entries,
            'roots': _roots(),
            'truncated': truncated,
        })
    except Exception as e:
        logger.error(f"Error listing {raw_path}: {e}")
        return jsonify({'error': str(e)}), 500


@api_bp.route('/fs/mkdir', methods=['POST'])
def fs_mkdir():
    """Create a subfolder inside an existing folder."""
    try:
        data = request.get_json() or {}
        parent = Path(str(data.get('path', '')).strip()).expanduser()
        name = str(data.get('name', '')).strip()

        if not parent.is_dir():
            return jsonify({'error': 'Parent folder does not exist'}), 400
        if (not name or name in ('.', '..')
                or any(sep in name for sep in ('/', '\\'))):
            return jsonify({'error': 'Invalid folder name'}), 400

        new_dir = parent / name
        new_dir.mkdir(exist_ok=True)
        return jsonify({'path': str(new_dir)})
    except Exception as e:
        logger.error(f"Error creating folder: {e}")
        return jsonify({'error': str(e)}), 500