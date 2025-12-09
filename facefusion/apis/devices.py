import asyncio
from typing import Optional

from starlette.datastructures import Headers
from starlette.websockets import WebSocket, WebSocketDisconnect

from facefusion.execution import detect_execution_devices


async def websocket_devices(websocket : WebSocket) -> None:
	subprotocol = get_requested_subprotocol(websocket)
	await websocket.accept(subprotocol = subprotocol)

	try:
		while True:
			execution_devices = detect_execution_devices()
			await websocket.send_json(execution_devices)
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
