import secrets
from datetime import datetime, timedelta

from facefusion import session_manager


def test_create_and_get_session() -> None:
	session_id = secrets.token_urlsafe(16)
	session_manager.create_session(session_id)
	session = session_manager.get_session(session_id)

	assert session is not None
	assert 'api' in session
	assert 'cli' in session


def test_validate_session() -> None:
	session_id = secrets.token_urlsafe(16)
	session_manager.create_session(session_id)

	assert session_manager.validate_api_session(session_id) is True

	api_session = session_manager.get_api_session(session_id)
	api_session['expires_at'] = datetime.now() - timedelta(hours = 1)

	assert session_manager.validate_api_session(session_id) is False


def test_clear_session() -> None:
	session_id = secrets.token_urlsafe(16)
	session_manager.create_session(session_id)

	assert session_manager.validate_api_session(session_id) is True

	session_manager.clear_session(session_id)

	assert session_manager.get_session(session_id) is None
