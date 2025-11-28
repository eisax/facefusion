from typing import Union

import pytest

from facefusion import app_context
from facefusion.processors.types import ProcessorState
from facefusion.state_manager import STATE_STORAGE, get_item, init_item, set_item
from facefusion.types import AppContext, State


def get_state_for_context(session_id : str, context : AppContext) -> Union[State, ProcessorState]:
	if session_id in STATE_STORAGE and context in STATE_STORAGE[session_id]:
		return STATE_STORAGE[session_id][context]
	return {} # type: ignore[return-value]


def clear_state(session_id : str, context : AppContext) -> None:
	if session_id not in STATE_STORAGE:
		STATE_STORAGE[session_id] = {}
	STATE_STORAGE[session_id][context] = {} #type:ignore[typeddict-item]


@pytest.fixture(scope = 'function', autouse = True)
def before_each() -> None:
	app_context.set_context('default', 'cli')
	clear_state('default', 'cli')
	clear_state('default', 'api')


def test_init_item() -> None:
	app_context.set_context('default', 'cli')
	init_item('video_memory_strategy', 'tolerant')

	assert get_state_for_context('default', 'cli').get('video_memory_strategy') == 'tolerant'
	assert get_state_for_context('default', 'api').get('video_memory_strategy') == 'tolerant'


def test_get_item_and_set_item() -> None:
	app_context.set_context('default', 'cli')
	set_item('video_memory_strategy', 'tolerant')

	assert get_item('video_memory_strategy') == 'tolerant'
	assert get_state_for_context('default', 'api').get('video_memory_strategy') is None
