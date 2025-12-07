import asyncio
from functools import partial
from typing import Any, Optional, Set, TypeAlias

import cv2
import numpy
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from aiortc.codecs import h264
from av import VideoFrame
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket

from facefusion import config, logger, state_manager
from facefusion.streamer import process_stream_frame

PeerConnectionSet : TypeAlias = Set[RTCPeerConnection]

pcs : PeerConnectionSet = set()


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
				resolution_map =\
				{
					'480p': (640, 480),
					'720p': (1280, 720),
					'1080p': (1920, 1080)
				}
				if output_resolution in resolution_map:
					target_width, target_height = resolution_map[output_resolution]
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

	if bitrate == 0:
		bitrate_bps = 100000
		h264.DEFAULT_BITRATE = bitrate_bps
		h264.MIN_BITRATE = 100000
		h264.MAX_BITRATE = 2000000
		logger.info(
			f'WebRTC setup: mode=auto, encoder={encoder}, '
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
			f'WebRTC setup: mode=manual, encoder={encoder}, '
			f'DEF={h264.DEFAULT_BITRATE/1000} kbps, '
			f'MIN={h264.MIN_BITRATE/1000} kbps, MAX={h264.MAX_BITRATE/1000} kbps',
			__name__
		)
		adaptive_bitrate = False

	pc = RTCPeerConnection()
	pcs.add(pc)

	buffer_size = state_manager.get_item('stream_buffer_size') or 30
	logger.info(f'Creating WebRTC output queue with buffer size: {buffer_size}', __name__)

	processed_track = VideoStreamTrack()
	processed_track.frame_queue = asyncio.Queue(maxsize=buffer_size)
	processed_track.recv = partial(recv_from_queue, processed_track.frame_queue)
	processed_track.data_channel = None
	processed_track.ready_sent = False
	processed_track._target_bitrate = bitrate_bps
	processed_track._adaptive = adaptive_bitrate
	processed_track._current_bitrate = bitrate_bps

	sender = pc.addTrack(processed_track)

	async def monitor_and_set_bitrate() -> None:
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
			#await asyncio.sleep(0.3)

		if not encoder_obj:
			logger.warn('Encoder not created after 9 seconds', __name__)
			return

		if not adaptive_bitrate:
			return

		#await asyncio.sleep(2)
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

	asyncio.create_task(monitor_and_set_bitrate())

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
