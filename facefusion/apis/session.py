import os
import secrets
from typing import Optional

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_201_CREATED, HTTP_401_UNAUTHORIZED, HTTP_426_UPGRADE_REQUIRED
from starlette.types import ASGIApp, Receive, Scope, Send

from facefusion import app_context, session_manager, state_manager, translator
from facefusion.types import Token


async def create_session(request : Request) -> JSONResponse:
	body = await request.json()

	if not body.get('api_key') or body.get('api_key') == os.getenv('FACEFUSION_API_KEY'):
		current_session_id = secrets.token_urlsafe(16)
		session_manager.create_session(current_session_id)
		state_manager.init_session_state(current_session_id, 'api')
		api_session = session_manager.get_api_session(current_session_id)

		return JSONResponse(
		{
			'access_token': api_session.get('access_token'),
			'refresh_token': api_session.get('refresh_token')
		}, status_code = HTTP_201_CREATED)

	return JSONResponse(
	{
		'message': translator.get('something_went_wrong', __package__)
	}, status_code = HTTP_401_UNAUTHORIZED)


async def get_session(request : Request) -> JSONResponse:
	access_token = extract_access_token(request.headers)

	if access_token:
		session_id = session_manager.find_api_session_id(access_token)

		if session_id:
			api_session = session_manager.get_api_session(session_id)

			return JSONResponse(
			{
				'access_token': api_session.get('access_token'),
				'refresh_token': api_session.get('refresh_token'),
				'created_at': api_session.get('created_at').isoformat(),
				'expires_at': api_session.get('expires_at').isoformat()
			}, status_code = HTTP_200_OK)

	return JSONResponse(
	{
		'message': translator.get('something_went_wrong', __package__)
	}, status_code = HTTP_401_UNAUTHORIZED)


async def refresh_session(request : Request) -> JSONResponse:
	body = await request.json()

	for current_session_id, session in session_manager.SESSIONS.items():
		api_session = session.get('api')
		if api_session and api_session.get('refresh_token') == body.get('refresh_token'):
			session_manager.create_session(current_session_id)
			api_session = session_manager.get_api_session(current_session_id)

			return JSONResponse(
			{
				'access_token': api_session.get('access_token'),
				'refresh_token': api_session.get('refresh_token')
			}, status_code = HTTP_200_OK)

	return JSONResponse(
	{
		'message': translator.get('something_went_wrong', __package__)
	}, status_code = HTTP_401_UNAUTHORIZED)


async def destroy_session(request : Request) -> JSONResponse:
	access_token = extract_access_token(request.headers)

	if access_token:
		session_id = session_manager.find_api_session_id(access_token)

		if session_id:
			state_manager.clear_context_state(session_id)
			session_manager.clear_session(session_id)

			return JSONResponse(
			{
				'message': translator.get('ok', __package__)
			}, status_code = HTTP_200_OK)

	return JSONResponse(
	{
		'message': translator.get('something_went_wrong', __package__)
	}, status_code = HTTP_401_UNAUTHORIZED)


def create_session_guard(app : ASGIApp) -> ASGIApp:
	async def middleware(scope : Scope, receive : Receive, send : Send) -> None:
		access_token = extract_access_token(Headers(scope = scope))

		if access_token:
			found_session_id = session_manager.find_api_session_id(access_token)

			if found_session_id:
				if session_manager.validate_api_session(found_session_id):
					app_context.set_context(found_session_id, 'api')
					return await app(scope, receive, send)

				response = JSONResponse(
				{
					'message': translator.get('invalid_access_token', __package__)
				}, status_code = HTTP_426_UPGRADE_REQUIRED)

				return await response(scope, receive, send)

		response = JSONResponse(
		{
			'message': translator.get('invalid_access_token', __package__)
		}, status_code = HTTP_401_UNAUTHORIZED)

		return await response(scope, receive, send)

	return middleware


def extract_access_token(headers : Headers) -> Optional[Token]:
	auth_header = headers.get('Authorization')

	if auth_header:
		auth_prefix, _, access_token = auth_header.partition(' ')

		if auth_prefix.lower() == 'bearer' and access_token:
			return access_token

	return None
