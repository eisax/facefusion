import os
import tempfile

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from facefusion import logger, state_manager


async def upload_source(request : Request) -> JSONResponse:
	form = await request.form()
	file = form.get('file')

	if not file:
		return JSONResponse({'message': 'No file provided'}, status_code = HTTP_400_BAD_REQUEST)

	with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as temp_file:
		content = await file.read()
		temp_file.write(content)
		source_path = temp_file.name

	state_manager.set_item('source_paths', [source_path])
	logger.debug(f'Source uploaded and set to: {source_path}', __name__)

	return JSONResponse({'message': 'Source uploaded', 'path': source_path}, status_code = HTTP_200_OK)


async def upload_target(request : Request) -> JSONResponse:
	form = await request.form()
	file = form.get('file')

	if not file:
		return JSONResponse({'message': 'No file provided'}, status_code = HTTP_400_BAD_REQUEST)

	filename = file.filename
	suffix = '.mp4' if filename and filename.endswith('.mp4') else '.jpg'

	with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
		content = await file.read()
		temp_file.write(content)
		target_path = temp_file.name

	state_manager.set_item('target_path', target_path)

	return JSONResponse({'message': 'Target uploaded', 'path': target_path}, status_code = HTTP_200_OK)
