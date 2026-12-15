"""
Decision set API endpoints.

GET    /api/projects/<id>/decision-sets              list (without answers)
POST   /api/projects/<id>/decision-sets              create {name, copy_from?}
GET    /api/projects/<id>/decision-sets/<set_id>     full set
PUT    /api/projects/<id>/decision-sets/<set_id>     {name?, values?, remove?}
DELETE /api/projects/<id>/decision-sets/<set_id>
"""

import logging
from flask import request, jsonify

from . import api_bp
from bim2sim.gui import decision_sets as sets

logger = logging.getLogger(__name__)


def _error(e: Exception, code: int = 400):
    return jsonify({'error': str(e)}), code


@api_bp.route('/projects/<project_id>/decision-sets', methods=['GET'])
def list_decision_sets(project_id):
    try:
        result = sets.list_sets(project_id)
        return jsonify({'decision_sets': result, 'count': len(result)})
    except sets.DecisionSetError as e:
        return _error(e)
    except Exception as e:
        logger.error(f"Error listing decision sets: {e}")
        return _error(e, 500)


@api_bp.route('/projects/<project_id>/decision-sets', methods=['POST'])
def create_decision_set(project_id):
    try:
        body = request.get_json(silent=True) or {}
        data = sets.create_set(project_id, body.get('name', ''),
                               copy_from=body.get('copy_from'))
        return jsonify(data), 201
    except sets.DecisionSetError as e:
        return _error(e)
    except Exception as e:
        logger.error(f"Error creating decision set: {e}")
        return _error(e, 500)


@api_bp.route('/projects/<project_id>/decision-sets/<set_id>',
              methods=['GET'])
def get_decision_set(project_id, set_id):
    try:
        data = sets.get_set(project_id, set_id)
        if data is None:
            return jsonify({'error': 'Decision set not found'}), 404
        data['warning'] = sets.version_warning(data)
        return jsonify(data)
    except sets.DecisionSetError as e:
        return _error(e)
    except Exception as e:
        logger.error(f"Error reading decision set: {e}")
        return _error(e, 500)


@api_bp.route('/projects/<project_id>/decision-sets/<set_id>',
              methods=['PUT'])
def update_decision_set(project_id, set_id):
    try:
        body = request.get_json(silent=True) or {}
        data = sets.update_set(
            project_id, set_id,
            name=body.get('name'),
            values=body.get('values'),
            remove=body.get('remove'))
        return jsonify(data)
    except sets.DecisionSetError as e:
        return _error(e, 404 if 'not found' in str(e) else 400)
    except Exception as e:
        logger.error(f"Error updating decision set: {e}")
        return _error(e, 500)


@api_bp.route('/projects/<project_id>/decision-sets/<set_id>',
              methods=['DELETE'])
def delete_decision_set(project_id, set_id):
    try:
        if not sets.delete_set(project_id, set_id):
            return jsonify({'error': 'Decision set not found'}), 404
        return jsonify({'success': True})
    except sets.DecisionSetError as e:
        return _error(e)
    except Exception as e:
        logger.error(f"Error deleting decision set: {e}")
        return _error(e, 500)