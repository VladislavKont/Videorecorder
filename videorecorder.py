import ctypes
import os
import shutil
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk
import keyboard
import mss
from PIL import Image
import sounddevice as sd

import config
import lang
from annotator import AnnotationManager
from config import resource_path
from editor import FrameEditorWindow
from lang import tr
from recorder import ScreenRecorder

# pystray — иконка записи в системном трее (необязательная зависимость)
try:
	import pystray
	_HAS_TRAY = True
except Exception:
	pystray = None
	_HAS_TRAY = False

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def _set_native_position(widget, x, y):
	"""Ставит верхний левый угол окна в экранных координатах напрямую через wm geometry."""
	widget.tk.call("wm", "geometry", widget._w, f"{int(x):+d}{int(y):+d}")


class ToolTip:
	def __init__(self, widget, text):
		self.widget = widget
		self.text = text
		self.tip_window = None
		self.widget.bind("<Enter>", self.show_tip)
		self.widget.bind("<Leave>", self.hide_tip)

	def show_tip(self, event=None):
		if self.tip_window or not self.text: return
		x = self.widget.winfo_rootx() + 15
		y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
		self.tip_window = tw = tk.Toplevel(self.widget)
		tw.wm_overrideredirect(True)
		tw.wm_geometry(f"{x:+d}{y:+d}")
		tw.attributes("-topmost", True)
		label = tk.Label(tw, text=self.text, justify='left', background="#2c3e50", foreground="#ecf0f1",
						 relief='flat', borderwidth=1, font=("Arial", "9", "normal"), padx=6, pady=3)
		label.pack(fill='both', expand=True)

	def hide_tip(self, event=None):
		tw = self.tip_window
		self.tip_window = None
		if tw: tw.destroy()


class AreaSelector:
	def __init__(self, callback):
		self.callback = callback
		# Берем виртуальный экран (monitors[0]) — ограничивающий прямоугольник,
		# объединяющий ВСЕ подключенные мониторы. Окно селектора растянется
		# на всю его площадь, поэтому выделить можно область на любом экране
		# или даже ту, что пересекает несколько мониторов сразу.
		with mss.MSS() as sct:
			vmon = sct.monitors[0]

		self.offset_x = vmon["left"]   # Может быть отрицательным (монитор левее основного)
		self.offset_y = vmon["top"]
		v_width, v_height = vmon["width"], vmon["height"]

		self.root = tk.Toplevel()
		self.root.wm_overrideredirect(True)
		self.root.attributes("-alpha", 0.3, "-topmost", True)
		self.root.geometry(f"{v_width}x{v_height}{self.offset_x:+d}{self.offset_y:+d}")
		self.canvas = tk.Canvas(self.root, cursor="cross", bg="grey", highlightthickness=0)
		self.canvas.pack(fill="both", expand=True)

		# Подписываем мониторы, чтобы было видно, где какой экран
		self._label_monitors()

		self.start_x = self.start_y = self.rect_id = None
		self.canvas.bind("<ButtonPress-1>", self.on_button_press)
		self.canvas.bind("<B1-Motion>", self.on_move_press)
		self.canvas.bind("<ButtonRelease-1>", self.on_button_release)
		self.root.bind("<Escape>", lambda e: self.close_selector(None))

	def _label_monitors(self):
		"""Подписывает границы каждого монитора на селекторе"""
		with mss.MSS() as sct:
			for i, mon in enumerate(sct.monitors[1:], start=1):
				x0 = mon["left"] - self.offset_x
				y0 = mon["top"] - self.offset_y
				x1 = x0 + mon["width"]
				y1 = y0 + mon["height"]
				self.canvas.create_rectangle(x0, y0, x1, y1, outline="#ffffff", dash=(4, 4), width=1)
				self.canvas.create_text(x0 + 10, y0 + 14, anchor="w",
										text=f"{tr('monitor_name', i=i)}: {mon['width']}x{mon['height']}",
										fill="#ffffff", font=("Arial", 10, "bold"))

	def on_button_press(self, event):
		# Переводим координаты события в абсолютные координаты виртуального экрана
		self.start_x, self.start_y = event.x + self.offset_x, event.y + self.offset_y
		self.rect_id = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
													outline="red", width=2, fill="#3498db")

	def on_move_press(self, event):
		self.canvas.coords(self.rect_id,
						   self.start_x - self.offset_x, self.start_y - self.offset_y,
						   event.x, event.y)

	def on_button_release(self, event):
		end_x, end_y = event.x + self.offset_x, event.y + self.offset_y
		x, y = min(self.start_x, end_x), min(self.start_y, end_y)
		w, h = abs(self.start_x - end_x), abs(self.start_y - end_y)
		self.close_selector(
			{"left": x, "top": y, "width": w, "height": h}) if w > 10 and h > 10 else self.close_selector(None)

	def close_selector(self, area_dict):
		self.root.destroy()
		self.callback(area_dict)


class RecordOverlay:
	def __init__(self): self.overlay = None

	def show(self, area):
		self.hide()
		self.overlay = tk.Toplevel()
		self.overlay.wm_overrideredirect(True)
		self.overlay.attributes("-topmost", True, "-transparentcolor", "blue")
		self.overlay.geometry(f"{area['width']}x{area['height']}{area['left']:+d}{area['top']:+d}")
		canvas = tk.Canvas(self.overlay, bg="blue", highlightthickness=0)
		canvas.pack(fill="both", expand=True)
		canvas.create_rectangle(0, 0, area['width'], area['height'], outline="#ff3333", width=3)

	def hide(self):
		if self.overlay: self.overlay.destroy(); self.overlay = None


