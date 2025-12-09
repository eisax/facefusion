from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Route, WebSocketRoute

from facefusion.apis.choices import get_choices
from facefusion.apis.devices import websocket_devices
from facefusion.apis.ping import websocket_ping
from facefusion.apis.process import webrtc_offer, webrtc_stream_offer, websocket_process
from facefusion.apis.session import create_session, create_session_guard, destroy_session, get_session, refresh_session
from facefusion.apis.state import get_state, set_state
from facefusion.apis.stream import stream_target, download_target
from facefusion.apis.system import websocket_system
from facefusion.apis.upload import upload_source, upload_target
from facefusion.apis.timeline import get_timeline


def create_api() -> Starlette:
	session_guard = Middleware(create_session_guard)
	routes =\
	[
		Route('/session', create_session, methods = [ 'POST' ]),
		Route('/session', get_session, methods = [ 'GET' ], middleware = [ session_guard ]),
		Route('/session', refresh_session, methods = [ 'PUT' ]),
		Route('/session', destroy_session, methods = [ 'DELETE' ], middleware = [ session_guard ]),
		Route('/choices', get_choices, methods = [ 'GET' ], middleware = [ session_guard ]),
		Route('/state', get_state, methods = [ 'GET' ], middleware = [ session_guard ]),
		Route('/state', set_state, methods = [ 'PUT' ], middleware = [ session_guard ]),
		Route('/upload/source', upload_source, methods = [ 'POST' ], middleware = [ session_guard ]),
		Route('/upload/target', upload_target, methods = [ 'POST' ], middleware = [ session_guard ]),
		Route('/stream/target', stream_target, methods = [ 'POST' ], middleware = [ session_guard ]),
		Route('/download/target', download_target, methods = [ 'POST' ], middleware = [ session_guard ]),
		Route('/timeline/{count:int}', get_timeline, methods = [ 'GET' ], middleware = [ session_guard ]),
		Route('/webrtc/offer', webrtc_offer, methods = [ 'POST' ], middleware = [ session_guard ]),
		Route('/stream/webrtc/offer', webrtc_stream_offer, methods = [ 'POST' ], middleware = [ session_guard ]),
		WebSocketRoute('/devices', websocket_devices, middleware = [ session_guard ]),
		WebSocketRoute('/system', websocket_system, middleware = [ session_guard ]),
		WebSocketRoute('/ping', websocket_ping, middleware = [ session_guard ]),
		WebSocketRoute('/process', websocket_process, middleware = [ session_guard ])
	]

	api = Starlette(routes = routes)
	api.add_middleware(CORSMiddleware, allow_origins = [ '*' ], allow_methods = [ '*' ], allow_headers = [ '*' ])

	return api
