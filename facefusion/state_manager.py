import os
from typing import Any, Dict, Optional, Union

from facefusion import session_id
from facefusion.app_context import detect_app_context
from facefusion.processors.types import ProcessorState, ProcessorStateKey, ProcessorStateSet
from facefusion.types import AppContext, Args, SessionId, State, StateKey, StateSet

STATE_SET : Dict[SessionId, Union[StateSet, ProcessorStateSet]] = {}


def get_session_id() -> Optional[SessionId]:
	from facefusion import session_manager

	app_context = detect_app_context()

	if app_context == 'api':
		return session_id.get_session_id()

	if app_context == 'cli':
		process_id = os.getpid()
		return session_manager.find_cli_session_id(process_id)

	return None


def get_state() -> Union[State, ProcessorState]:
	app_context = detect_app_context()
	found_session_id = get_session_id()

	if found_session_id and found_session_id in STATE_SET:
		return STATE_SET[found_session_id].get(app_context) # type: ignore[return-value]

	return {} # type: ignore[return-value]


def collect_state(args : Args) -> Union[State, ProcessorState]:
	state =\
	{
		key: get_item(key) for key in args #type:ignore[arg-type]
	}
	return state #type:ignore[return-value]


def init_item(key : Union[StateKey, ProcessorStateKey], value : Any) -> None:
	from facefusion import session_manager

	process_id = os.getpid()
	found_session_id = session_manager.find_cli_session_id(process_id)

	if found_session_id:
		if found_session_id not in STATE_SET:
			STATE_SET[found_session_id] =\
			{
				'api': {}, # type: ignore[assignment]
				'cli': {} # type: ignore[assignment]
			}

		STATE_SET[found_session_id]['api'][key] = value # type: ignore[literal-required]
		STATE_SET[found_session_id]['cli'][key] = value # type: ignore[literal-required]


def get_item(key : Union[StateKey, ProcessorStateKey]) -> Any:
	return get_state().get(key) #type:ignore[literal-required]


def set_item(key : Union[StateKey, ProcessorStateKey], value : Any) -> None:
	app_context = detect_app_context()
	found_session_id = get_session_id()

	if found_session_id and found_session_id in STATE_SET:
		STATE_SET[found_session_id][app_context][key] = value # type: ignore[literal-required]


def clear_item(key : Union[StateKey, ProcessorStateKey]) -> None:
	set_item(key, None)


def init_session_state(found_session_id : SessionId, app_context : AppContext) -> None:
	if found_session_id not in STATE_SET:
		STATE_SET[found_session_id] =\
		{
			'api': {}, # type: ignore[assignment]
			'cli': {} # type: ignore[assignment]
		}


def clear_context_state(found_session_id : SessionId) -> None:
	if found_session_id in STATE_SET:
		del STATE_SET[found_session_id]


def get_jobs_path() -> str:
	from facefusion import session_manager

	app_context = detect_app_context()

	if app_context == 'cli':
		process_id = os.getpid()
		found_session_id = session_manager.find_cli_session_id(process_id)

		if found_session_id:
			return os.path.join('.jobs', found_session_id)

	if app_context == 'api':
		return '.jobs'

	return '.jobs'
