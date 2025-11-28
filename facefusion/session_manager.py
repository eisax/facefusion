import os
import secrets
import threading
from datetime import datetime, timedelta
from typing import Dict, Optional

from facefusion.types import ApiSession, CliSession, ProcessId, Session, SessionId, Token

SESSIONS : Dict[SessionId, Session] = {}
SESSIONS_LOCK = threading.Lock()


def create_session(session_id : SessionId) -> None:
	with SESSIONS_LOCK:
		if session_id not in SESSIONS:
			SESSIONS[session_id] = {}

		session = SESSIONS[session_id]

		session['api'] =\
		{
			'access_token': secrets.token_urlsafe(64),
			'refresh_token': secrets.token_urlsafe(64),
			'created_at': datetime.now(),
			'expires_at': datetime.now() + timedelta(minutes = 10)
		}

		if 'cli' not in session:
			session['cli'] =\
			{
				'process_id': os.getpid(),
				'created_at': datetime.now()
			}


def get_session(session_id : SessionId) -> Optional[Session]:
	return SESSIONS.get(session_id)


def get_api_session(session_id : SessionId) -> Optional[ApiSession]:
	session = SESSIONS.get(session_id)
	return session.get('api') if session else None


def get_cli_session(session_id : SessionId) -> Optional[CliSession]:
	session = SESSIONS.get(session_id)
	return session.get('cli') if session else None


def find_api_session_id(access_token : Token) -> Optional[SessionId]:
	for session_id, session in SESSIONS.items():
		api_data = session.get('api')
		if api_data and api_data.get('access_token') == access_token:
			return session_id
	return None


def find_cli_session_id(process_id : ProcessId) -> Optional[SessionId]:
	for session_id, session in SESSIONS.items():
		cli_data = session.get('cli')
		if cli_data and cli_data.get('process_id') == process_id:
			return session_id
	return None


def validate_api_session(session_id : SessionId) -> bool:
	api_data = get_api_session(session_id)

	if api_data:
		return datetime.now() <= api_data.get('expires_at')
	return False


def clear_session(session_id : SessionId) -> None:
	with SESSIONS_LOCK:
		if session_id in SESSIONS:
			del SESSIONS[session_id]
