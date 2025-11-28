from contextvars import ContextVar

from facefusion.types import AppContext, SessionId

SESSION_ID : ContextVar[SessionId] = ContextVar('SESSION_ID', default = 'default')
APP_MODE : ContextVar[AppContext] = ContextVar('APP_MODE', default = 'cli')


def set_context(session_id : SessionId, app_mode : AppContext = 'cli') -> None:
	SESSION_ID.set(session_id)
	APP_MODE.set(app_mode)


def get_session_id() -> SessionId:
	return SESSION_ID.get()


def get_app_mode() -> AppContext:
	return APP_MODE.get()


def detect_app_context() -> AppContext:
	return APP_MODE.get()


def clear_context() -> None:
	SESSION_ID.set('default')
	APP_MODE.set('cli')
