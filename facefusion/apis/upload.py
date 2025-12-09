import tempfile

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from facefusion import logger, state_manager
from facefusion.vision import count_video_frame_total, detect_video_fps, detect_video_resolution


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

	if isinstance(file, str):
		return JSONResponse({'message': 'Expected file upload, got string. Use /stream/target for URLs'}, status_code = HTTP_400_BAD_REQUEST)

	if not hasattr(file, 'filename'):
		return JSONResponse({'message': 'Invalid file object'}, status_code = HTTP_400_BAD_REQUEST)

	filename = file.filename
	suffix = '.mp4' if filename and filename.endswith('.mp4') else '.jpg'

	with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
		content = await file.read()
		temp_file.write(content)
		target_path = temp_file.name

	state_manager.set_item('target_path', target_path)
	state_manager.set_item('is_remote_stream', False)

	response_data = {'message': 'Target uploaded', 'path': target_path}

	if suffix == '.mp4':
		frame_total = count_video_frame_total(target_path)
		fps = detect_video_fps(target_path)
		resolution = detect_video_resolution(target_path)
		response_data['video_info'] = {'frame_total': frame_total, 'fps': fps, 'resolution': resolution}
		logger.debug(f'Video metadata - frames: {frame_total}, fps: {fps}, resolution: {resolution}', __name__)

	return JSONResponse(response_data, status_code = HTTP_200_OK)
