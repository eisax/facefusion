import asyncio
from typing import Optional

from starlette.datastructures import Headers
from starlette.websockets import WebSocket, WebSocketDisconnect

from facefusion import state_manager
from facefusion.execution import detect_execution_devices
from facefusion.system import detect_system_info


async def websocket_metrics(websocket : WebSocket) -> None:
	subprotocol = get_requested_subprotocol(websocket)
	await websocket.accept(subprotocol = subprotocol)

	try:
		while True:
			temp_path = state_manager.get_temp_path()
			execution_devices = detect_execution_devices()
			system_info = detect_system_info(temp_path)
			metrics =\
			{
				'devices': execution_devices,
				'system': system_info
			}
			await websocket.send_json(metrics)
			await asyncio.sleep(100000)

	except (WebSocketDisconnect, Exception):
		pass


def get_requested_subprotocol(websocket : WebSocket) -> Optional[str]:
	headers = Headers(scope = websocket.scope)
	protocol_header = headers.get('Sec-WebSocket-Protocol')

	if protocol_header:
		protocol, _, _ = protocol_header.partition(',')
		return protocol.strip()

	return None
