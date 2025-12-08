import asyncio
import fractions
import subprocess
from functools import partial
from typing import Any, Optional, Set, TypeAlias

import cv2
import numpy
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack, AudioStreamTrack
from aiortc.codecs import h264
from av import VideoFrame, AudioFrame
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket

from facefusion import config, logger, state_manager
from facefusion.streamer import process_stream_frame

PeerConnectionSet : TypeAlias = Set[RTCPeerConnection]
ResolutionTuple : TypeAlias = tuple[int, int]

pcs : PeerConnectionSet = set()

RESOLUTION_MAP : dict[str, ResolutionTuple] =\
{
	'480p': (640, 480),
	'720p': (1280, 720),
	'1080p': (1920, 1080)
}


def init_default_state() -> None:
	if state_manager.get_item('execution_providers') is None:
		state_manager.set_item('execution_providers', config.get_str_list('execution', 'execution_providers', 'cuda'))
	if state_manager.get_item('execution_thread_count') is None:
		state_manager.set_item('execution_thread_count', config.get_int_value('execution', 'execution_thread_count', '32'))
	if state_manager.get_item('execution_queue_count') is None:
		state_manager.set_item('execution_queue_count', config.get_int_value('execution', 'execution_queue_count', '1'))
	if state_manager.get_item('face_detector_model') is None:
		state_manager.set_item('face_detector_model', config.get_str_value('face_detector', 'face_detector_model', 'yolo_face'))
	if state_manager.get_item('face_detector_size') is None:
		state_manager.set_item('face_detector_size', config.get_str_value('face_detector', 'face_detector_size', '640x640'))
	if state_manager.get_item('face_detector_margin') is None:
		state_manager.set_item('face_detector_margin', config.get_int_list('face_detector', 'face_detector_margin', '0 0 0 0'))
	if state_manager.get_item('face_detector_angles') is None:
		state_manager.set_item('face_detector_angles', config.get_int_list('face_detector', 'face_detector_angles', '0'))
	if state_manager.get_item('face_detector_score') is None:
		state_manager.set_item('face_detector_score', config.get_float_value('face_detector', 'face_detector_score', '0.5'))
	if state_manager.get_item('face_landmarker_model') is None:
		state_manager.set_item('face_landmarker_model', config.get_str_value('face_landmarker', 'face_landmarker_model', '2dfan4'))
	if state_manager.get_item('face_landmarker_score') is None:
		state_manager.set_item('face_landmarker_score', config.get_float_value('face_landmarker', 'face_landmarker_score', '0.5'))
	if state_manager.get_item('face_selector_mode') is None:
		state_manager.set_item('face_selector_mode', config.get_str_value('face_selector', 'face_selector_mode', 'many'))
	if state_manager.get_item('face_selector_order') is None:
		state_manager.set_item('face_selector_order', config.get_str_value('face_selector', 'face_selector_order', 'large-small'))
	if state_manager.get_item('face_mask_types') is None:
		state_manager.set_item('face_mask_types', config.get_str_list('face_masker', 'face_mask_types', 'occlusion'))
	if state_manager.get_item('face_mask_blur') is None:
		state_manager.set_item('face_mask_blur', config.get_float_value('face_masker', 'face_mask_blur', '0.3'))
	if state_manager.get_item('face_mask_padding') is None:
		state_manager.set_item('face_mask_padding', config.get_int_list('face_masker', 'face_mask_padding', '0 0 0 0'))
	if state_manager.get_item('face_swapper_model') is None:
		state_manager.set_item('face_swapper_model', config.get_str_value('processors', 'face_swapper_model', 'hyperswap_1a_256'))
	if state_manager.get_item('face_swapper_pixel_boost') is None:
		state_manager.set_item('face_swapper_pixel_boost', config.get_str_value('processors', 'face_swapper_pixel_boost', '256x256'))
	if state_manager.get_item('face_swapper_weight') is None:
		state_manager.set_item('face_swapper_weight', config.get_float_value('processors', 'face_swapper_weight', '0.5'))
	if state_manager.get_item('face_enhancer_model') is None:
		state_manager.set_item('face_enhancer_model', config.get_str_value('processors', 'face_enhancer_model', 'gfpgan_1.4'))
	if state_manager.get_item('face_enhancer_blend') is None:
		state_manager.set_item('face_enhancer_blend', config.get_int_value('processors', 'face_enhancer_blend', '80'))
	if state_manager.get_item('frame_enhancer_model') is None:
		state_manager.set_item('frame_enhancer_model', config.get_str_value('processors', 'frame_enhancer_model', 'real_esrgan_x2'))
	if state_manager.get_item('frame_enhancer_blend') is None:
		state_manager.set_item('frame_enhancer_blend', config.get_int_value('processors', 'frame_enhancer_blend', '80'))
	if state_manager.get_item('face_debugger_items') is None:
		state_manager.set_item('face_debugger_items', config.get_str_list('processors', 'face_debugger_items', 'kps'))
	logger.debug(f'Initialized state - execution_providers: {state_manager.get_item("execution_providers")}', __name__)