class TrayIndicator:
	"""Иконка записи в системном трее — программа остаётся доступной,
	даже когда главное окно скрыто во время записи"""
	def __init__(self, app):
		self.app = app
		self.icon = None
		self.thread = None

	def show(self):
		if not _HAS_TRAY:
			return
		self.hide()
		try:
			try:
				img = Image.open(resource_path("icon.png")).convert("RGBA").resize((64, 64))
			except Exception:
				# Запасная картинка, если PNG не найден — красный круг с буквой REC
				img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
				from PIL import ImageDraw, ImageFont
				d = ImageDraw.Draw(img)
				d.ellipse((2, 2, 62, 62), fill=(231, 76, 60, 255))
				try:
					font = ImageFont.truetype("arial.ttf", 20)
				except Exception:
					font = ImageFont.load_default()
				d.text((32, 32), "●", anchor="mm", fill="white", font=font)
			menu = pystray.Menu(
				pystray.MenuItem(tr("tray_show"), lambda: self.app.after(0, self.app._tray_show_window), default=True),
				pystray.MenuItem(tr("tray_pause"), lambda: self.app.after(0, self.app.toggle_pause)),
				pystray.MenuItem(tr("tray_annot"), lambda: self.app.after(0, self.app.toggle_annotation)),
				pystray.MenuItem(tr("tray_stop"), lambda: self.app.after(0, self.app.stop_recording)),
			)
			self.icon = pystray.Icon("videorecorder", img, tr("tip_tray"), menu)
			self.thread = threading.Thread(target=self.icon.run, daemon=True)
			self.thread.start()
		except Exception as e:
			print(f"⚠️ Не удалось создать иконку в трее: {e}")
			self.icon = None

	def hide(self):
		if self.icon:
			try:
				self.icon.stop()
			except Exception:
				pass
			self.icon = None


