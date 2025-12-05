import tempfile

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from facefusion import logger, state_manager


async def upload_source(request : Request) -> JSONResponse:
	form = await request.form()
	files = form.getlist('file')

	if not files:
		return JSONResponse({'message': 'No file provided'}, status_code = HTTP_400_BAD_REQUEST)

	source_paths = []
	for file in files:
		with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as temp_file:
			content = await file.read()
			temp_file.write(content)
			source_paths.append(temp_file.name)

	state_manager.set_item('source_paths', source_paths)
	logger.debug(f'Source(s) uploaded and set to: {source_paths}', __name__)

	return JSONResponse({'message': f'{len(source_paths)} source(s) uploaded', 'paths': source_paths}, status_code = HTTP_200_OK)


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