def setup_bitrate_config(bitrate : int, encoder : str, mode_prefix : str = 'WebRTC') -> tuple[int, bool]:
	if bitrate == 0:
		bitrate_bps = 100000
		h264.DEFAULT_BITRATE = bitrate_bps
		h264.MIN_BITRATE = 100000
		h264.MAX_BITRATE = 2000000
		logger.info(
			f'{mode_prefix} setup: mode=auto, encoder={encoder}, '
			f'DEF={h264.DEFAULT_BITRATE/1000} kbps, '
			f'MIN={h264.MIN_BITRATE/1000} kbps, MAX={h264.MAX_BITRATE/1000} kbps',
			__name__
		)
		adaptive_bitrate = True
	else:
		bitrate_bps = bitrate * 1000
		h264.DEFAULT_BITRATE = bitrate_bps
		h264.MIN_BITRATE = max(500000, bitrate_bps // 2)
		h264.MAX_BITRATE = max(bitrate_bps * 2, 3000000)
		logger.info(
			f'{mode_prefix} setup: mode=manual, encoder={encoder}, '
			f'DEF={h264.DEFAULT_BITRATE/1000} kbps, '
			f'MIN={h264.MIN_BITRATE/1000} kbps, MAX={h264.MAX_BITRATE/1000} kbps',
			__name__
		)
		adaptive_bitrate = False

	return bitrate_bps, adaptive_bitrate


def create_video_stream_track(pc : RTCPeerConnection, bitrate_bps : int, adaptive_bitrate : bool, mode_prefix : str = 'WebRTC') -> tuple[VideoStreamTrack, Any]:
	buffer_size = state_manager.get_item('stream_buffer_size') or 30
	logger.info(f'Creating {mode_prefix} output queue with buffer size: {buffer_size}', __name__)

	processed_track = VideoStreamTrack()
	processed_track.frame_queue = asyncio.Queue(maxsize = buffer_size)
	processed_track.recv = partial(recv_from_queue, processed_track.frame_queue)
	processed_track.data_channel = None
	processed_track.ready_sent = False
	processed_track._target_bitrate = bitrate_bps
	processed_track._adaptive = adaptive_bitrate
	processed_track._current_bitrate = bitrate_bps

	sender = pc.addTrack(processed_track)

	return processed_track, sender


async def monitor_and_set_bitrate(sender : Any, bitrate_bps : int, adaptive_bitrate : bool, processed_track : VideoStreamTrack, buffer_size : int) -> None:
	encoder_obj = None
	for attempt in range(30):
		if hasattr(sender, '_RTCRtpSender__encoder') and sender._RTCRtpSender__encoder:
			encoder_obj = sender._RTCRtpSender__encoder
			encoder_type = type(encoder_obj).__name__
			if hasattr(encoder_obj, 'target_bitrate'):
				old_bitrate = encoder_obj.target_bitrate
				encoder_obj.target_bitrate = bitrate_bps
				logger.info(
					f'Encoder type: {encoder_type}, '
					f'updated bitrate from {old_bitrate/1000} kbps to {bitrate_bps/1000} kbps',
					__name__
				)
				if hasattr(encoder_obj, 'codec') and encoder_obj.codec:
					logger.info(
						f'Encoder codec context: {encoder_obj.codec.name if hasattr(encoder_obj.codec, "name") else "unknown"}',
						__name__
					)
				break

	if not encoder_obj:
		logger.warn('Encoder not created after 9 seconds', __name__)
		return

	if not adaptive_bitrate:
		return

	stable_checks = 0
	INCREASE_STEP = 50000
	DECREASE_FACTOR = 0.9

	while True:
		await asyncio.sleep(0.5)

		if not hasattr(encoder_obj, 'target_bitrate'):
			break

		queue_ratio = processed_track.frame_queue.qsize() / buffer_size

		if queue_ratio > 0.7:
			new_bitrate = max(int(processed_track._current_bitrate * DECREASE_FACTOR), h264.MIN_BITRATE)
			processed_track._current_bitrate = new_bitrate
			encoder_obj.target_bitrate = new_bitrate
			stable_checks = 0
			logger.info(f'Auto: decreased to {new_bitrate/1000} kbps (congestion)', __name__)
		elif queue_ratio < 0.3:
			stable_checks += 1
			if stable_checks >= 4:
				new_bitrate = min(processed_track._current_bitrate + INCREASE_STEP, h264.MAX_BITRATE)
				if new_bitrate > processed_track._current_bitrate:
					processed_track._current_bitrate = new_bitrate
					encoder_obj.target_bitrate = new_bitrate
					logger.info(f'Auto: increased to {new_bitrate/1000} kbps (stable)', __name__)
				stable_checks = 0
		else:
			stable_checks = 0


async def websocket_process(websocket : WebSocket) -> None:
	subprotocol = get_requested_subprotocol(websocket)
	await websocket.accept(subprotocol = subprotocol)
	init_default_state()

	while True:
		message = await websocket.receive()

		if message['type'] == 'websocket.disconnect':
			logger.debug('Client disconnected', __name__)
			break

		if message['type'] == 'websocket.receive':
			if 'bytes' in message:
				logger.debug(f'Received {len(message["bytes"])} bytes', __name__)

				target_vision_frame = cv2.imdecode(numpy.frombuffer(message['bytes'], numpy.uint8), cv2.IMREAD_COLOR)
				if target_vision_frame is None:
					logger.error('Failed to decode target image!', __name__)
					continue

				logger.debug(f'Decoded target frame shape: {target_vision_frame.shape}', __name__)

				output_resolution = state_manager.get_item('output_resolution')
				if output_resolution and output_resolution != 'original':
					resolution_map =\
					{
						'480p': (640, 480),
						'720p': (1280, 720),
						'1080p': (1920, 1080)
					}
					if output_resolution in resolution_map:
						target_width, target_height = resolution_map[output_resolution]
						current_height, current_width = target_vision_frame.shape[:2]
						if current_width > target_width or current_height > target_height:
							scale = min(target_width / current_width, target_height / current_height)
							new_width = int(current_width * scale)
							new_height = int(current_height * scale)
							target_vision_frame = cv2.resize(target_vision_frame, (new_width, new_height), interpolation = cv2.INTER_AREA)
							logger.debug(f'Downscaled target from {current_width}x{current_height} to {new_width}x{new_height}', __name__)

				temp_vision_frame = process_stream_frame(target_vision_frame)
				if temp_vision_frame is None:
					continue

				success, result_bytes = cv2.imencode('.jpg', temp_vision_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 50])
				if success:
					await websocket.send_bytes(result_bytes.tobytes())


