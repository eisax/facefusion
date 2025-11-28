import os
from typing import Any, Dict, Union

from facefusion import app_context
from facefusion.processors.types import ProcessorState, ProcessorStateKey
from facefusion.types import AppContext, Args, SessionId, State, StateKey

STATE_STORAGE : Dict[SessionId, Dict[AppContext, Union[State, ProcessorState]]] = {}


def get_state() -> Union[State, ProcessorState]:
	session_id = app_context.get_session_id()
	context = app_context.detect_app_context()

	if session_id not in STATE_STORAGE:
		STATE_STORAGE[session_id] = {}
	if context not in STATE_STORAGE[session_id]:
		STATE_STORAGE[session_id][context] = {} # type: ignore[assignment]

	return STATE_STORAGE[session_id][context]


def collect_state(args : Args) -> Union[State, ProcessorState]:
	state =\
	{
		key: get_item(key) for key in args #type:ignore[arg-type]
	}
	return state #type:ignore[return-value]


def init_item(key : Union[StateKey, ProcessorStateKey], value : Any) -> None:
	session_id = app_context.get_session_id()

	if session_id not in STATE_STORAGE:
		STATE_STORAGE[session_id] = {}
	if 'api' not in STATE_STORAGE[session_id]:
		STATE_STORAGE[session_id]['api'] = {} # type: ignore[assignment]
	if 'cli' not in STATE_STORAGE[session_id]:
		STATE_STORAGE[session_id]['cli'] = {} # type: ignore[assignment]

	STATE_STORAGE[session_id]['api'][key] = value # type: ignore[literal-required]
	STATE_STORAGE[session_id]['cli'][key] = value # type: ignore[literal-required]


def get_item(key : Union[StateKey, ProcessorStateKey]) -> Any:
	return get_state().get(key) #type:ignore[literal-required]


def set_item(key : Union[StateKey, ProcessorStateKey], value : Any) -> None:
	get_state()[key] = value # type: ignore[literal-required]


def clear_item(key : Union[StateKey, ProcessorStateKey]) -> None:
	set_item(key, None)


def init_session_state(found_session_id : SessionId, context : AppContext) -> None:
	if found_session_id not in STATE_STORAGE:
		STATE_STORAGE[found_session_id] = {}
	if context not in STATE_STORAGE[found_session_id]:
		if 'default' in STATE_STORAGE and context in STATE_STORAGE['default']:
			STATE_STORAGE[found_session_id][context] = STATE_STORAGE['default'][context].copy() # type: ignore[assignment]
		else:
			STATE_STORAGE[found_session_id][context] = {} # type: ignore[assignment]


def clear_context_state(found_session_id : SessionId) -> None:
	if found_session_id in STATE_STORAGE:
		del STATE_STORAGE[found_session_id]


def get_jobs_path() -> str:
	session_id = app_context.get_session_id()
	jobs_path = get_item('jobs_path')

	if jobs_path:
		return os.path.join(jobs_path, session_id)
	return '.jobs'


def get_temp_path() -> str:
	session_id = app_context.get_session_id()
	temp_path = get_item('temp_path')

	if temp_path:
		return os.path.join(temp_path, session_id)
	return '.temp'
