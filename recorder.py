import ctypes
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import wave

import cv2
import mss
import numpy as np
import sounddevice as sd
from PIL import Image, ImageDraw, ImageFont

import config


def _hidden_subprocess_flags():
	"""Не показывать окно консоли дочернего процесса в Windows."""
	return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _pad_to_even(frame):
	"""libx264/yuv420p требует чётные ширину и высоту."""
	height, width = frame.shape[:2]
	if width % 2 == 0 and height % 2 == 0:
		return frame
	return cv2.copyMakeBorder(
		frame, 0, height % 2, 0, width % 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)
	)


def _compress_ranges(values):
	"""Сжимает отсортированные индексы кадров в пары (start, end_exclusive)."""
	if not values:
		return []
	ranges = []
	start = prev = values[0]
	for value in values[1:]:
		if value == prev + 1:
			prev = value
			continue
		ranges.append((start, prev + 1))
		start = prev = value
	ranges.append((start, prev + 1))
	return ranges


class ScreenRecorder:
	def __init__(self):
		self.start_time = 0.0
		self.pause_start_time = 0.0
		self.is_recording = False
		self.is_paused = False
		self.mic_enabled = True
		self.video_thread = None
		self.audio_thread = None
		self.capture_area = None
		self.output_path = config.get_default_output_path()
		self.last_click_type = None
		self.click_display_until = 0
		self.pressed_keys = []
		self.key_display_time = 5.0
		self._keycast_label = ""
		self._keycast_until = 0.0
		self._key_lock = threading.Lock()
		self._session_active = False
		self._frame_count = 0
		self._video_size = None
		self._source_video_path = None
		self._audio_path = None
		self._audio_queue = queue.Queue()
		self._hidden_combos = [
			frozenset(["ctrl", "space"]),
			frozenset(["ctrl", "shift", "space"]),
			frozenset(["ctrl", "shift", "a"]),
		]
		self._vk_map = {
			"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "space": 0x20, "enter": 0x0D,
			"tab": 0x09, "backspace": 0x08, "delete": 0x2E, "esc": 0x1B,
			"up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
			"page up": 0x21, "page down": 0x22, "home": 0x24, "end": 0x23,
			"caps lock": 0x14, "windows": 0x5B,
		}

	def _vk_for_key(self, name):
		if name in self._vk_map:
			return self._vk_map[name]
		if len(name) == 1:
			ch = name.upper()
			if "A" <= ch <= "Z" or "0" <= ch <= "9":
				return ord(ch)
		return None

	def _prune_released_keys(self):
		try:
			user32 = ctypes.windll.user32
		except Exception:
			return
		with self._key_lock:
			for key in list(self.pressed_keys):
				vk = self._vk_for_key(key)
				if vk is not None and not (user32.GetAsyncKeyState(vk) & 0x8000):
					self.pressed_keys.remove(key)

	def _normalize_key_name(self, name):
		ru_to_en = {
			"ё": "`",
			"й": "q", "ц": "w", "у": "e", "к": "r", "е": "t",
			"н": "y", "г": "u", "ш": "i", "щ": "o", "з": "p",
			"х": "[", "ъ": "]",
			"ф": "a", "ы": "s", "в": "d", "а": "f", "п": "g",
			"р": "h", "о": "j", "л": "k", "д": "l", "ж": ";", "э": "'",
			"я": "z", "ч": "x", "с": "c", "м": "v", "и": "b",
			"т": "n", "ь": "m", "б": ",", "ю": ".",
		}
		return ru_to_en.get(name, name)

	def on_key_event(self, event):
		name = (event.name or "").lower()
		if not name:
			return
		name = self._normalize_key_name(name)
		if event.event_type == "down":
			with self._key_lock:
				if name not in self.pressed_keys:
					self.pressed_keys.append(name)
				combo = frozenset(self.pressed_keys)
				if combo in self._hidden_combos:
					self._keycast_label = ""
					self._keycast_until = 0.0
				elif not combo <= {"ctrl", "shift", "alt", "windows"}:
					self._keycast_label = " + ".join(
						self._pretty_key(k) for k in self.pressed_keys
					)
					self._keycast_until = time.time() + self.key_display_time
					print(f"[Клавиши] {self._keycast_label}")
		elif event.event_type == "up":
			with self._key_lock:
				if name in self.pressed_keys:
					self.pressed_keys.remove(name)

	def _pretty_key(self, name):
		names_map = {
			"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "windows": "Win",
			"space": "Space", "enter": "Enter", "tab": "Tab",
			"backspace": "Backspace", "delete": "Del", "esc": "Esc",
			"up": "↑", "down": "↓", "left": "←", "right": "→",
			"page up": "PgUp", "page down": "PgDn", "home": "Home", "end": "End",
			"caps lock": "Caps", "num lock": "Num",
		}
		return names_map.get(name, name.upper() if len(name) == 1 else name.title())

	def get_source_video_path(self):
		"""Возвращает существующий временный видеофайл последней сессии."""
		candidates = []
		if self._source_video_path:
			candidates.append(self._source_video_path)
		candidates.extend([
			os.path.join(config.TEMP_DIR, config.TEMP_VIDEO_NAME),
			os.path.join(config.TEMP_DIR, config.TEMP_CV_VIDEO_NAME),
		])
		for path in candidates:
			if path and os.path.isfile(path) and os.path.getsize(path) > 0:
				return path
		return None

	def get_audio_cache_path(self):
		path = self._audio_path or os.path.join(config.TEMP_DIR, config.TEMP_AUDIO_NAME)
		return path if os.path.isfile(path) else None

	def _reset_audio_path(self):
		self._audio_path = os.path.join(config.TEMP_DIR, config.TEMP_AUDIO_NAME)
		return self._audio_path

	def start(self, area, mic_info):
		if self._session_active and self.is_recording:
			raise RuntimeError("Запись уже запущена")

		shutil.rmtree(config.TEMP_DIR, ignore_errors=True)
		os.makedirs(config.TEMP_DIR, exist_ok=True)

		self.start_time = time.time()
		self.is_recording = True
		self.is_paused = False
		self._session_active = True
		self._frame_count = 0
		self._video_size = None
		self._source_video_path = os.path.join(config.TEMP_DIR, config.TEMP_VIDEO_NAME)
		self._reset_audio_path()
		self._audio_queue = queue.Queue()
		self.capture_area = dict(area)
		self.last_click_type = None
		self.click_display_until = 0

		self.video_thread = threading.Thread(target=self._record_video, daemon=True)
		self.video_thread.start()

		if self.mic_enabled and mic_info:
			self.audio_thread = threading.Thread(
				target=self._record_audio, args=(mic_info,), daemon=True
			)
			self.audio_thread.start()
		else:
			self.audio_thread = None

	def _start_video_sink(self, width, height):
		"""Открывает запись сразу в сжатое видео; PNG-кадры на диск не пишутся."""
		ffmpeg_cmd = self._get_ffmpeg_cmd()
		self._source_video_path = os.path.join(config.TEMP_DIR, config.TEMP_VIDEO_NAME)
		if ffmpeg_cmd:
			cmd = [
				ffmpeg_cmd, "-y", "-loglevel", "error",
				"-f", "rawvideo", "-pix_fmt", "bgr24",
				"-s", f"{width}x{height}", "-r", f"{config.FPS:g}",
				"-i", "pipe:0", "-an",
				"-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
				"-g", str(max(1, int(round(config.FPS * 2)))),
				"-pix_fmt", "yuv420p", self._source_video_path,
			]
			try:
				proc = subprocess.Popen(
					cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
					stderr=subprocess.DEVNULL, creationflags=_hidden_subprocess_flags()
				)
				return proc, None, self._source_video_path
			except Exception as exc:
				print(f"Не удалось запустить ffmpeg для захвата, переход на OpenCV: {exc}")

		self._source_video_path = os.path.join(config.TEMP_DIR, config.TEMP_CV_VIDEO_NAME)
		fourcc = cv2.VideoWriter_fourcc(*"MJPG")
		writer = cv2.VideoWriter(
			self._source_video_path, fourcc, config.FPS, (width, height)
		)
		if not writer.isOpened():
			writer.release()
			raise RuntimeError("Не удалось открыть временный видеофайл для записи")
		return None, writer, self._source_video_path

	def _record_video(self):
		proc = None
		writer = None
		frame_delay = 1.0 / config.FPS
		try:
			with mss.mss() as sct:
				next_tick = time.perf_counter()
				while self.is_recording:
					if self.is_paused:
						time.sleep(0.05)
						next_tick = time.perf_counter()
						continue

					sct_img = sct.grab(self.capture_area)
					# PIL рисует в RGB; в VideoWriter и rawvideo ffmpeg уходит BGR.
					rgb = cv2.cvtColor(np.array(sct_img), cv2.COLOR_BGRA2RGB)
					rgb = self._draw_cursor_and_clicks(rgb, self.capture_area)
					bgr = _pad_to_even(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))

					if self._video_size is None:
						height, width = bgr.shape[:2]
						self._video_size = (width, height)
						proc, writer, self._source_video_path = self._start_video_sink(width, height)

					if proc is not None:
						proc.stdin.write(bgr.tobytes())
					else:
						writer.write(bgr)
					self._frame_count += 1

					next_tick += frame_delay
					delay = next_tick - time.perf_counter()
					if delay > 0:
						time.sleep(min(delay, frame_delay))
					elif delay < -frame_delay:
						next_tick = time.perf_counter()
		except Exception as exc:
			print(f"Ошибка видеопотока: {exc}")
		finally:
			if proc is not None:
				try:
					if proc.stdin:
						proc.stdin.close()
				except Exception:
					pass
				try:
					proc.wait(timeout=60)
				except Exception:
					try:
						proc.kill()
					except Exception:
						pass
			if writer is not None:
				writer.release()

	def _record_audio(self, mic_info):
		def callback(indata, frames, time_info, status):
			if self.is_recording and not self.is_paused:
				self._audio_queue.put(indata.copy())

		device_id = mic_info.get("id")
		channels = max(1, min(int(mic_info.get("channels") or 1), 2))
		wav_file = None
		try:
			# wave.open использует обычный open() Python и корректно работает с кириллицей.
			wav_file = wave.open(self._audio_path, "wb")
			wav_file.setnchannels(channels)
			wav_file.setsampwidth(2)
			wav_file.setframerate(config.AUDIO_FS)

			with sd.InputStream(
				samplerate=config.AUDIO_FS, device=device_id, channels=channels,
				dtype="int16", callback=callback
			):
				while self.is_recording:
					try:
						data = self._audio_queue.get(timeout=0.1)
						wav_file.writeframesraw(data.tobytes())
					except queue.Empty:
						continue

			# После закрытия потока новых данных не будет — дописываем остаток очереди.
			while True:
				try:
					data = self._audio_queue.get_nowait()
					wav_file.writeframesraw(data.tobytes())
				except queue.Empty:
					break
		except Exception as exc:
			print(f"Ошибка аудио-потока: {exc}")
		finally:
			if wav_file is not None:
				try:
					wav_file.close()
				except Exception:
					pass

	def _draw_cursor_and_clicks(self, screenshot, area):
		"""Рисует курсор, маркеры кликов и плашку клавиш на RGB-кадре."""
		is_numpy = isinstance(screenshot, np.ndarray)
		pil_img = Image.fromarray(screenshot) if is_numpy else screenshot.copy()
		draw = ImageDraw.Draw(pil_img)
		flags, hcursor, (x, y) = self._get_cursor_info()
		rel_x = x - area["left"]
		rel_y = y - area["top"]

		if 0 <= rel_x <= area["width"] and 0 <= rel_y <= area["height"]:
			current_time = time.time()
			left_pressed = self._mouse_key_pressed(0x01)
			right_pressed = self._mouse_key_pressed(0x02)
			middle_pressed = self._mouse_key_pressed(0x04)

			if left_pressed:
				self.last_click_type = "L"
				self.click_display_until = current_time + 0.35
			elif right_pressed:
				self.last_click_type = "R"
				self.click_display_until = current_time + 0.35
			elif middle_pressed:
				self.last_click_type = "Wh"
				self.click_display_until = current_time + 0.35

			if current_time < self.click_display_until and self.last_click_type:
				bx, by = rel_x + 20, rel_y - 15
				if self.last_click_type == "L":
					bg_color, text_color, text_str = "#2ecc71", "#ffffff", "L"
				elif self.last_click_type == "R":
					bg_color, text_color, text_str = "#3498db", "#ffffff", "R"
				else:
					bg_color, text_color, text_str = "#f1c40f", "#000000", "Wh"

				pad = 4 if self.last_click_type == "Wh" else 6
				draw.rounded_rectangle(
					(bx - pad, by - 2, bx + 14 + pad, by + 16),
					radius=4, fill=bg_color, outline="#000000", width=1
				)
				draw.text((bx, by - 1), text_str, fill=text_color)

			outline_points = [
				(rel_x - 1, rel_y - 1), (rel_x + 13, rel_y + 13), (rel_x + 4, rel_y + 15)
			]
			fill_points = [
				(rel_x, rel_y), (rel_x + 11, rel_y + 11), (rel_x + 4, rel_y + 13)
			]
			draw.polygon(outline_points, fill=(0, 0, 0))
			draw.polygon(fill_points, fill=(255, 255, 255))

		# draw существует всегда, даже если курсор находится вне области захвата.
		self._draw_pressed_keys(draw, pil_img, area)
		return np.array(pil_img) if is_numpy else pil_img

	@staticmethod
	def _mouse_key_pressed(vk_code):
		try:
			return bool(ctypes.windll.user32.GetAsyncKeyState(vk_code) & 0x8000)
		except Exception:
			return False

	def _draw_pressed_keys(self, draw, pil_img, area):
		self._prune_released_keys()
		if not self._keycast_label or time.time() > self._keycast_until:
			return
		label = self._keycast_label
		windir = os.environ.get("WINDIR", r"C:\Windows")
		try:
			font = ImageFont.truetype(os.path.join(windir, "Fonts", "arial.ttf"), 22)
		except Exception:
			font = ImageFont.load_default()

		bbox = draw.textbbox((0, 0), label, font=font)
		tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
		pad_x, pad_y = 16, 8
		bw, bh = tw + pad_x * 2, th + pad_y * 2
		bx = max(0, (area["width"] - bw) // 2)
		by = max(0, area["height"] - bh - 40)
		draw.rounded_rectangle(
			(bx, by, bx + bw, by + bh), radius=10,
			fill=(20, 20, 20), outline=(255, 255, 255), width=2
		)
		draw.text(
			(bx + pad_x - bbox[0], by + pad_y - bbox[1]),
			label, fill=(255, 255, 255), font=font
		)

	def _get_cursor_info(self):
		class POINT(ctypes.Structure):
			_fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

		try:
			pt = POINT()
			ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
			return 1, None, (pt.x, pt.y)
		except Exception:
			return 0, None, (-100000, -100000)

	def toggle_pause(self):
		if not self.is_recording:
			return self.is_paused
		with self._key_lock:
			self.pressed_keys = []
			self._keycast_label = ""
			self._keycast_until = 0.0
		self.is_paused = not self.is_paused
		if self.is_paused:
			self.pause_start_time = time.time()
		else:
			self.start_time += time.time() - self.pause_start_time
		return self.is_paused

	def _stop_threads(self):
		self.is_recording = False
		self.is_paused = False
		if self.video_thread and self.video_thread.is_alive():
			self.video_thread.join(timeout=90)
		if self.audio_thread and self.audio_thread.is_alive():
			self.audio_thread.join(timeout=30)

	def stop(self, compile_callback=None):
		if not self._session_active:
			if compile_callback:
				compile_callback(None)
			return
		self._stop_threads()
		self._session_active = False
		threading.Thread(
			target=self.compile_file, args=(compile_callback,), daemon=True
		).start()

	def discard(self):
		if not self._session_active:
			return
		self._stop_threads()
		self._session_active = False
		self._source_video_path = None
		self._audio_path = None
		shutil.rmtree(config.TEMP_DIR, ignore_errors=True)

	def _get_ffmpeg_cmd(self):
		"""Ищет ffmpeg рядом с настоящим exe (включая Nuitka), в папке кода и в PATH."""
		candidates = []
		bases = [
			config.EXE_DIR, config.CODE_DIR, getattr(sys, "_MEIPASS", None),
			os.path.dirname(os.path.abspath(sys.executable)), os.getcwd(),
		]
		for base in bases:
			if base:
				candidates.append(os.path.join(base, "ffmpeg.exe"))
				candidates.append(os.path.join(base, "ffmpeg"))
		for path in candidates:
			if os.path.isfile(path):
				return path

		path_ffmpeg = shutil.which("ffmpeg")
		if path_ffmpeg:
			return path_ffmpeg
		try:
			result = subprocess.run(
				["ffmpeg", "-version"], stdin=subprocess.DEVNULL,
				stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
				creationflags=_hidden_subprocess_flags(), timeout=10
			)
			if result.returncode == 0:
				return "ffmpeg"
		except Exception:
			pass
		return None

	def _has_recorded_audio(self):
		audio_path = self.get_audio_cache_path()
		if not audio_path:
			return False
		try:
			with wave.open(audio_path, "rb") as wav_file:
				return wav_file.getnframes() > 0
		except Exception:
			return os.path.getsize(audio_path) > 1024

	def _probe_video(self, video_path):
		cap = cv2.VideoCapture(video_path)
		try:
			if not cap.isOpened():
				return 0, 0, self._frame_count
			width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
			height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
			frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
			return width, height, frames
		finally:
			cap.release()

	@staticmethod
	def _normalize_ranges(kept_ranges, total_frames):
		if kept_ranges is None:
			return [(0, total_frames)] if total_frames > 0 else []
		normalized = []
		for start, end in kept_ranges:
			start = max(0, min(int(start), total_frames))
			end = max(0, min(int(end), total_frames))
			if end > start:
				normalized.append((start, end))
		return normalized

	def _build_video_filter(self, ranges, out_ext, width, height):
		"""Строит filter_complex для вырезанных интервалов и палитры GIF."""
		parts = []
		video_labels = []
		for i, (start, end) in enumerate(ranges):
			parts.append(
				f"[0:v:0]trim=start_frame={start}:end_frame={end},"
				f"setpts=PTS-STARTPTS[v{i}]"
			)
			video_labels.append(f"[v{i}]")

		if len(ranges) == 1:
			parts.append(f"{video_labels[0]}null[vcat]")
		else:
			parts.append(
				f"{''.join(video_labels)}concat=n={len(ranges)}:v=1:a=0[vcat]"
			)
		last_video_label = "vcat"

		if out_ext == ".gif":
			scale_w = min(width, config.GIF_MAX_WIDTH)
			scale_w -= scale_w % 2
			scale_w = max(2, scale_w)
			parts.append(
				f"[vcat]fps={config.GIF_FPS},"
				f"scale={scale_w}:-2:flags=lanczos,split[gs0][gs1]"
			)
			parts.append("[gs0]palettegen=max_colors=256[gp]")
			parts.append("[gs1][gp]paletteuse=dither=bayer:bayer_scale=3[vgif]")
			last_video_label = "vgif"
		return ";".join(parts), last_video_label

	def _build_audio_filter(self, ranges):
		parts = []
		labels = []
		for i, (start, end) in enumerate(ranges):
			start_s = start / config.FPS
			end_s = end / config.FPS
			parts.append(
				f"[1:a:0]atrim=start={start_s:.6f}:end={end_s:.6f},"
				f"asetpts=PTS-STARTPTS[a{i}]"
			)
			labels.append(f"[a{i}]")
		if len(ranges) == 1:
			parts.append(f"{labels[0]}anull[acat]")
		else:
			parts.append(
				f"{''.join(labels)}concat=n={len(ranges)}:v=0:a=1[acat]"
			)
		return ";".join(parts)

	def compile_file(self, callback=None, kept_ranges=None):
		"""Собирает MP4/AVI/GIF из временного видео и WAV.

		kept_ranges=None — без правок; иначе список пар (start_frame, end_frame_exclusive)
		в исходных индексах кадров.
		"""
		print("Начат сбор файла...")
		result_path = None
		try:
			video_path = self.get_source_video_path()
			if not video_path:
				print("Ошибка сборки: временный видеофайл не найден")
				return None

			out_ext = os.path.splitext(self.output_path)[1].lower()
			if out_ext not in (".mp4", ".avi", ".gif"):
				out_ext = ".mp4"
				base = os.path.splitext(self.output_path)[0]
				self.output_path = base + out_ext

			output_abs = os.path.abspath(self.output_path)
			if output_abs == os.path.abspath(video_path):
				print("Ошибка сборки: путь результата совпадает со временным видеофайлом")
				return None
			os.makedirs(os.path.dirname(output_abs), exist_ok=True)

			width, height, total_frames = self._probe_video(video_path)
			if self._video_size and (not width or not height):
				width, height = self._video_size
			if not width or not height:
				print("Ошибка сборки: не удалось прочитать размеры кадра")
				return None
			if total_frames <= 0:
				total_frames = max(0, self._frame_count)

			ranges = self._normalize_ranges(kept_ranges, total_frames)
			if not ranges:
				print("Ошибка сборки: после обрезки не осталось кадров")
				return None

			# Если правок не было, но длительность заголовка MP4 оказалась неточной —
			# работаем через быстрый путь без trim-фильтра.
			no_edits = kept_ranges is None
			has_audio = out_ext != ".gif" and self._has_recorded_audio()
			audio_path = self.get_audio_cache_path() if has_audio else None
			ffmpeg_cmd = self._get_ffmpeg_cmd()

			if ffmpeg_cmd:
				if no_edits:
					filter_graph = None
					filter_label = None
				else:
					video_filter, filter_label = self._build_video_filter(
						ranges, out_ext, width, height
					)
					filters = [video_filter]
					if has_audio:
						filters.append(self._build_audio_filter(ranges))
					filter_graph = ";".join(filters)

				if no_edits and out_ext == ".gif":
					# trim по заголовку не нужен при полном ролике: берём поток напрямую.
					scale_w = max(2, (min(width, config.GIF_MAX_WIDTH) // 2) * 2)
					filter_label = "vgif"
					filter_graph = (
						f"[0:v:0]fps={config.GIF_FPS},"
						f"scale={scale_w}:-2:flags=lanczos,split[gs0][gs1];"
						"[gs0]palettegen=max_colors=256[gp];"
						"[gs1][gp]paletteuse=dither=bayer:bayer_scale=3[vgif]"
					)

				cmd = [ffmpeg_cmd, "-y", "-loglevel", "error", "-i", video_path]
				if has_audio:
					cmd += ["-i", audio_path]
				if filter_graph:
					cmd += ["-filter_complex", filter_graph, "-map", f"[{filter_label}]"]
					if has_audio:
						cmd += ["-map", "[acat]"]
				elif has_audio:
					cmd += ["-map", "0:v:0", "-map", "1:a:0"]

				if out_ext == ".gif":
					cmd += ["-loop", "0", "-an"]
				else:
					cmd += [
						"-c:v", "libx264", "-crf", "28", "-preset", "slow",
						"-pix_fmt", "yuv420p",
					]
					if has_audio:
						if out_ext == ".avi":
							cmd += ["-c:a", "libmp3lame", "-b:a", "128k"]
						else:
							cmd += ["-c:a", "aac", "-b:a", "128k"]
						cmd += ["-shortest"]
					if out_ext == ".mp4":
						cmd += ["-movflags", "+faststart"]
				cmd.append(output_abs)

				# Пути передаются списком argv: Windows передаёт их в CreateProcessW
				# в UTF-16, поэтому кириллица в имени пользователя и выходном пути не ломается.
				completed = subprocess.run(
					cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
					stderr=subprocess.PIPE, creationflags=_hidden_subprocess_flags()
				)
				if completed.returncode == 0 and os.path.isfile(output_abs) and os.path.getsize(output_abs) > 0:
					result_path = output_abs
					print(f"Сохранено в: {output_abs}")
				else:
					err_text = (completed.stderr or b"").decode("utf-8", errors="replace")
					print(f"ffmpeg завершился с кодом {completed.returncode}: {err_text[-3000:]}")
					self._remove_partial_output(output_abs)
			else:
				print("ffmpeg не найден, используется запасной сборщик OpenCV/Pillow (без звука)")

			if result_path is None:
				result_path = self._compile_fallback(
					video_path, output_abs, out_ext, kept_ranges, width, height, ranges
				)
			return result_path
		except Exception as exc:
			print(f"Ошибка сборки файла: {exc}")
			return None
		finally:
			if callback:
				try:
					callback(result_path)
				except Exception as cb_exc:
					print(f"Ошибка обработки результата сборки: {cb_exc}")

	@staticmethod
	def _remove_partial_output(output_abs):
		if os.path.isfile(output_abs):
			try:
				os.remove(output_abs)
			except Exception:
				pass

	def _compile_fallback(self, video_path, output_abs, out_ext, kept_ranges, width, height, ranges):
		"""Резервная сборка без ffmpeg: пишет во временный ASCII-путь и копирует Python'ом."""
		cap = cv2.VideoCapture(video_path)
		if not cap.isOpened():
			cap.release()
			return None
		writer = None
		gif_frames = []
		gif_scale = min(1.0, config.GIF_MAX_WIDTH / max(width, 1))
		gif_size = (
			max(2, int(round(width * gif_scale))),
			max(2, int(round(height * gif_scale))),
		)
		frame_step = max(1, int(round(config.FPS / config.GIF_FPS)))
		selected_idx = 0
		range_idx = 0
		source_idx = 0
		temp_out = None
		try:
			if out_ext != ".gif":
				temp_out = os.path.join(config.TEMP_DIR, "fallback_output.mp4")
				if out_ext == ".avi":
					temp_out = os.path.join(config.TEMP_DIR, "fallback_output.avi")
					fourcc = cv2.VideoWriter_fourcc(*"XVID")
				else:
					fourcc = cv2.VideoWriter_fourcc(*"mp4v")
				writer = cv2.VideoWriter(temp_out, fourcc, config.FPS, (width, height))
				if not writer.isOpened():
					writer.release()
					return None

			while True:
				ret, frame = cap.read()
				if not ret:
					break
				while range_idx < len(ranges) and source_idx >= ranges[range_idx][1]:
					range_idx += 1
				if range_idx >= len(ranges):
					break
				start, end = ranges[range_idx]
				if start <= source_idx < end:
					if out_ext == ".gif":
						if selected_idx % frame_step == 0:
							frame_bgr = _pad_to_even(frame)
							rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
							pil_img = Image.fromarray(rgb).resize(gif_size, Image.Resampling.LANCZOS)
							gif_frames.append(pil_img)
					else:
						if frame.shape[1] != width or frame.shape[0] != height:
							frame = cv2.resize(frame, (width, height))
						writer.write(frame)
					selected_idx += 1
				source_idx += 1

			if out_ext == ".gif":
				if not gif_frames:
					return None
				gif_frames[0].save(
					output_abs, save_all=True, append_images=gif_frames[1:],
					duration=int(round(1000 / config.GIF_FPS)), loop=0, optimize=True
				)
			else:
				if writer is not None:
					writer.release()
					writer = None
				if not temp_out or not os.path.isfile(temp_out):
					return None
				# shutil/open в Python поддерживают любые Unicode-пути, включая кириллицу.
				shutil.copyfile(temp_out, output_abs)
			return output_abs if os.path.isfile(output_abs) and os.path.getsize(output_abs) > 0 else None
		except Exception as exc:
			print(f"Ошибка резервного сборщика: {exc}")
			return None
		finally:
			cap.release()
			if writer is not None:
				writer.release()
			if temp_out and os.path.isfile(temp_out):
				try:
					os.remove(temp_out)
				except Exception:
					pass