async def process_incoming_video_track(track : Any, frame_queue : Any, output_track : Any = None) -> None:
	from aiortc.mediastreams import MediaStreamError

	logger.debug(f'Track received: {track.kind}', __name__)
	max_fps = 60
	min_frame_time = 1.0 / max_fps
	last_process_time = 0.0
	frame_counter = 0
	frame_skip = 2
	last_processed_frame = None

	try:
		while True:
			try:
				frame = await track.recv()
			except MediaStreamError:
				logger.info('Media stream ended (connection closed)', __name__)
				break
			except Exception as e:
				logger.error(f'Error receiving frame: {e}', __name__)
				break

			current_time = asyncio.get_event_loop().time()
			time_since_last = current_time - last_process_time

			if time_since_last < min_frame_time:
				continue

			img = frame.to_ndarray(format='bgr24')
			logger.debug(f'Received frame shape: {img.shape}', __name__)

			output_resolution = state_manager.get_item('output_resolution')
			if output_resolution and output_resolution != 'original':
				if output_resolution in RESOLUTION_MAP:
					target_width, target_height = RESOLUTION_MAP[output_resolution]
					current_height, current_width = img.shape[:2]
					if current_width > target_width or current_height > target_height:
						scale = min(target_width / current_width, target_height / current_height)
						new_width = int(current_width * scale)
						new_height = int(current_height * scale)
						img = cv2.resize(img, (new_width, new_height), interpolation = cv2.INTER_AREA)
						logger.debug(f'Downscaled target from {current_width}x{current_height} to {new_width}x{new_height}', __name__)

			frame_counter += 1
			if frame_counter % frame_skip == 0:
				temp_vision_frame = process_stream_frame(img)
				last_processed_frame = temp_vision_frame
			else:
				if last_processed_frame is not None:
					temp_vision_frame = last_processed_frame
				else:
					temp_vision_frame = process_stream_frame(img)
					last_processed_frame = temp_vision_frame

			if temp_vision_frame is not None:
				new_frame = VideoFrame.from_ndarray(temp_vision_frame, format='bgr24')
				new_frame.pts = frame.pts
				new_frame.time_base = frame.time_base

				if frame_queue.full():
					try:
						frame_queue.get_nowait()
					except asyncio.QueueEmpty:
						pass

				try:
					frame_queue.put_nowait(new_frame)
					last_process_time = current_time

					if output_track and not output_track.ready_sent and frame_queue.qsize() >= int(frame_queue.maxsize * 0.5):
						output_track.ready_sent = True
						logger.info(f'Buffer ready ({frame_queue.qsize()}/{frame_queue.maxsize} frames), sending ready signal', __name__)
						if output_track.data_channel and output_track.data_channel.readyState == 'open':
							output_track.data_channel.send('ready')
							logger.info('Ready signal sent to client', __name__)
				except asyncio.QueueFull:
					logger.debug('Frame queue full, frame dropped', __name__)
	except Exception as e:
		logger.error(f'Unexpected error in video processing: {e}', __name__)
	finally:
		logger.info('Video processing task completed', __name__)


