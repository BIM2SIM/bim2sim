"""
Decision sets for the bim2sim GUI.

A decision set is a named collection of answers to bim2sim decisions,
stored per project as a JSON file:

    gui/data/decision_sets/<project_id>/<set_id>.json

Sets are created automatically from the decisions file bim2sim writes at
the end of every run (decisions.json on success, decisions_backup.json on
failure/abort), and can be edited, copied and deleted afterwards.

Only the file format of bim2sim (global_key -> {'value': ...}) is reused.
Applying a set to a running project is done by the GUI's own decision
handler, because bim2sim's DecisionHandler.handle(saved_decisions=...) is
all-or-nothing and raises if a single decision has no stored answer.

File layout:
    {
      "id": "20261125_103000_ab12cd34",
      "project_id": "project_xxx",
      "name": "Lauf vom 25.11.2026 10:30",
      "created_at": "...", "updated_at": "...",
      "source": {"type": "run", "run_id": "ab12cd34", "success": true},
      "bim2sim_version": "0.2.3",
      "decisions": {
        "<global_key>": {
          "value": ..., "question": "...", "type": "ListDecision",
          "options": [...], "origin": "run" | "manual"
        }
      }
    }
"""

import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / 'data' / 'decision_sets'

_ID_PATTERN = re.compile(r'^[A-Za-z0-9_\-]+$')


class DecisionSetError(Exception):
    """Invalid request on a decision set (bad id, unknown set, ...)."""


def _check_id(value: str, what: str) -> str:
    """Reject ids that could escape the data directory."""
    if not value or not _ID_PATTERN.match(value):
        raise DecisionSetError(f"Invalid {what}: {value!r}")
    return value


def _set_file(project_id: str, set_id: str,
              data_dir: Optional[Path] = None) -> Path:
    _check_id(project_id, 'project id')
    _check_id(set_id, 'set id')
    return (data_dir or DATA_DIR) / project_id / f"{set_id}.json"


def _bim2sim_version() -> Optional[str]:
    try:
        from importlib.metadata import version
        return version('bim2sim')
    except Exception:
        return None


def _now() -> str:
    return datetime.now().isoformat()


def _write(path: Path, data: Dict[str, Any]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=str)


def _read(path: Path) -> Dict[str, Any]:
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def read_bim2sim_decisions_file(path: Path) -> Dict[str, Any]:
    """Read a decisions.json written by bim2sim without using its load().

    bim2sim's own load() can fail on a version mismatch; here the file is
    only read, so the stored bim2sim version is kept for a later warning.

    Returns:
        {'version': str|None, 'decisions': {global_key: {'value': ...}}}
    """
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise DecisionSetError(f"Unexpected format in {path}")
    if 'decisions' in data:
        decisions = data.get('decisions') or {}
    else:
        # bim2sim 'version 0' files are a plain {key: value} mapping
        decisions = {k: {'value': v} for k, v in data.items()}
    return {'version': data.get('version'), 'decisions': decisions}


def _next_seq(decisions: Dict[str, Any]) -> int:
    """Next free position in the order of a set's decisions."""
    seqs = [e.get('seq', -1) for e in decisions.values()
            if isinstance(e, dict)]
    return max(seqs, default=-1) + 1


def run_set_id(started_at: str, run_id: str) -> str:
    """Deterministic id of the set belonging to a run.

    Derived from the run's start time and id, so it can be found again
    (e.g. when a run is stopped) without storing it anywhere first.
    """
    try:
        started = datetime.fromisoformat(started_at)
    except Exception:
        started = datetime.now()
    return f"{started:%Y%m%d_%H%M%S}_{run_id}"


def _new_run_set(project_id: str, run_id: str, started_at: str,
                 set_id: str) -> Dict[str, Any]:
    try:
        started = datetime.fromisoformat(started_at)
    except Exception:
        started = datetime.now()
    return {
        'id': set_id,
        'project_id': project_id,
        'name': f"Lauf vom {started:%d.%m.%Y %H:%M}",
        'created_at': started.isoformat(),
        'updated_at': _now(),
        'source': {'type': 'run', 'run_id': run_id, 'state': 'running'},
        'bim2sim_version': _bim2sim_version(),
        'decisions': {},
    }


