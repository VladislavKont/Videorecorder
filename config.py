import ctypes
import hashlib
import json
import os
import sys

FPS = 20.0
AUDIO_FS = 44100
VERSION = "2.2.2612.25"
GIF_FPS = 10
GIF_MAX_WIDTH = 960

TEMP_VIDEO_NAME = "source_cache.mp4"
TEMP_CV_VIDEO_NAME = "source_cache_cv.avi"
TEMP_AUDIO_NAME = "audio_cache.wav"

CODE_DIR = os.path.dirname(os.path.abspath(__file__))


def _get_exe_dir():
	"""Каталог настоящего exe при Nuitka/PyInstaller или каталог скрипта."""
	main_module = sys.modules.get("__main__")
	compiled = globals().get("__compiled__") or getattr(main_module, "__compiled__", None)
	containing_dir = getattr(compiled, "containing_dir", None)
	if containing_dir:
		return os.path.abspath(str(containing_dir))
	if getattr(sys, "frozen", False):
		return os.path.dirname(os.path.abspath(sys.executable))
	return CODE_DIR


EXE_DIR = _get_exe_dir()


def _is_ascii_path(path):
	try:
		path.encode("ascii")
		return True
	except (UnicodeEncodeError, AttributeError):
		return False


def _short_ascii_path(path):
	"""Возвращает короткое имя Windows 8.3, если оно состоит только из ASCII."""
	if os.name != "nt":
		return path if _is_ascii_path(path) else None
	try:
		buffer = ctypes.create_unicode_buffer(32768)
		length = ctypes.windll.kernel32.GetShortPathNameW(path, buffer, len(buffer))
		if length and length < len(buffer):
			short_path = buffer.value
			if _is_ascii_path(short_path):
				return short_path
	except Exception:
		pass
	return None


def _videos_dir():
	user_profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
	videos_dir = os.path.join(user_profile, "Videos")
	if os.path.isdir(videos_dir):
		return videos_dir
	return os.path.join(user_profile, "Documents")


def _resolve_temp_dir():
	r"""
	Рабочий каталог последней записи. По возможности указывает на
	%USERPROFILE%\Videos\VideoRecorder\temp_recording через короткий ASCII-путь
	8.3, чтобы его без ошибок открывали OpenCV и другие C/C++ библиотеки даже
	при имени пользователя «Камиль». Если 8.3 отключено на диске — используется
	ASCII-каталог в ProgramData или Windows\Temp.
	"""
	preferred_dir = os.path.join(_videos_dir(), "VideoRecorder", "temp_recording")
	try:
		os.makedirs(preferred_dir, exist_ok=True)
	except Exception:
		pass
	short_path = _short_ascii_path(preferred_dir)
	if short_path:
		return short_path
	if _is_ascii_path(preferred_dir):
		return preferred_dir

	user_seed = f"{os.environ.get('USERNAME', '')}:{os.environ.get('USERPROFILE', '')}".encode("utf-8")
	user_tag = hashlib.sha256(user_seed).hexdigest()[:10]
	if os.name == "nt":
		program_data = os.environ.get("ProgramData", r"C:\ProgramData")
		# У каждого пользователя свой подкаталог, чтобы два пользователя ПК не мешали друг другу.
		ascii_candidates = [
			os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Temp", f"VideoRecorder_cache_{user_tag}"),
			os.path.join(program_data, "KVMSoft", "VideoRecorder", f"cache_{user_tag}"),
		]
	else:
		import tempfile
		ascii_candidates = [os.path.join(tempfile.gettempdir(), f"VideoRecorder_cache_{user_tag}")]
	for candidate in ascii_candidates:
		if not _is_ascii_path(candidate):
			continue
		try:
			os.makedirs(candidate, exist_ok=True)
			if os.access(candidate, os.W_OK):
				return candidate
		except Exception:
			continue
	return preferred_dir


TEMP_DIR = _resolve_temp_dir()


def resource_path(filename):
	"""Ищет встроенный ресурс в папке кода и рядом с настоящим exe (Nuitka включён)."""
	bases = [
		CODE_DIR,
		EXE_DIR,
		getattr(sys, "_MEIPASS", None),
		os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else None,
		os.getcwd(),
	]
	for base in bases:
		if not base:
			continue
		candidate = os.path.join(base, filename)
		if os.path.isfile(candidate):
			return candidate
	return os.path.join(CODE_DIR, filename)


def _settings_path():
	"""Настройки храним в %LOCALAPPDATA% (в Program Files писать нельзя)."""
	base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
	return os.path.join(base, "VideoRecorder", "settings.json")


def load_settings():
	try:
		with open(_settings_path(), "r", encoding="utf-8") as f:
			return json.load(f)
	except Exception:
		return {}


def save_settings(data):
	try:
		os.makedirs(os.path.dirname(_settings_path()), exist_ok=True)
		with open(_settings_path(), "w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent=2)
	except Exception:
		pass


def get_default_output_path():
	base = os.environ.get("USERPROFILE") or os.path.expanduser("~")
	user_videos_dir = os.path.join(base, "Videos")
	if not os.path.isdir(user_videos_dir):
		user_videos_dir = os.path.join(base, "Documents")
	return os.path.join(user_videos_dir, "video_record.mp4")