async def recv_from_queue(frame_queue : Any) -> Any:
	frame = await frame_queue.get()
	return frame


async def process_remote_stream(stream_url : str, frame_queue : Any, output_track : Any = None) -> None:
	logger.info(f'Opening remote stream: {stream_url}', __name__)

	def read_stream() -> None:
		ffmpeg_command =\
		[
			'ffmpeg',
			'-user_agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
			'-reconnect', '1',
			'-reconnect_streamed', '1',
			'-reconnect_delay_max', '5',
			'-i', stream_url,
			'-r', '30',
			'-f', 'rawvideo',
			'-pix_fmt', 'bgr24',
			'-'
		]

		try:
			process = subprocess.Popen(ffmpeg_command, stdout = subprocess.PIPE, stderr = subprocess.PIPE, bufsize = 10**8)
		except Exception as e:
			logger.error(f'Failed to start ffmpeg: {e}', __name__)
			return

		logger.info('FFmpeg stream started', __name__)

		import threading
		import re

		detected_resolution = [None, None]

		def read_stderr() -> None:
			for line in iter(process.stderr.readline, b''):
				line_str = line.decode('utf-8', errors='ignore')
				if 'Stream #0' in line_str and detected_resolution[0] is None:
					match = re.search(r'(\d{3,4})x(\d{3,4})', line_str)
					if match:
						detected_resolution[0] = int(match.group(1))
						detected_resolution[1] = int(match.group(2))
						logger.info(f'Detected resolution from ffmpeg: {detected_resolution[0]}x{detected_resolution[1]}', __name__)

		stderr_thread = threading.Thread(target = read_stderr, daemon = True)
		stderr_thread.start()

		import time
		for _ in range(50):
			if detected_resolution[0] is not None:
				break
			time.sleep(0.1)

		if detected_resolution[0] is None:
			logger.warn('Could not detect resolution, using 1280x720', __name__)
			detected_resolution[0] = 1280
			detected_resolution[1] = 720

		width = detected_resolution[0]
		height = detected_resolution[1]
		frame_size = width * height * 3

		logger.info(f'Using resolution: {width}x{height}, frame_size: {frame_size}', __name__)

		target_fps = 30
		frame_interval = 1.0 / target_fps
		last_frame_time = time.time()
		frame_count = 0
		buffer_frames = []
		min_buffer = 10

		while True:
			raw_frame = process.stdout.read(frame_size)
			if not raw_frame:
				logger.info('Stream ended', __name__)
				break
			if len(raw_frame) != frame_size:
				logger.warn(f'Incomplete frame: got {len(raw_frame)} bytes, expected {frame_size}', __name__)
				continue

			frame = numpy.frombuffer(raw_frame, dtype = numpy.uint8).reshape((height, width, 3))

			output_resolution = state_manager.get_item('output_resolution')
			if output_resolution and output_resolution != 'original':
				if output_resolution in RESOLUTION_MAP:
					target_width, target_height = RESOLUTION_MAP[output_resolution]
					current_height, current_width = frame.shape[:2]
					if current_width > target_width or current_height > target_height:
						scale = min(target_width / current_width, target_height / current_height)
						new_width = int(current_width * scale)
						new_height = int(current_height * scale)
						frame = cv2.resize(frame, (new_width, new_height), interpolation = cv2.INTER_AREA)

			if len(buffer_frames) < min_buffer:
				buffer_frames.append(frame)
				if len(buffer_frames) == min_buffer:
					logger.info(f'Initial buffer filled with {min_buffer} frames', __name__)
				continue

			current_time = time.time()
			elapsed = current_time - last_frame_time

			if elapsed < frame_interval:
				time.sleep(frame_interval - elapsed)
				current_time = time.time()

			processed_frame = process_stream_frame(frame)
			if processed_frame is not None:
				video_frame = VideoFrame.from_ndarray(processed_frame, format = 'bgr24')

				pts = int(frame_count * 90000 / target_fps)
				video_frame.pts = pts
				video_frame.time_base = fractions.Fraction(1, 90000)

				if frame_queue.full():
					try:
						frame_queue.get_nowait()
					except asyncio.QueueEmpty:
						pass

				try:
					frame_queue.put_nowait(video_frame)
					if output_track and not output_track.ready_sent and frame_queue.qsize() >= int(frame_queue.maxsize * 0.5):
						output_track.ready_sent = True
						logger.info(f'Buffer ready ({frame_queue.qsize()}/{frame_queue.maxsize} frames), sending ready signal', __name__)
						if output_track.data_channel and output_track.data_channel.readyState == 'open':
							output_track.data_channel.send('ready')
							logger.info('Ready signal sent to client', __name__)
				except asyncio.QueueFull:
					pass

				last_frame_time = current_time
				frame_count += 1

		process.terminate()
		process.wait()
		logger.info('Stream reading completed', __name__)

	await asyncio.get_event_loop().run_in_executor(None, read_stream)