def upsert_run_progress(project_id: str, run_id: str, started_at: str,
                        entries: Dict[str, Dict[str, Any]],
                        state: str = 'running',
                        data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Save the answers given so far in a run (called after every bunch).

    This is what keeps the progress of a run that never finishes: stopped
    by the user, failed, or interrupted by a server restart. The set is
    created with the first answers and updated afterwards.

    Args:
        entries: {global_key: {'value', 'question', 'type', 'options',
            'origin', ...}} for everything answered in this run so far.
            Entries a user edited by hand in the meantime are kept.
    """
    set_id = run_set_id(started_at, run_id)
    path = _set_file(project_id, set_id, data_dir)
    data = _read(path) if path.is_file() else _new_run_set(
        project_id, run_id, started_at, set_id)

    decisions = data.setdefault('decisions', {})
    for key, entry in entries.items():
        if decisions.get(key, {}).get('origin') == 'manual':
            continue
        decisions[key] = entry
    data['source']['state'] = state
    data['updated_at'] = _now()
    _write(path, data)
    logger.info("Saved decision progress of run %s: %d answers (%s)",
                run_id, len(decisions), path)
    return data


def finalize_run_set(project_id: str, run_id: str, started_at: str,
                     project_path: Optional[Path], state: str,
                     meta: Optional[Dict[str, Dict[str, Any]]] = None,
                     data_dir: Optional[Path] = None
                     ) -> Optional[Dict[str, Any]]:
    """Complete the set of a run when the run ends.

    Merges bim2sim's own decisions file (decisions.json after success,
    decisions_backup.json otherwise) into the progress saved during the
    run. The file is authoritative for values (it carries units and
    checksums); question, type and options come from the progress or from
    the handler's meta.

    Args:
        state: 'completed', 'failed' or 'stopped'.

    Returns:
        The stored set, or None if the run produced no decisions at all.
    """
    set_id = run_set_id(started_at, run_id)
    path = _set_file(project_id, set_id, data_dir)
    data = _read(path) if path.is_file() else None

    file_entries: Dict[str, Any] = {}
    source_file = None
    if project_path:
        candidates = ['decisions.json', 'decisions_backup.json']
        if state != 'completed':
            candidates.reverse()
        source_file = next(
            (Path(project_path) / c for c in candidates
             if (Path(project_path) / c).is_file()), None)
        if source_file is not None:
            try:
                file_entries = read_bim2sim_decisions_file(
                    source_file)['decisions']
            except Exception as e:
                logger.warning("Could not read %s: %s", source_file, e)
                source_file = None

    if data is None and not file_entries:
        logger.info("Run %s left no decisions, no set created", run_id)
        return None
    if data is None:
        data = _new_run_set(project_id, run_id, started_at, set_id)

    meta = meta or {}
    decisions = data.setdefault('decisions', {})
    for key, entry in file_entries.items():
        current = decisions.get(key, {})
        if current.get('origin') == 'manual':
            continue
        info = meta.get(key, {})
        item = {
            'value': entry.get('value') if isinstance(entry, dict) else entry,
            'question': current.get('question') or info.get('question'),
            'type': current.get('type') or info.get('type'),
            'origin': current.get('origin') or 'run',
            'seq': current.get('seq', _next_seq(decisions)),
        }
        options = current.get('options') or info.get('options')
        if options:
            item['options'] = options
        option_values = current.get('option_values') or info.get('option_values')
        if option_values:
            item['option_values'] = option_values
        if isinstance(entry, dict):
            for extra_key, extra_val in entry.items():
                if extra_key != 'value':
                    item[extra_key] = extra_val
        decisions[key] = item

    if not decisions:
        if path.is_file():
            path.unlink()
        return None

    data['source'].update({
        'state': state,
        'success': state == 'completed',
        'file': source_file.name if source_file else None,
    })
    if file_entries:
        data['bim2sim_version'] = (read_bim2sim_decisions_file(source_file)
                                   .get('version') or data['bim2sim_version'])
    data['updated_at'] = _now()
    _write(path, data)
    logger.info("Stored decision set %s (%d decisions, %s) for project %s",
                set_id, len(decisions), state, project_id)
    return data


def set_state(project_id: str, set_id: str, state: str,
              data_dir: Optional[Path] = None) -> bool:
    """Change the state recorded in a run's set (e.g. 'stopped')."""
    try:
        path = _set_file(project_id, set_id, data_dir)
        if not path.is_file():
            return False
        data = _read(path)
        data.setdefault('source', {})['state'] = state
        data['updated_at'] = _now()
        _write(path, data)
        return True
    except Exception as e:
        logger.warning("Could not update state of set %s: %s", set_id, e)
        return False


