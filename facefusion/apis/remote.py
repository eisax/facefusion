import os
import tempfile
from typing import Any, Dict

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_500_INTERNAL_SERVER_ERROR, HTTP_201_CREATED
import yt_dlp

from facefusion import asset_store, logger


async def remote(request : Request) -> JSONResponse:
	body = await request.json()
	url = body.get('url')
	action = request.query_params.get('action')

	if not action:
		return JSONResponse({'message': 'No action provided. Must be "resolve" or "download"'}, status_code = HTTP_400_BAD_REQUEST)

	if action not in ['resolve', 'download']:
		return JSONResponse({'message': 'Invalid action. Must be "resolve" or "download"'}, status_code = HTTP_400_BAD_REQUEST)

	if not url:
		return JSONResponse({'message': 'No URL provided'}, status_code = HTTP_400_BAD_REQUEST)

	if not isinstance(url, str):
		return JSONResponse({'message': 'URL must be a string'}, status_code = HTTP_400_BAD_REQUEST)

	url = url.strip()

	if not url.startswith('http://') and not url.startswith('https://'):
		return JSONResponse({'message': 'URL must start with http:// or https://'}, status_code = HTTP_400_BAD_REQUEST)

	quality = body.get('quality', '720p')

	if quality not in ['360p', '480p', '720p', '1080p']:
		return JSONResponse({'message': 'Quality must be 360p, 480p, 720p, or 1080p'}, status_code = HTTP_400_BAD_REQUEST)

	if action == 'resolve':
		quality_map =\
		{
			'360p': 'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360]',
			'480p': 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]',
			'720p': 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]',
			'1080p': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]'
		}

		ydl_opts : Dict[str, Any] =\
		{
			'format': quality_map[quality],
			'quiet': True,
			'no_warnings': True
		}

		logger.info(f'Extracting stream URL from {url} at {quality}', __name__)

		try:
			ydl = yt_dlp.YoutubeDL(ydl_opts)
			info = ydl.extract_info(url, download = False)
		except Exception as e:
			logger.error(f'Failed to extract video information: {e}', __name__)
			return JSONResponse({'message': f'Failed to extract video information: {str(e)}'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		if not info:
			logger.error('Failed to extract video information', __name__)
			return JSONResponse({'message': 'Failed to extract video information'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		stream_url = info.get('url')

		if not stream_url:
			if 'requested_formats' in info and len(info['requested_formats']) > 0:
				stream_url = info['requested_formats'][0].get('url')
				logger.info('Using URL from requested_formats (video track)', __name__)
			elif 'formats' in info and len(info['formats']) > 0:
				for fmt in reversed(info['formats']):
					if fmt.get('url') and fmt.get('vcodec') != 'none':
						stream_url = fmt['url']
						logger.info(f'Using URL from format: {fmt.get("format_id")}', __name__)
						break

		if not stream_url:
			logger.error('No stream URL found in any format', __name__)
			logger.debug(f'Available keys in info: {list(info.keys())}', __name__)
			return JSONResponse({'message': 'No stream URL found'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		audio_url = None
		if 'requested_formats' in info and len(info['requested_formats']) > 1:
			audio_url = info['requested_formats'][1].get('url')
			if audio_url:
				logger.info('Found separate audio track URL', __name__)

		duration = info.get('duration')
		fps = info.get('fps')
		width = info.get('width')
		height = info.get('height')

		total_frames = None
		if duration and fps:
			total_frames = int(duration * fps)
			logger.info(f'Calculated total frames: {total_frames} ({duration}s * {fps} fps)', __name__)

		logger.info('Stream URL extracted', __name__)

		response_data =\
		{
			'message': 'Stream initialized',
			'mode': 'stream',
			'stream_url': stream_url,
			'audio_url': audio_url,
			'duration': duration,
			'fps': fps,
			'total_frames': total_frames,
			'width': width,
			'height': height
		}

		return JSONResponse(response_data, status_code = HTTP_200_OK)

	if action == 'download':
		quality_map =\
		{
			'360p': 'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360][ext=mp4]/best[height<=360]',
			'480p': 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480][ext=mp4]/best[height<=480]',
			'720p': 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]',
			'1080p': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]'
		}

		temp_dir = tempfile.gettempdir()
		output_path = os.path.join(temp_dir, 'facefusion_remote_%(id)s.%(ext)s')

		ydl_opts : Dict[str, Any] =\
		{
			'format': quality_map[quality],
			'outtmpl': output_path,
			'quiet': False,
			'no_warnings': False
		}

		logger.info(f'Downloading video from {url} at {quality}', __name__)

		ydl = yt_dlp.YoutubeDL(ydl_opts)
		info = ydl.extract_info(url, download = True)

		if not info:
			logger.error('Failed to download video', __name__)
			return JSONResponse({'message': 'Failed to download video'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		downloaded_file = ydl.prepare_filename(info)
		if not os.path.exists(downloaded_file):
			logger.error(f'Downloaded file not found: {downloaded_file}', __name__)
			return JSONResponse({'message': 'Downloaded file not found'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		duration = info.get('duration')
		fps = info.get('fps')
		width = info.get('width')
		height = info.get('height')

		total_frames = None
		if duration and fps:
			total_frames = int(duration * fps)
			logger.info(f'Calculated total frames: {total_frames} ({duration}s * {fps} fps)', __name__)

		filename = os.path.basename(downloaded_file)
		metadata =\
		{
			'frame_total': total_frames,
			'fps': fps,
			'resolution': (width, height) if width and height else None,
			'duration': duration
		}

		asset_id = asset_store.register('target', downloaded_file, filename, metadata)
		logger.info(f'Video downloaded and registered as asset {asset_id}', __name__)

		response_data =\
		{
			'message': 'Video downloaded and registered as asset',
			'asset_id': asset_id,
			'metadata':
			{
				'duration': duration,
				'fps': fps,
				'total_frames': total_frames,
				'width': width,
				'height': height
			}
		}

		return JSONResponse(response_data, status_code = HTTP_201_CREATED)