async def process_remote_audio_stream(audio_url : str, audio_queue : Any) -> None:
	logger.info(f'Opening remote audio stream: {audio_url[:100]}...', __name__)

	def read_audio_stream() -> None:
		ffmpeg_command =\
		[
			'ffmpeg',
			'-user_agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
			'-reconnect', '1',
			'-reconnect_streamed', '1',
			'-reconnect_delay_max', '5',
			'-i', audio_url,
			'-vn',
			'-f', 's16le',
			'-acodec', 'pcm_s16le',
			'-ar', '48000',
			'-ac', '2',
			'-'
		]

		logger.info(f'Starting ffmpeg with command: {" ".join(ffmpeg_command[:10])}...', __name__)

		try:
			process = subprocess.Popen(ffmpeg_command, stdout = subprocess.PIPE, stderr = subprocess.PIPE, bufsize = 10**8)
		except Exception as e:
			logger.error(f'Failed to start ffmpeg for audio: {e}', __name__)
			return

		logger.info('FFmpeg audio process started successfully', __name__)

		import threading
		import time

		stderr_lines = []

		def log_stderr() -> None:
			for line in iter(process.stderr.readline, b''):
				line_str = line.decode('utf-8', errors='ignore').strip()
				if line_str:
					stderr_lines.append(line_str)
					logger.info(f'FFmpeg audio: {line_str}', __name__)

		stderr_thread = threading.Thread(target = log_stderr, daemon = True)
		stderr_thread.start()

		time.sleep(2)

		sample_rate = 48000
		channels = 2
		samples_per_frame = 960
		bytes_per_frame = samples_per_frame * channels * 2

		audio_frame_count = 0
		logger.info(f'Starting audio read loop, expecting {bytes_per_frame} bytes per frame', __name__)

		frame_duration = samples_per_frame / sample_rate
		start_time = time.time()
		expected_time = start_time

		while True:
			raw_audio = process.stdout.read(bytes_per_frame)

			if not raw_audio:
				logger.warn(f'No audio data received. FFmpeg stderr: {stderr_lines[-5:] if stderr_lines else "none"}', __name__)
				break

			if len(raw_audio) != bytes_per_frame:
				logger.warn(f'Audio stream ended or incomplete frame: got {len(raw_audio)} bytes, expected {bytes_per_frame}', __name__)
				break

			if audio_frame_count == 0:
				logger.info('Successfully read first audio frame', __name__)

			audio_array = numpy.frombuffer(raw_audio, dtype = numpy.int16)

			audio_frame = AudioFrame(format = 's16', layout = 'stereo', samples = samples_per_frame)
			audio_frame.sample_rate = sample_rate
			audio_frame.pts = audio_frame_count * samples_per_frame
			audio_frame.time_base = fractions.Fraction(1, sample_rate)

			for plane in audio_frame.planes:
				plane.update(audio_array.tobytes())

			expected_time += frame_duration
			current_time = time.time()
			sleep_time = expected_time - current_time

			if sleep_time > 0:
				time.sleep(sleep_time)

			if audio_queue.full():
				try:
					audio_queue.get_nowait()
				except asyncio.QueueEmpty:
					pass

			try:
				audio_queue.put_nowait(audio_frame)
				if audio_frame_count % 100 == 0:
					logger.debug(f'Audio frames sent: {audio_frame_count}, queue size: {audio_queue.qsize()}', __name__)
			except asyncio.QueueFull:
				pass

			audio_frame_count += 1

		logger.info(f'Audio stream ended after {audio_frame_count} frames', __name__)
		process.terminate()
		process.wait()
		logger.info('Audio stream reading completed', __name__)

	await asyncio.get_event_loop().run_in_executor(None, read_audio_stream)