def latest_set_id(project_id: str,
                  data_dir: Optional[Path] = None) -> Optional[str]:
    """Id of the newest set of a project (by last update), or None."""
    sets = list_sets(project_id, data_dir)
    if not sets:
        return None
    return max(sets, key=lambda s: s.get('updated_at', ''))['id']


def list_sets(project_id: str,
              data_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """List the sets of a project, newest first, without their decisions."""
    _check_id(project_id, 'project id')
    folder = (data_dir or DATA_DIR) / project_id
    if not folder.is_dir():
        return []

    sets = []
    for path in folder.glob('*.json'):
        try:
            data = _read(path)
        except Exception as e:
            logger.warning("Could not read decision set %s: %s", path, e)
            continue
        summary = {k: v for k, v in data.items() if k != 'decisions'}
        summary['count'] = len(data.get('decisions', {}))
        sets.append(summary)
    sets.sort(key=lambda s: s.get('created_at', ''), reverse=True)
    return sets


def get_set(project_id: str, set_id: str,
            data_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Full set including decisions, or None if it does not exist."""
    path = _set_file(project_id, set_id, data_dir)
    if not path.is_file():
        return None
    return _read(path)


def _coerce_value(item_type: Optional[str], value: Any) -> Any:
    """Light type coercion for edited values (the form sends strings)."""
    if value is None or value == '':
        return None
    if item_type == 'RealDecision' and isinstance(value, str):
        return float(value.replace(',', '.'))
    if item_type == 'BoolDecision' and isinstance(value, str):
        return value.strip().lower() in ('true', '1', 'yes', 'ja')
    return value


def update_set(project_id: str, set_id: str,
               name: Optional[str] = None,
               values: Optional[Dict[str, Any]] = None,
               remove: Optional[List[str]] = None,
               data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Rename a set and/or change or remove single answers.

    Args:
        values: {global_key: new value}. Unknown keys are added as manual
            entries (without question), known ones are marked 'manual'.
        remove: global keys to delete from the set.
    """
    data = get_set(project_id, set_id, data_dir)
    if data is None:
        raise DecisionSetError(f"Decision set not found: {set_id}")

    if name is not None:
        name = name.strip()
        if not name:
            raise DecisionSetError("Name must not be empty")
        data['name'] = name

    decisions = data.setdefault('decisions', {})
    for key, value in (values or {}).items():
        entry = decisions.setdefault(key, {
            'value': None, 'question': None, 'type': None,
            'seq': _next_seq(decisions),
        })
        entry['value'] = _coerce_value(entry.get('type'), value)
        entry['origin'] = 'manual'
    for key in (remove or []):
        decisions.pop(key, None)

    data['updated_at'] = _now()
    _write(_set_file(project_id, set_id, data_dir), data)
    return data


def create_set(project_id: str, name: str,
               copy_from: Optional[str] = None,
               data_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Create an empty set, or a copy of an existing one."""
    name = (name or '').strip()
    if not name:
        raise DecisionSetError("Name must not be empty")

    decisions: Dict[str, Any] = {}
    version = _bim2sim_version()
    source: Dict[str, Any] = {'type': 'manual'}
    if copy_from:
        original = get_set(project_id, copy_from, data_dir)
        if original is None:
            raise DecisionSetError(f"Decision set not found: {copy_from}")
        decisions = original.get('decisions', {})
        version = original.get('bim2sim_version', version)
        source = {'type': 'copy', 'set_id': copy_from}

    now = _now()
    set_id = f"set_{uuid.uuid4().hex[:8]}"
    data = {
        'id': set_id,
        'project_id': project_id,
        'name': name,
        'created_at': now,
        'updated_at': now,
        'source': source,
        'bim2sim_version': version,
        'decisions': decisions,
    }
    _write(_set_file(project_id, set_id, data_dir), data)
    return data


def delete_set(project_id: str, set_id: str,
               data_dir: Optional[Path] = None) -> bool:
    path = _set_file(project_id, set_id, data_dir)
    if not path.is_file():
        return False
    path.unlink()
    logger.info("Deleted decision set %s of project %s", set_id, project_id)
    return True


def version_warning(data: Dict[str, Any]) -> Optional[str]:
    """Text if the set was stored with a different bim2sim version."""
    stored = data.get('bim2sim_version')
    current = _bim2sim_version()
    if stored and current and stored != current:
        return (f"Set wurde mit bim2sim {stored} gespeichert, installiert "
                f"ist {current}. Antworten werden einzeln geprueft, koennen "
                f"aber abweichen.")
    return None