class MiniRecorderApp(ctk.CTk):
	def __init__(self):
		super().__init__()
		# Загружаем настройки до создания виджетов, чтобы окно сразу открылось в нужном виде.
		self.settings = config.load_settings()
		lang.set_language(self.settings.get("lang", "ru"))
		saved_theme = str(self.settings.get("theme", "dark")).strip().lower()
		ctk.set_appearance_mode("Light" if saved_theme == "light" else "Dark")

		self.title(f"Видеорекордер - {config.VERSION}")

		# Иконка в заголовке окна и на панели задач
		try:
			self.iconbitmap(resource_path("icon.ico"))
		except Exception:
			try:
				self.after(200, lambda: self.iconphoto(True, tk.PhotoImage(file=resource_path("icon.png"))))
			except Exception:
				pass

		self.geometry("520x210")
		self.resizable(False, False)
		self.attributes("-topmost", True, "-alpha", 1)

		self.recorder = ScreenRecorder()
		self._apply_saved_format()
		self._pos_save_job = None
		self.overlay_indicator = RecordOverlay()
		self.tray = TrayIndicator(self)
		self.annotation = AnnotationManager(self)
		self.selected_area = None
		self.is_compiling = False
		self._compiling_win = None
		self.mic_active = True
		self._stats_loop_started = False

		self.available_monitors = {}
		self.available_mics = {}
		self.monitor_options = []
		self.mic_options = []

		self.main_frame = ctk.CTkFrame(self, fg_color="transparent")
		self.main_frame.pack(fill="both", expand=True, padx=10, pady=6)

		self._scan_hardware()
		self._create_widgets()
		self.update_idletasks()
		start_x, start_y = self._resolve_start_position()
		_set_native_position(self, start_x, start_y)
		self.bind("<Configure>", self._on_window_configure, add="+")
		self._setup_hotkeys()
		self.protocol("WM_DELETE_WINDOW", self.on_closing)

	def _apply_saved_format(self):
		"""Восстанавливает выбранный ранее формат итогового файла."""
		fmt = str(self.settings.get("format", "MP4")).strip().upper()
		ext_map = {"MP4": ".mp4", "AVI": ".avi", "GIF": ".gif"}
		if fmt in ext_map:
			base = os.path.splitext(self.recorder.output_path)[0]
			self.recorder.output_path = base + ext_map[fmt]

	def _save_format_setting(self):
		"""Запоминает выбранный в списке формат сохранения."""
		fmt = self.combo_format.get().strip().upper()
		if fmt in ("MP4", "AVI", "GIF"):
			self.settings["format"] = fmt
			config.save_settings(self.settings)

	def _connected_monitors(self):
		"""Возвращает прямоугольники физически подключённых мониторов."""
		try:
			with mss.mss() as sct:
				monitors = [
					{
						"left": int(m["left"]), "top": int(m["top"]),
						"width": int(m["width"]), "height": int(m["height"]),
					}
					for m in sct.monitors[1:]
				]
				if monitors:
					return monitors
		except Exception:
			pass
		return [{
			"left": 0, "top": 0,
			"width": int(self.winfo_screenwidth()), "height": int(self.winfo_screenheight()),
		}]

	@staticmethod
	def _point_on_monitor(monitors, x, y):
		for mon in monitors:
			if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
				return mon
		return None

	def _cursor_monitor(self, monitors):
		"""Монитор, на котором сейчас находится курсор мыши."""
		if os.name != "nt":
			return None
		try:
			class POINT(ctypes.Structure):
				_fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

			pt = POINT()
			ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
			return self._point_on_monitor(monitors, pt.x, pt.y)
		except Exception:
			return None

	def _foreground_monitor(self, monitors):
		"""Монитор с окном, которое сейчас активно в Windows."""
		if os.name != "nt":
			return None
		try:
			class RECT(ctypes.Structure):
				_fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
							("right", ctypes.c_long), ("bottom", ctypes.c_long)]

			user32 = ctypes.windll.user32
			get_fg = user32.GetForegroundWindow
			get_fg.restype = ctypes.c_void_p
			hwnd = get_fg()
			if not hwnd:
				return None
			rect = RECT()
			get_rect = user32.GetWindowRect
			get_rect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
			if not get_rect(hwnd, ctypes.byref(rect)):
				return None
			cx = (rect.left + rect.right) // 2
			cy = (rect.top + rect.bottom) // 2
			return self._point_on_monitor(monitors, cx, cy)
		except Exception:
			return None

	def _active_monitor(self, monitors):
		"""Выбирает монитор курсора, активного окна или основной."""
		return (
			self._cursor_monitor(monitors)
			or self._foreground_monitor(monitors)
			or monitors[0]
		)

	def _resolve_start_position(self):
		"""Возвращает проверенную позицию запуска в экранных пикселях."""
		monitors = self._connected_monitors()
		saved_x = self.settings.get("win_x")
		saved_y = self.settings.get("win_y")
		if isinstance(saved_x, (int, float)) and isinstance(saved_y, (int, float)):
			sx, sy = int(saved_x), int(saved_y)
			# Проверяем точку за которую окно можно перетащить за заголовок.
			grab_x, grab_y = sx + 60, sy + 15
			if self._point_on_monitor(monitors, grab_x, grab_y):
				return sx, sy

		active = self._active_monitor(monitors)
		win_w = max(int(self.winfo_width()), 1)
		win_h = max(int(self.winfo_height()), 1)
		x = active["left"] + max((active["width"] - win_w) // 2, 0)
		y = active["top"] + max(active["height"] - win_h - 75, 20)
		return x, y

	def _on_window_configure(self, event):
		"""Сохраняет позицию после остановки перемещения окна мышью."""
		if event.widget is not self:
			return
		try:
			if self.state() != "normal" or not self.winfo_viewable():
				return
		except Exception:
			return
		if self._pos_save_job is not None:
			try:
				self.after_cancel(self._pos_save_job)
			except Exception:
				pass
		self._pos_save_job = self.after(400, self._save_window_position)

	def _save_window_position(self):
		"""Записывает координаты видимого окна в общий файл настроек."""
		self._pos_save_job = None
		try:
			if not self.winfo_exists() or self.state() != "normal" or not self.winfo_viewable():
				return
			x, y = int(self.winfo_x()), int(self.winfo_y())
			if self.settings.get("win_x") != x or self.settings.get("win_y") != y:
				self.settings["win_x"] = x
				self.settings["win_y"] = y
				config.save_settings(self.settings)
		except Exception:
			pass

	def _scan_hardware(self):
		with mss.MSS() as sct:
			for i, mon in enumerate(sct.monitors[1:], start=1):
				name = f"{tr('monitor_name', i=i)} ({mon['width']}x{mon['height']})"
				self.available_monitors[name] = mon
				self.monitor_options.append(name)
		self.monitor_options.append(tr("option_area"))

		try:
			devices = sd.query_devices()
			for i, dev in enumerate(devices):
				if dev['max_input_channels'] > 0:
					name = dev['name'].split('(')[0].strip()
					display_name = f"🎙 {name}"
					self.available_mics[display_name] = {"id": i, "channels": int(dev['max_input_channels'])}
					if display_name not in self.mic_options: self.mic_options.append(display_name)
		except:
			self.mic_options = [tr("mic_default")]
			self.available_mics[self.mic_options[0]] = {"id": None, "channels": 1}

	def _create_widgets(self):
		# Настройка адаптивного цвета текста и иконок
		# На светлой теме текст будет почти черным (#1C2833), на темной — белым (#FFFFFF)
		ADAPTIVE_TEXT = ("#1C2833", "#FFFFFF")

		STYLE_START = {"fg_color": "transparent", "hover_color": "#27ae60", "border_width": 2,
					   "border_color": "#2ecc71", "text_color": ADAPTIVE_TEXT}
		STYLE_PAUSE = {"fg_color": "transparent", "hover_color": "#e67e22", "border_width": 2,
					   "border_color": "#f39c12", "text_color": ADAPTIVE_TEXT}
		STYLE_STOP = {"fg_color": "transparent", "hover_color": "#c0392b", "border_width": 2, "border_color": "#e74c3c",
					  "text_color": ADAPTIVE_TEXT}
		STYLE_GREY = {"fg_color": "transparent", "hover_color": "#566573", "border_width": 2, "border_color": "#7f8c8d",
					  "text_color": ADAPTIVE_TEXT}
		STYLE_EDIT = {"fg_color": "transparent", "hover_color": "#566573", "border_width": 2, "border_color": "#7f8c8d",
					  "text_color": ADAPTIVE_TEXT}
		STYLE_PATH = {"fg_color": "transparent", "hover_color": "#566573", "border_width": 2, "border_color": "#7f8c8d",
					  "text_color": ADAPTIVE_TEXT}

		# Размеры окна
		self.geometry("520x210")

		# Восстанавливаем значения, которые могли быть заданы до пересборки UI
		output_ext = os.path.splitext(getattr(self.recorder, "output_path", ""))[1].lower()
		prev_format = {".avi": "AVI", ".gif": "GIF"}.get(output_ext, "MP4")

		# КНОПКИ УПРАВЛЕНИЯ (Вертикальный отступ сверху увеличен) ---
		self.control_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
		self.control_frame.pack(fill="x", pady=(5, 10))

		self.btn_start = ctk.CTkButton(self.control_frame, text="▶", width=44, height=36, font=ctk.CTkFont(size=16),
									   command=self.start_recording, **STYLE_START)
		self.btn_start.pack(side="left", padx=1)
		ToolTip(self.btn_start, tr("tip_start"))

		self.btn_pause = ctk.CTkButton(self.control_frame, text="⏸", width=44, height=36, font=ctk.CTkFont(size=16),
									   state="disabled", command=self.toggle_pause, **STYLE_PAUSE)
		self.btn_pause.pack(side="left", padx=1)
		ToolTip(self.btn_pause, tr("tip_pause"))

		self.btn_stop = ctk.CTkButton(self.control_frame, text="⏹", width=44, height=36, font=ctk.CTkFont(size=16),
									  state="disabled", command=self.stop_recording, **STYLE_STOP)
		self.btn_stop.pack(side="left", padx=1)
		ToolTip(self.btn_stop, tr("tip_stop"))

		ctk.CTkLabel(self.control_frame, text="", width=12).pack(side="left")

		self.btn_edit = ctk.CTkButton(self.control_frame, text="✂", width=44, height=36, font=ctk.CTkFont(size=16),
									  command=self.open_editor, **STYLE_EDIT)
		self.btn_edit.pack(side="left", padx=1)
		ToolTip(self.btn_edit, tr("tip_edit"))

		ctk.CTkLabel(self.control_frame, text="", width=12).pack(side="left")

		self.btn_path = ctk.CTkButton(self.control_frame, text="📁", width=44, height=36, font=ctk.CTkFont(size=16),
									  command=self.choose_path, **STYLE_PATH)
		self.btn_path.pack(side="left", padx=1)
		ToolTip(self.btn_path, tr("tip_path"))

		# Язык и тема справа
		self.combo_lang = ctk.CTkComboBox(self.control_frame, values=["RU", "EN"], width=58, height=26,
										  command=self.change_language)
		self.combo_lang.set("EN" if lang.get_language() == "en" else "RU")
		self.combo_lang.pack(side="right", padx=(5, 1))
		ToolTip(self.combo_lang, tr("tip_lang"))

		self.btn_theme = ctk.CTkButton(self.control_frame, text="🌓", width=34, height=36, command=self.toggle_theme,
									   **STYLE_GREY)
		self.btn_theme.pack(side="right", padx=5)
		ToolTip(self.btn_theme, tr("tip_theme"))

		# --- СТРОКА 2: СТРОКА ЗВУКА И ЭКРАНА (Отступ pady изменен с 4 на 10) ---
		self.hardware_row = ctk.CTkFrame(self.main_frame, fg_color="transparent")
		self.hardware_row.pack(fill="x", pady=10)

		# Кнопка микрофона без подписи: зелёная = включён, красная = выключен
		self.btn_mic_toggle = ctk.CTkButton(self.hardware_row, text="🎙", width=40, height=26,
											font=ctk.CTkFont(size=14),
											fg_color="transparent", hover_color="#27ae60",
											border_width=2, border_color="#2ecc71",
											text_color=ADAPTIVE_TEXT,
											command=self.toggle_mic_activity)
		self.btn_mic_toggle.pack(side="left", padx=(0, 4))
		ToolTip(self.btn_mic_toggle, tr("tip_mic"))

		self.combo_mic = ctk.CTkComboBox(self.hardware_row, values=self.mic_options, height=26, width=190)
		self.combo_mic.pack(side="left", padx=(0, 10))

		self.combo_area = ctk.CTkComboBox(self.hardware_row, values=self.monitor_options, height=26, width=220,
										  command=self.on_area_changed)
		self.combo_area.pack(side="left", fill="x", expand=True)

		# --- СТРОКА 3: ЛОКАЛЬНЫЙ ПУТЬ К ФАЙЛУ (Отступ pady изменен с 2 на 10) ---
		self.link_row = ctk.CTkFrame(self.main_frame, fg_color="transparent")
		self.link_row.pack(fill="x", pady=10)

		self.entry_link = ctk.CTkEntry(self.link_row, placeholder_text=tr("entry_path_placeholder"), height=24,
									   state="readonly")
		self.entry_link.pack(side="left", fill="x", expand=True, padx=(0, 4))

		# Выбор формата итогового файла (влияет на расширение и кодек ffmpeg)
		self.combo_format = ctk.CTkComboBox(self.link_row, values=["MP4", "AVI", "GIF"], width=74, height=24,
											command=self.on_format_changed)
		self.combo_format.set(prev_format)
		self.combo_format.pack(side="right", padx=(4, 0))
		ToolTip(self.combo_format, tr("tip_format"))

		self.btn_open_dir = ctk.CTkButton(self.link_row, text="📂", width=35, height=24,
										  command=self.open_output_directory, **STYLE_GREY)
		self.btn_open_dir.pack(side="right")
		ToolTip(self.btn_open_dir, tr("tip_open_dir"))

		# --- СТРОКА 5: ИНФОРМАЦИОННАЯ СТРОКА (НОВАЯ) ---
		self.info_row = ctk.CTkFrame(self.main_frame, fg_color="transparent")
		self.info_row.pack(fill="x", pady=(5, 0))

		# Время записи
		self.lbl_timer = ctk.CTkLabel(self.info_row, text="⏱ 00:00:00", font=ctk.CTkFont(size=12, weight="bold"), text_color="#e74c3c")
		self.lbl_timer.pack(side="left", padx=(5, 15))

		# Вес скриншотов в кэше
		self.lbl_cache_size = ctk.CTkLabel(self.info_row, text="📦 Кэш: 0 МБ", font=ctk.CTkFont(size=12), text_color="#7f8c8d")
		self.lbl_cache_size.pack(side="left", padx=(15, 4))

		# Кнопка очистки кэша кадров
		self.btn_clear_cache = ctk.CTkButton(self.info_row, text="🗑", width=26, height=20,
											 font=ctk.CTkFont(size=12),
											 fg_color="transparent", hover_color="#c0392b",
											 border_width=1, border_color="#7f8c8d",
											 command=self._clear_cache)
		self.btn_clear_cache.pack(side="left")
		ToolTip(self.btn_clear_cache, tr("tip_clear_cache"))

		# Свободное место на жестком диске
		self.lbl_disk_free = ctk.CTkLabel(self.info_row, text="💽 Диск свободен: -- ГБ", font=ctk.CTkFont(size=12), text_color="#7f8c8d")
		self.lbl_disk_free.pack(side="right", padx=5)

		# Кнопка Справка с адаптивным цветом текста
		self.btn_help = ctk.CTkButton(
			self.main_frame,
			text="?",
			width=30,
			height=24,
			command=self.show_help_window,
			**STYLE_GREY
		)
		self.btn_help.pack(side="right", padx=(4, 0))
		ToolTip(self.btn_help, tr("tip_help"))

		# Запускаем бесконечный цикл обновления инфо-панели (один раз!)
		if not self._stats_loop_started:
			self._stats_loop_started = True
			self._update_stats_loop()

		if not _HAS_TRAY:
			print("⚠️ Модуль pystray не найден — во время записи окно будет сворачиваться "
				  "в таскбар вместо иконки в трее. Установите: python -m pip install pystray")

	def open_output_directory(self):
		"""Открывает проводник Windows и выделяет записанный файл."""
		import subprocess
		file_path = self.entry_link.get()
		if file_path and os.path.isfile(file_path):
			fixed_path = os.path.normpath(file_path)
			subprocess.Popen(["explorer.exe", "/select,", fixed_path])
			return

		base_output = self.recorder.output_path or config.get_default_output_path()
		candidate_dir = os.path.dirname(os.path.abspath(base_output))
		if not os.path.isdir(candidate_dir):
			candidate_dir = os.path.expanduser("~")
		# Список аргументов передаёт кириллический путь через CreateProcessW без потерь.
		subprocess.Popen(["explorer.exe", candidate_dir])

	def _update_stats_loop(self):
		"""Ежесекундно обновляет таймер, размер папки со скриншотами и место на диске"""
		try:
			# 1. ОБНОВЛЕНИЕ ТАЙМЕРА ЗАПИСИ
			# Проверяем, запущен ли процесс записи в рекордере
			if hasattr(self, 'recorder') and self.recorder.is_recording:
				# Берем время старта
				start_time = getattr(self.recorder, 'start_time', time.time())

				if not self.recorder.is_paused:
					# Если запись идет, считаем чистую разницу во времени
					# Примечание: для идеального учета пауз время старта должно корректироваться в recorder.py,
					# но базовый расчет выглядит так:
					elapsed = int(time.time() - self.recorder.start_time)
				else:
					pause_start = getattr(self.recorder, 'pause_start_time', time.time())
					elapsed = int(self.recorder.pause_start_time - self.recorder.start_time)

				# Форматируем в Чч:мм:сс
				hrs, rem = divmod(elapsed, 3600)
				mins, secs = divmod(rem, 60)
				self.lbl_timer.configure(text=f"🔴 {hrs:02d}:{mins:02d}:{secs:02d}", text_color="#e74c3c")
			else:
				self.lbl_timer.configure(text=tr("timer_idle"), text_color="#7f8c8d")

			# 2. РАСЧЕТ РАЗМЕРА ВРЕМЕННОЙ ПАПКИ (КЭША)
			cache_bytes = 0
			if os.path.exists(config.TEMP_DIR):
				for entry in os.scandir(config.TEMP_DIR):
					if entry.is_file():
						cache_bytes += entry.stat().st_size

			# Переводим байты в читаемый формат
			cache_mb = cache_bytes / (1024 * 1024)
			self.lbl_cache_size.configure(text=tr("cache_label", mb=cache_mb))

			# 3. РАСЧЕТ СВОБОДНОГО МЕСТА НА ДИСКЕ
			# Берем диск, на котором запущено приложение (например, "C:\\")
			drive_root, _ = os.path.splitdrive(config.TEMP_DIR)
			current_drive = (drive_root + os.sep) if drive_root else config.TEMP_DIR
			total, used, free = shutil.disk_usage(current_drive)
			free_gb = free / (1024 * 1024 * 1024)

			# Если места осталось мало (меньше 5 ГБ) — подсветим текст предупреждающим желтым/красным цветом
			if free_gb < 5.0:
				self.lbl_disk_free.configure(text=tr("disk_low", gb=free_gb), text_color="#f1c40f")
			else:
				self.lbl_disk_free.configure(text=tr("disk_free", drive=current_drive, gb=free_gb),
											 text_color="#7f8c8d")

		except Exception as e:
			print(f"Ошибка обновления статус-бара: {e}")

		# Повторяем вызов метода ровно через 1000 миллисекунд (1 секунда)
		self.after(1000, self._update_stats_loop)

	def _clear_cache(self):
		"""Удаляет все кадры из временной папки (с подтверждением)"""
		if self.is_compiling:
			return
		if self.recorder.is_recording or getattr(self.recorder, "_session_active", False):
			messagebox.showwarning(tr("dlg_recording_active"), tr("dlg_recording_active_msg"))
			return
		if not messagebox.askyesno(tr("dlg_clear_title"), tr("dlg_clear_msg")):
			return
		try:
			if os.path.exists(config.TEMP_DIR):
				shutil.rmtree(config.TEMP_DIR, ignore_errors=True)
			os.makedirs(config.TEMP_DIR, exist_ok=True)
			self.recorder._source_video_path = None
			self.recorder._audio_path = None
		except Exception as e:
			print(f"⚠️ Не удалось очистить кэш: {e}")

	def toggle_mic_activity(self):
		self.mic_active = not self.mic_active
		self.recorder.mic_enabled = self.mic_active
		if self.mic_active:
			self.btn_mic_toggle.configure(
				hover_color="#27ae60",
				border_color="#2ecc71"   # зелёный — микрофон включён
			)
			self.combo_mic.configure(state="normal")
		else:
			self.btn_mic_toggle.configure(
				hover_color="#c0392b",
				border_color="#e74c3c"   # красный — микрофон выключен
			)
			self.combo_mic.configure(state="disabled")

	def change_language(self, value):
		"""Переключает язык интерфейса, сохраняет выбор и пересобирает окно"""
		code = "en" if str(value).upper().startswith("EN") else "ru"
		if code == lang.get_language():
			return
		lang.set_language(code)
		self.settings["lang"] = code
		config.save_settings(self.settings)

		# Пересоздаем интерфейс на новом языке
		for widget in self.main_frame.winfo_children():
			widget.destroy()
		self.available_monitors = {}
		self.available_mics = {}
		self.monitor_options = []
		self.mic_options = []
		self._scan_hardware()
		self._create_widgets()

	def toggle_theme(self):
		current_mode = ctk.get_appearance_mode()
		next_mode = "Light" if current_mode == "Dark" else "Dark"
		ctk.set_appearance_mode(next_mode)
		self.settings["theme"] = "light" if next_mode == "Light" else "dark"
		config.save_settings(self.settings)

	def copy_to_clipboard(self, entry_widget):
		path = entry_widget.get()
		if path and not (path.startswith("📁") or path.startswith("☁")):
			self.clipboard_clear()
			self.clipboard_append(path)
			print("📋 Скопировано в буфер обмена!")

	def _get_unique_filename(self, base_path=None):
		"""Проверяет существование файла и возвращает имя с прибавленной цифрой"""
		if not base_path:
			default_path = config.get_default_output_path()
			directory = os.path.dirname(default_path)
			filename_base = os.path.splitext(os.path.basename(default_path))[0]
			ext = self._current_ext()
		else:
			# Разбираем переданный пользователем путь
			directory = os.path.dirname(base_path)
			filename = os.path.basename(base_path)
			filename_base, ext = os.path.splitext(filename)

			# Очищаем базовое имя от старых цифр в конце, если они там есть (например, video_rec_1 -> video_rec)
			import re
			filename_base = re.sub(r'_\d+$', '', filename_base)

		counter = 1
		# Формируем первое имя: video_rec_1.mp4 / video_rec_1.avi
		unique_path = os.path.join(directory, f"{filename_base}_{counter}{ext}")

		# Цикл работает, пока файл с таким номером существует
		while os.path.exists(unique_path):
			counter += 1
			unique_path = os.path.join(directory, f"{filename_base}_{counter}{ext}")

		return unique_path

	def _current_ext(self):
		"""Возвращает расширение файла в соответствии с выбранным форматом"""
		return {"AVI": ".avi", "GIF": ".gif"}.get(
			self.combo_format.get().strip().upper(), ".mp4"
		)

	def on_format_changed(self, value):
		"""При смене формата меняет расширение пути и сохраняет выбор в настройках."""
		fmt = str(value).strip().upper()
		ext = {"AVI": ".avi", "GIF": ".gif"}.get(fmt, ".mp4")
		if self.recorder.output_path:
			base = os.path.splitext(self.recorder.output_path)[0]
			self.recorder.output_path = base + ext
		self._save_format_setting()

	def choose_path(self):
		"""Выбор пути пользователем с автоподстановкой следующего номера"""
		if self.is_compiling:
			return
		# Сначала генерируем свободное имя по умолчанию для окна диалога
		base_dir = os.path.dirname(self.recorder.output_path) if self.recorder.output_path else None
		initial_base = os.path.join(
			base_dir or os.path.dirname(config.get_default_output_path()),
			"video_record" + self._current_ext()
		)
		suggested_path = self._get_unique_filename(initial_base)

		file_path = filedialog.asksaveasfilename(
			initialdir=os.path.dirname(suggested_path),
			initialfile=os.path.basename(suggested_path),
			defaultextension=self._current_ext(),
			filetypes=[
				("MP4 Video", "*.mp4"), ("AVI Video", "*.avi"), ("GIF Animation", "*.gif")
			]
		)
		if file_path:
			# Если пользователь стер цифру или выбрал существующий файл,
			# мы все равно прогоним через валидатор, чтобы ничего не перезаписать
			final_path = self._get_unique_filename(file_path)
			# Синхронизируем выпадающий список форматов с расширением выбранного файла
			_, chosen_ext = os.path.splitext(final_path)
			if chosen_ext.lower() == ".avi":
				self.combo_format.set("AVI")
			elif chosen_ext.lower() == ".gif":
				self.combo_format.set("GIF")
			elif chosen_ext.lower() == ".mp4":
				self.combo_format.set("MP4")
			self.recorder.output_path = final_path
			self._save_format_setting()
			print(f"📁 Выбран путь сохранения: {final_path}")

	def on_area_changed(self, value):
		if value == tr("option_area"):
			self.withdraw()
			AreaSelector(self._save_area)

	def _save_area(self, area):
		self.deiconify()
		if area:
			self.selected_area = area
		else:
			self.combo_area.set(self.monitor_options[0])

	def _hide_main_window(self):
		"""Скрывает главное окно на время записи.
		С pystray — withdraw + иконка в трее; без pystray — сворачиваем в таскбар,
		чтобы программа не пропадала бесследно."""
		if _HAS_TRAY:
			self.withdraw()
			self.tray.show()
		else:
			self.iconify()

	def start_recording(self):
		if self.is_compiling or self.recorder.is_recording:
			return

		current_sel = self.combo_area.get()
		if current_sel == tr("option_area") and self.selected_area:
			area = self.selected_area
		else:
			monitors = list(self.available_monitors.values())
			if not monitors:
				messagebox.showerror(tr("err_title"), "Не найден ни один монитор для записи")
				return
			mon = self.available_monitors.get(current_sel, monitors[0])
			area = {"left": mon["left"], "top": mon["top"], "width": mon["width"], "height": mon["height"]}

		desired_ext = self._current_ext()
		base_path = self.recorder.output_path or config.get_default_output_path()
		if not base_path.lower().endswith(desired_ext):
			self.recorder.output_path = os.path.splitext(base_path)[0] + desired_ext
		self.recorder.output_path = self._get_unique_filename(self.recorder.output_path)

		self.btn_start.configure(state="disabled")
		self.btn_pause.configure(state="normal")
		self.btn_stop.configure(state="normal")
		self._hide_main_window()
		self.overlay_indicator.show(area)
		try:
			self.recorder.start(area, self.available_mics.get(self.combo_mic.get()))
		except Exception as exc:
			self.recorder.is_recording = False
			self.recorder.is_paused = False
			self.recorder._session_active = False
			self.overlay_indicator.hide()
			self.tray.hide()
			self.deiconify()
			self.btn_start.configure(state="normal")
			self.btn_pause.configure(text="⏸", state="disabled")
			self.btn_stop.configure(state="disabled")
			messagebox.showerror(tr("err_title"), str(exc))
			return

	def toggle_annotation(self):
		"""Включает/выключает рисование на экране (Ctrl+Shift+A или меню трея)"""
		if self.is_compiling:
			return
		self.annotation.toggle()

	def toggle_pause(self):
		"""Переключает паузу записи; панель рисования закрывается до старта захвата."""
		if self.is_compiling:
			return
		if self.annotation.state == "edit":
			self.annotation.close_edit(resume=False)

		if self.recorder.is_recording:
			self._apply_pause(self.recorder.toggle_pause(), show_window=True)
			self.update_idletasks()

	def _apply_pause(self, is_paused, show_window):
		"""Обновляет интерфейс под состояние паузы.

		show_window=True — обычная пауза: возвращаем/прячем главное окно.
		show_window=False — пауза из режима аннотаций: окно НЕ трогаем,
		чтобы сам процесс выбора инструментов не попал в видео."""
		if not is_paused and self.annotation.state == "edit":
			self.annotation.close_edit(resume=False)

		if is_paused:
			# --- ЗАПИСЬ НА ПАУЗЕ ---
			# 1. Меняем иконку кнопки на "Продолжить" (зеленый треугольник)
			self.btn_pause.configure(text="▶", fg_color="transparent", border_color="#2ecc71")

			if show_window:
				# 2. Прячем аннотации, чтобы не перекрывать главное окно
				self.annotation.suspend()

				# 3. ВОЗВРАЩАЕМ ОКНО НА ЭКРАН
				self.deiconify()
				self.focus_force()  # Переводим фокус на окно рекордера
				self.attributes("-topmost", True)  # Выводим поверх всех окон
				self.attributes("-topmost", False)  # Снимаем жесткую фиксацию, чтобы не спамить экран
		else:
			# --- ЗАПИСЬ ПРОДОЛЖАЕТСЯ ---
			# 1. Возвращаем стандартный оранжевый контур паузы
			self.btn_pause.configure(text="⏸", fg_color="transparent", border_color="#f39c12")

			if show_window:
				# 2. Возвращаем аннотации, если они были включены
				self.annotation.resume()

				# 3. СНОВА ПРЯЧЕМ ОКНО, чтобы оно не лезло в кадр
				self._hide_main_window()

	def annotation_pause(self):
		"""Ставит запись на паузу ИЗ РЕЖИМА АННОТАЦИЙ: без показа главного окна,
		запись останавливается до того, как появится панель инструментов"""
		if self.is_compiling:
			return
		if self.recorder.is_recording and not self.recorder.is_paused:
			self._apply_pause(self.recorder.toggle_pause(), show_window=False)
			self.update_idletasks()

	def annotation_resume(self):
		"""Возобновляет запись после скрытия панели инструментов"""
		if self.is_compiling:
			return
		if self.recorder.is_recording and self.recorder.is_paused:
			self._apply_pause(self.recorder.toggle_pause(), show_window=False)
			self.update_idletasks()

	def stop_recording(self):
		if self.is_compiling:
			return
		if not self.recorder.is_recording and not getattr(self.recorder, "_session_active", False):
			return
		# Спрашиваем, что делать с записью: сохранить / удалить / продолжить
		if self.recorder.is_recording:
			# Ставим захват на паузу ДО диалога — иначе окно вопроса
			# само попадало бы в видео
			was_edit = self.annotation.state == "edit"
			if was_edit:
				self.annotation.close_edit(resume=False)
			was_running = not self.recorder.is_paused or was_edit
			if not self.recorder.is_paused:
				self.recorder.toggle_pause()
			# Окно скрыто во время записи — показываем, чтобы диалог не ушёл за другие окна
			self.deiconify()
			self.attributes("-topmost", True)
			self.attributes("-topmost", False)
			# Ждём отпускания Space из хоткея: его автоповтор мог бы
			# мгновенно нажать «Да» в диалоге, и окно «не появлялось бы»
			t0 = time.time()
			while keyboard.is_pressed("space") and time.time() - t0 < 0.7:
				self.update()
				time.sleep(0.03)
			print("🛑 [Стоп] Диалог: Да — сохранить / Нет — без сохранения / Отмена — продолжить")
			answer = messagebox.askyesnocancel(tr("save_title"), tr("save_ask"))
			if answer is None:
				# Отмена — продолжаем запись с того же места. Главное окно
				# скрываем ДО возобновления захвата, чтобы оно не попало в кадр.
				if was_running:
					self._hide_main_window()
					if self.recorder.is_paused:
						self._apply_pause(self.recorder.toggle_pause(), show_window=False)
				return
			if not answer:
				self._discard_recording()
				return
		self.overlay_indicator.hide()
		self.annotation.hide_all()
		self.tray.hide()
		self.deiconify()
		self.btn_start.configure(state="normal")
		self.btn_pause.configure(text="⏸", state="disabled")
		self.btn_stop.configure(state="disabled")

		self._start_compiling_ui()
		self.recorder.stop(compile_callback=self._on_compile_done)

	def _discard_recording(self):
		"""Выход из записи без сохранения: временные кадры удаляются"""
		self.overlay_indicator.hide()
		self.annotation.hide_all()
		self.tray.hide()
		self.deiconify()
		self.btn_start.configure(state="normal")
		self.btn_pause.configure(text="⏸", state="disabled")
		self.btn_stop.configure(state="disabled")
		self.recorder.discard()
		print("🗑️ [Запись] Запись отменена без сохранения")

	def _tray_show_window(self):
		"""Показывает главное окно только на остановленной записи."""
		if self.annotation.state == "edit":
			self.annotation.close_edit(resume=False)
		if self.recorder.is_recording and not self.recorder.is_paused:
			self.toggle_pause()
			return
		self.deiconify()
		self.attributes("-topmost", True)
		self.attributes("-topmost", False)

	def _start_compiling_ui(self):
		"""Показывает модальное окно с прогресс-баром и блокирует остальной интерфейс"""
		if self._compiling_win is not None:
			return
		self.is_compiling = True
		self.title(f"Видеорекордер - {config.VERSION} | {tr('compiling_title')}")

		win = ctk.CTkToplevel(self)
		self._compiling_win = win
		win.title(tr("compiling_title"))
		win.geometry("340x120")
		win.resizable(False, False)
		win.transient(self)
		win.grab_set()  # блокирует главное окно до конца сборки
		win.protocol("WM_DELETE_WINDOW", lambda: None)  # закрыть нельзя
		try:
			win.iconbitmap(resource_path("icon.ico"))
		except Exception:
			pass

		frame = ctk.CTkFrame(win, fg_color="transparent")
		frame.pack(fill="both", expand=True, padx=20, pady=16)

		lbl = ctk.CTkLabel(frame, text=tr("compiling_title"), font=ctk.CTkFont(size=15, weight="bold"))
		lbl.pack(pady=(0, 4))
		lbl2 = ctk.CTkLabel(frame, text=tr("compiling_wait"), font=ctk.CTkFont(size=12),
							text_color="#7f8c8d")
		lbl2.pack(pady=(0, 10))

		bar = ctk.CTkProgressBar(frame, mode="indeterminate", width=280, height=12,
								 progress_color="#2ecc71")
		bar.pack()
		bar.start()

		win.update_idletasks()
		x = (self.winfo_screenwidth() - 340) // 2
		y = max((self.winfo_screenheight() - 120) // 2, 0)
		_set_native_position(win, x, y)

	def _stop_compiling_ui(self):
		"""Снимает блокировку интерфейса после завершения сборки"""
		self.is_compiling = False
		self.title(f"Видеорекордер - {config.VERSION}")
		win = self._compiling_win
		self._compiling_win = None
		if win is not None:
			try:
				win.grab_release()
				win.destroy()
			except Exception:
				pass

	def _on_compile_done(self, path):
		# Колбэк приходит из потока компиляции — обновляем UI только через очередь Tkinter,
		# иначе вставка пути в поле периодически теряется
		def _apply():
			try:
				self._stop_compiling_ui()
				self.entry_link.configure(state="normal")
				self.entry_link.delete(0, tk.END)
				if path:
					self.entry_link.insert(0, path)
				self.entry_link.configure(state="readonly")
				if not path:
					messagebox.showerror(tr("err_title"), tr("msg_compile_error"))
			except Exception as e:
				print(f"⚠️ Не удалось показать путь: {e}")
		try:
			self.after(0, _apply)
		except Exception:
			_apply()

	def open_editor(self):
		if self.is_compiling:
			return
		if self.recorder.is_recording or getattr(self.recorder, "_session_active", False):
			messagebox.showwarning(tr("dlg_recording_active"), tr("msg_editor_while_recording"))
			return
		video_path = self.recorder.get_source_video_path()
		if not video_path:
			messagebox.showwarning(tr("dlg_editor_title"), tr("dlg_no_frames"))
			return
		FrameEditorWindow(
			self, on_compile_needed_callback=self._compile_from_editor,
			video_path=video_path
		)

	def _compile_from_editor(self, kept_ranges=None):
		"""Сборка видео по кнопке «Собрать видео» из редактора в фоновом потоке."""
		if self.is_compiling:
			return
		self._start_compiling_ui()

		def _run_compile():
			try:
				self.recorder.compile_file(
					callback=self._on_compile_done, kept_ranges=kept_ranges
				)
			except Exception as exc:
				print(f"Ошибка сборки из редактора: {exc}")
				self._on_compile_done(None)

		threading.Thread(target=_run_compile, daemon=True).start()

	def _setup_hotkeys(self):
		# Очищаем старые триггеры на всякий случай и вешаем чистый вызов
		keyboard.add_hotkey("ctrl+space", lambda: self.after(0, self.toggle_pause))
		keyboard.add_hotkey("ctrl+shift+space", lambda: self.after(0, self.stop_recording))
		keyboard.add_hotkey("ctrl+shift+a", lambda: self.after(0, self.toggle_annotation))
		# Глобальный перехват клавиш — для плашки нажатых клавиш на видео
		keyboard.hook(self.recorder.on_key_event)

	def on_closing(self):
		if self.is_compiling:
			return
		self._save_window_position()
		if self._pos_save_job is not None:
			try:
				self.after_cancel(self._pos_save_job)
			except Exception:
				pass
			self._pos_save_job = None
		self.recorder.is_recording = False
		self.recorder.is_paused = False
		self.recorder._session_active = False
		self.overlay_indicator.hide()
		self.annotation.hide_all()
		self.tray.hide()
		keyboard.unhook_all()
		self.destroy()

	def _open_donate_link(self, event=None):
		webbrowser.open(tr("donate_link"))

	def _help_section(self, parent, header_key, body_key, **fmt):
		"""Рендерит одну секцию справки: жирный заголовок + обычный текст"""
		header = ctk.CTkLabel(parent, text=tr(header_key, **fmt), anchor="w",
							  font=ctk.CTkFont(size=12, weight="bold"))
		header.pack(fill="x", pady=(8, 1))
		body = ctk.CTkLabel(parent, text=tr(body_key, **fmt), anchor="w", justify="left",
							wraplength=430, font=ctk.CTkFont(size=12))
		body.pack(fill="x", pady=(0, 2))

	def show_help_window(self):
		"""Открывает модальное окно со справкой, донат-секцией и информацией о программе"""
		help_win = ctk.CTkToplevel(self)
		help_win.title(tr("help_title"))
		help_win.geometry("480x790")
		help_win.transient(self)  # Поверх главного окна
		help_win.grab_set()  # Блокирует основное окно, пока открыта справка
		try:
			help_win.iconbitmap(resource_path("icon.ico"))
		except Exception:
			pass

		# Контейнер с отступами
		frame = ctk.CTkFrame(help_win, fg_color="transparent")
		frame.pack(fill="both", expand=True, padx=20, pady=12)

		title = ctk.CTkLabel(frame, text=tr("help_intro", version=config.VERSION),
							 font=ctk.CTkFont(size=16, weight="bold"))
		title.pack(anchor="w", pady=(0, 4))

		# Секции справки с жирными заголовками
		self._help_section(frame, "help_h_logic", "help_b_logic")
		self._help_section(frame, "help_h_keys", "help_b_keys")
		self._help_section(frame, "help_h_annot", "help_b_annot")
		self._help_section(frame, "help_h_explorer", "help_b_explorer")
		self._help_section(frame, "help_h_status", "help_b_status")

		# Разделитель
		dev_line = ctk.CTkFrame(frame, height=2, fg_color=("#d4d4d4", "#3e3e3e"))
		dev_line.pack(fill="x", pady=(8, 8))

		# === СЕКЦИЯ ДОНАТА: QR-код + кликабельный заголовок-ссылка ===
		donate_frame = ctk.CTkFrame(frame, fg_color="transparent")
		donate_frame.pack(fill="x", pady=(0, 8))

		# QR-код (белая подложка, чтобы сканировался и на темной теме)
		qr_holder = ctk.CTkFrame(donate_frame, fg_color="white", corner_radius=6)
		qr_holder.pack(side="left", padx=(0, 14))
		try:
			qr_pil = Image.open(resource_path("kvmsoft-donate.png"))
			qr_img = ctk.CTkImage(light_image=qr_pil, dark_image=qr_pil, size=(100, 100))
			qr_label = ctk.CTkLabel(qr_holder, text="", image=qr_img)
			qr_label.image = qr_img
		except Exception:
			qr_label = ctk.CTkLabel(qr_holder, text="QR", width=100, height=100)
		qr_label.pack(padx=5, pady=5)

		# Текст справа от QR: заголовок является ссылкой
		donate_right = ctk.CTkFrame(donate_frame, fg_color="transparent")
		donate_right.pack(side="left", fill="both", expand=True)

		donate_title = ctk.CTkLabel(donate_right, text=f"🔗 {tr('donate_title')}", anchor="w",
									font=ctk.CTkFont(size=13, weight="bold"),
									text_color=("#1a73e8", "#4da3ff"), cursor="hand2")
		donate_title.pack(fill="x", pady=(8, 4))
		donate_title.bind("<Button-1>", self._open_donate_link)

		donate_hint = ctk.CTkLabel(donate_right, text=tr("donate_hint"), anchor="w", justify="left",
								   font=ctk.CTkFont(size=11), text_color="#7f8c8d")
		donate_hint.pack(fill="x")

		# Информация о разработчике и окружении — под текстом доната, чтобы не обрезалась
		about_label = ctk.CTkLabel(donate_right, text=tr("about_text"), anchor="w", justify="left",
								   font=ctk.CTkFont(size=11), text_color="#7f8c8d")
		about_label.pack(fill="x", pady=(8, 0), side="bottom")

		# Разделитель
		dev_line2 = ctk.CTkFrame(frame, height=2, fg_color=("#d4d4d4", "#3e3e3e"))
		dev_line2.pack(fill="x", pady=(6, 6))

		# Нижняя строка: только кнопка закрытия
		bottom_frame = ctk.CTkFrame(frame, fg_color="transparent")
		bottom_frame.pack(fill="x")

		btn_close = ctk.CTkButton(bottom_frame, text=tr("btn_ok"), width=90, command=help_win.destroy)
		btn_close.pack(side="right")

		# Фиксированная высота окна справки без лишней пустоты под кнопкой.
		help_height = 790
		screen_h = self.winfo_screenheight()
		final_h = min(help_height, screen_h - 80)
		x = (self.winfo_screenwidth() - 480) // 2
		y = max((screen_h - final_h) // 2, 0)
		help_win.geometry(f"480x{final_h}")
		_set_native_position(help_win, x, y)
		help_win.update_idletasks()
		help_win.resizable(False, False)


if __name__ == "__main__":
	app = MiniRecorderApp()
	app.mainloop()