def get_requested_subprotocol(websocket : WebSocket) -> Optional[str]:
	headers = Headers(scope = websocket.scope)
	protocol_header = headers.get('Sec-WebSocket-Protocol')

	if protocol_header:
		protocol, _, _ = protocol_header.partition(',')
		return protocol.strip()

	return None


async def webrtc_offer(request : Request) -> JSONResponse:
	init_default_state()

	params = await request.json()
	offer = RTCSessionDescription(sdp=params['sdp'], type=params['type'])
	bitrate = int(params.get('bitrate', 0))
	encoder = params.get('encoder', 'VP8')

	bitrate_bps, adaptive_bitrate = setup_bitrate_config(bitrate, encoder, 'WebRTC')

	pc = RTCPeerConnection()
	pcs.add(pc)

	buffer_size = state_manager.get_item('stream_buffer_size') or 30
	processed_track, sender = create_video_stream_track(pc, bitrate_bps, adaptive_bitrate, 'WebRTC')

	asyncio.create_task(monitor_and_set_bitrate(sender, bitrate_bps, adaptive_bitrate, processed_track, buffer_size))

	@pc.on('datachannel')
	def on_datachannel(channel : Any) -> None:
		logger.info(f'Data channel received: {channel.label}', __name__)
		processed_track.data_channel = channel

	await pc.setRemoteDescription(offer)

	for transceiver in pc.getTransceivers():
		if transceiver.receiver and transceiver.receiver.track:
			track = transceiver.receiver.track
			if track.kind == 'video':
				logger.info('Found video track, starting processing', __name__)
				asyncio.create_task(process_incoming_video_track(track, processed_track.frame_queue, processed_track))
			if track.kind == 'audio':
				logger.info('Found audio track, forwarding as-is', __name__)
				pc.addTrack(track)

	answer = await pc.createAnswer()
	await pc.setLocalDescription(answer)

	return JSONResponse({'sdp': pc.localDescription.sdp, 'type': pc.localDescription.type})


