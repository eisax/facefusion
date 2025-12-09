import asyncio
from typing import Optional

from starlette.datastructures import Headers
from starlette.websockets import WebSocket, WebSocketDisconnect

from facefusion import state_manager
from facefusion.system import detect_system_info


async def websocket_system(websocket : WebSocket) -> None:
	subprotocol = get_requested_subprotocol(websocket)
	await websocket.accept(subprotocol = subprotocol)

	try:
		while True:
			temp_path = state_manager.get_temp_path()
			system_info = detect_system_info(temp_path)
			await websocket.send_json(system_info)
			await asyncio.sleep(1)

	except (WebSocketDisconnect, Exception):
		pass


def get_requested_subprotocol(websocket : WebSocket) -> Optional[str]:
	headers = Headers(scope = websocket.scope)
	protocol_header = headers.get('Sec-WebSocket-Protocol')

	if protocol_header:
		protocol, _, _ = protocol_header.partition(',')
		return protocol.strip()

	return None
