import os
import tempfile
from typing import Any, Dict

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_500_INTERNAL_SERVER_ERROR
import yt_dlp

from facefusion import logger, state_manager


async def stream_target(request : Request) -> JSONResponse:
	body = await request.json()
	url = body.get('url')
	mode = body.get('mode', 'stream')
	quality = body.get('quality', '720p')

	if not url:
		return JSONResponse({'message': 'No URL provided'}, status_code = HTTP_400_BAD_REQUEST)

	if not isinstance(url, str):
		return JSONResponse({'message': 'URL must be a string'}, status_code = HTTP_400_BAD_REQUEST)

	if mode not in ['stream', 'download']:
		return JSONResponse({'message': 'Mode must be stream or download'}, status_code = HTTP_400_BAD_REQUEST)

	if quality not in ['360p', '480p', '720p', '1080p']:
		return JSONResponse({'message': 'Quality must be 360p, 480p, 720p, or 1080p'}, status_code = HTTP_400_BAD_REQUEST)

	url = url.strip()

	if not url.startswith('http://') and not url.startswith('https://'):
		return JSONResponse({'message': 'URL must start with http:// or https://'}, status_code = HTTP_400_BAD_REQUEST)

	quality_map_download =\
	{
		'360p': 'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360][ext=mp4]/best[height<=360]',
		'480p': 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480][ext=mp4]/best[height<=480]',
		'720p': 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]',
		'1080p': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]'
	}

	quality_map_stream =\
	{
		'360p': 'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=360]+bestaudio/best[height<=360]',
		'480p': 'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio/best[height<=480]',
		'720p': 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best[height<=720]',
		'1080p': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]'
	}

	if mode == 'download':
		temp_dir = tempfile.gettempdir()
		output_path = os.path.join(temp_dir, 'facefusion_remote_%(id)s.%(ext)s')

		ydl_opts : Dict[str, Any] =\
		{
			'format': quality_map_download[quality],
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

		state_manager.set_item('target_path', downloaded_file)
		state_manager.set_item('is_remote_stream', False)

		if total_frames:
			state_manager.set_item('target_total_frames', total_frames)
		if duration:
			state_manager.set_item('target_duration', duration)
		if fps:
			state_manager.set_item('target_fps', fps)
		if width and height:
			state_manager.set_item('target_width', width)
			state_manager.set_item('target_height', height)

		logger.info(f'Video downloaded to {downloaded_file}', __name__)

		response_data =\
		{
			'message': 'Video downloaded',
			'path': downloaded_file,
			'mode': 'download',
			'duration': duration,
			'fps': fps,
			'total_frames': total_frames,
			'width': width,
			'height': height
		}

		return JSONResponse(response_data, status_code = HTTP_200_OK)
	else:
		ydl_opts : Dict[str, Any] =\
		{
			'format': quality_map_stream[quality],
			'quiet': True,
			'no_warnings': True
		}

		logger.info(f'Extracting stream URL from {url} at {quality}', __name__)
		logger.info(f'Using format: {quality_map_stream[quality]}', __name__)

		ydl = yt_dlp.YoutubeDL(ydl_opts)
		info = ydl.extract_info(url, download = False)

		if not info:
			logger.error('Failed to extract video information', __name__)
			return JSONResponse({'message': 'Failed to extract video information'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		logger.info(f'Extracted format: {info.get("format")}', __name__)
		logger.info(f'Video codec: {info.get("vcodec")}, Audio codec: {info.get("acodec")}', __name__)
		logger.info(f'Has requested_formats: {"requested_formats" in info}, count: {len(info.get("requested_formats", []))}', __name__)

		duration = info.get('duration')
		fps = info.get('fps')
		width = info.get('width')
		height = info.get('height')

		logger.info(f'Video metadata - Duration: {duration}s, FPS: {fps}, Resolution: {width}x{height}', __name__)

		stream_url = info.get('url')
		audio_url = None

		if not stream_url:
			if 'requested_formats' in info and len(info['requested_formats']) > 0:
				stream_url = info['requested_formats'][0].get('url')
			if not stream_url and 'formats' in info and len(info['formats']) > 0:
				for fmt in reversed(info['formats']):
					if fmt.get('url') and fmt.get('vcodec') != 'none':
						stream_url = fmt['url']
						break

		if 'requested_formats' in info and len(info['requested_formats']) > 1:
			logger.info(f'Found {len(info["requested_formats"])} requested formats', __name__)
			for fmt in info['requested_formats']:
				logger.debug(f'Format: vcodec={fmt.get("vcodec")}, acodec={fmt.get("acodec")}', __name__)
				if fmt.get('acodec') != 'none' and fmt.get('vcodec') == 'none':
					audio_url = fmt.get('url')
					logger.info(f'Found audio-only format in requested_formats', __name__)
					break

		if not audio_url and 'formats' in info:
			logger.info('Searching for audio in formats list', __name__)
			for fmt in info['formats']:
				if fmt.get('url') and fmt.get('acodec') != 'none' and fmt.get('vcodec') == 'none':
					audio_url = fmt['url']
					logger.info(f'Found audio-only format: {fmt.get("format_id")}', __name__)
					break

		if not stream_url:
			logger.error(f'No stream URL found. Available keys: {list(info.keys())}', __name__)
			return JSONResponse({'message': 'No stream URL found'}, status_code = HTTP_500_INTERNAL_SERVER_ERROR)

		total_frames = None
		if duration and fps:
			total_frames = int(duration * fps)
			logger.info(f'Calculated total frames: {total_frames} ({duration}s * {fps} fps)', __name__)

		state_manager.set_item('target_path', stream_url)
		if audio_url:
			state_manager.set_item('target_audio_path', audio_url)
			logger.info(f'Separate audio URL extracted: {audio_url[:100]}...', __name__)
		else:
			state_manager.set_item('target_audio_path', None)
			logger.warn('No separate audio URL found - audio may not work with raw video stream', __name__)
		state_manager.set_item('is_remote_stream', True)

		if total_frames:
			state_manager.set_item('target_total_frames', total_frames)
		if duration:
			state_manager.set_item('target_duration', duration)
		if fps:
			state_manager.set_item('target_fps', fps)
		if width and height:
			state_manager.set_item('target_width', width)
			state_manager.set_item('target_height', height)

		logger.info(f'Stream URL extracted and set as target', __name__)

		response_data =\
		{
			'message': 'Stream initialized',
			'path': stream_url,
			'audio_path': audio_url,
			'has_audio': audio_url is not None,
			'audio_source': 'separate' if audio_url else 'none',
			'mode': 'stream',
			'duration': duration,
			'fps': fps,
			'total_frames': total_frames,
			'width': width,
			'height': height
		}

		return JSONResponse(response_data, status_code = HTTP_200_OK)