async def webrtc_stream_offer(request : Request) -> JSONResponse:
	init_default_state()

	params = await request.json()
	offer = RTCSessionDescription(sdp = params['sdp'], type = params['type'])
	bitrate = int(params.get('bitrate', 0))
	encoder = params.get('encoder', 'VP8')

	stream_url = state_manager.get_item('target_path')
	if not stream_url:
		return JSONResponse({'error': 'No stream URL initialized'}, status_code = 400)

	bitrate_bps, adaptive_bitrate = setup_bitrate_config(bitrate, encoder, 'WebRTC stream')

	pc = RTCPeerConnection()
	pcs.add(pc)

	buffer_size = state_manager.get_item('stream_buffer_size') or 30
	processed_track, sender = create_video_stream_track(pc, bitrate_bps, adaptive_bitrate, 'WebRTC stream')

	asyncio.create_task(monitor_and_set_bitrate(sender, bitrate_bps, adaptive_bitrate, processed_track, buffer_size))

	@pc.on('datachannel')
	def on_datachannel(channel : Any) -> None:
		logger.info(f'Data channel received: {channel.label}', __name__)
		processed_track.data_channel = channel

	await pc.setRemoteDescription(offer)

	logger.info(f'Starting remote stream from URL: {stream_url}', __name__)
	asyncio.create_task(process_remote_stream(stream_url, processed_track.frame_queue, processed_track))

	audio_url = state_manager.get_item('target_audio_path')
	logger.info(f'Audio URL from state manager: {audio_url}', __name__)

	if audio_url:
		logger.info('Adding separate audio track to WebRTC', __name__)
		audio_track = AudioStreamTrack()
		audio_track.audio_queue = asyncio.Queue(maxsize = 50)
		audio_track.recv = partial(recv_from_queue, audio_track.audio_queue)
		pc.addTrack(audio_track)
		logger.info('Starting audio extraction from separate URL', __name__)
		asyncio.create_task(process_remote_audio_stream(audio_url, audio_track.audio_queue))
	else:
		logger.info('No separate audio URL - audio should be embedded in video stream', __name__)

	answer = await pc.createAnswer()
	await pc.setLocalDescription(answer)

	return JSONResponse({'sdp': pc.localDescription.sdp, 'type': pc.localDescription.type})
