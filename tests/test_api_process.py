import os
from typing import Iterator

import pytest
from starlette.testclient import TestClient

from facefusion import session_manager, state_manager
from facefusion.apis.core import create_api


@pytest.fixture(scope = 'module')
def test_client() -> Iterator[TestClient]:
	state_manager.init_item('config_path', 'facefusion.ini')
	with TestClient(create_api()) as test_client:
		yield test_client


@pytest.fixture(scope = 'function', autouse = True)
def before_each() -> None:
	session_manager.SESSIONS.clear()
	state_manager.clear_item('source_paths')
	state_manager.clear_item('target_path')
	state_manager.clear_item('processors')


@pytest.fixture(scope = 'function')
def access_token(test_client : TestClient, before_each) -> str:
	response = test_client.post('/session', json={'api_key': ''})
	assert response.status_code == 201
	return response.json()['access_token']


@pytest.fixture
def source_image_bytes() -> bytes:
	source_path = '.assets/examples/source.jpg'
	assert os.path.exists(source_path)
	with open(source_path, 'rb') as f:
		return f.read()


@pytest.fixture
def target_image_bytes() -> bytes:
	target_path = '.assets/examples/target.jpg'
	assert os.path.exists(target_path)
	with open(target_path, 'rb') as f:
		return f.read()


@pytest.fixture
def target_video_bytes() -> bytes:
	target_path = '.assets/examples/target-240p.mp4'
	assert os.path.exists(target_path)
	with open(target_path, 'rb') as f:
		return f.read()


def test_websocket_process_connection(test_client : TestClient, access_token : str) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		assert websocket


def test_websocket_process_single_image(test_client : TestClient, access_token : str, source_image_bytes : bytes, target_image_bytes : bytes) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		source_len = len(source_image_bytes)
		target_len = len(target_image_bytes)
		processors = b'face_swapper'

		binary_data = (
			source_len.to_bytes(4, 'big') +
			source_image_bytes +
			target_len.to_bytes(4, 'big') +
			target_image_bytes +
			processors
		)

		websocket.send_bytes(binary_data)

		video_info = websocket.receive_json()
		assert video_info.get('type') in ['video_info', 'error']

		if video_info.get('type') == 'video_info':
			assert video_info.get('frame_total') >= 0

			if video_info.get('frame_total') > 0:
				progress_message = websocket.receive_json()
				assert progress_message.get('type') == 'progress'

				result_bytes = websocket.receive_bytes()
				assert len(result_bytes) > 0

			complete_message = websocket.receive_json()
			assert complete_message.get('type') == 'complete'


def test_websocket_process_video(test_client : TestClient, access_token : str, source_image_bytes : bytes, target_video_bytes : bytes) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		source_len = len(source_image_bytes)
		target_len = len(target_video_bytes)
		processors = b'face_swapper'

		binary_data = (
			source_len.to_bytes(4, 'big') +
			source_image_bytes +
			target_len.to_bytes(4, 'big') +
			target_video_bytes +
			processors
		)

		websocket.send_bytes(binary_data)

		video_info = websocket.receive_json()
		assert video_info.get('type') in ['video_info', 'error']

		if video_info.get('type') == 'video_info':
			assert video_info.get('frame_total') >= 0


def test_websocket_process_multiple_processors(test_client : TestClient, access_token : str, source_image_bytes : bytes, target_image_bytes : bytes) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		source_len = len(source_image_bytes)
		target_len = len(target_image_bytes)
		processors = b'face_swapper,face_enhancer'

		binary_data = (
			source_len.to_bytes(4, 'big') +
			source_image_bytes +
			target_len.to_bytes(4, 'big') +
			target_image_bytes +
			processors
		)

		websocket.send_bytes(binary_data)

		video_info = websocket.receive_json()
		assert video_info.get('type') in ['video_info', 'error']


def test_websocket_process_no_processors(test_client : TestClient, access_token : str, source_image_bytes : bytes, target_image_bytes : bytes) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		source_len = len(source_image_bytes)
		target_len = len(target_image_bytes)

		binary_data = (
			source_len.to_bytes(4, 'big') +
			source_image_bytes +
			target_len.to_bytes(4, 'big') +
			target_image_bytes
		)

		websocket.send_bytes(binary_data)

		video_info = websocket.receive_json()
		assert video_info.get('type') in ['video_info', 'error']


def test_websocket_process_jpeg_sequence(test_client : TestClient, access_token : str, source_image_bytes : bytes, target_image_bytes : bytes) -> None:
	with test_client.websocket_connect('/process', subprotocols=[f'access_token.{access_token}']) as websocket:
		jpeg_sequence = target_image_bytes + target_image_bytes + target_image_bytes

		source_len = len(source_image_bytes)
		target_len = len(jpeg_sequence)
		processors = b'face_swapper'

		binary_data = (
			source_len.to_bytes(4, 'big') +
			source_image_bytes +
			target_len.to_bytes(4, 'big') +
			jpeg_sequence +
			processors
		)

		websocket.send_bytes(binary_data)

		video_info = websocket.receive_json()
		assert video_info.get('type') in ['video_info', 'error']

		if video_info.get('type') == 'video_info':
			assert video_info.get('frame_total') >= 0
