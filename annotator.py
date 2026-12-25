# -*- coding: utf-8 -*-
"""
Живые аннотации на экране (в стиле Link-KVM 2.0).

Позволяет во время записи рисовать поверх рабочего стола: линию,
прямоугольник, эллипс, круг и текст, с выбором цвета и толщины линий.

КАК ЭТО УСТРОЕНО (два окна):
  • AnnotationDisplay — прозрачное окно-холст (ключевой цвет KEY_COLOR
	вырезается ОС). Показывает нарисованные фигуры. Для мыши «сквозное»
	(WS_EX_TRANSPARENT) — события на него никогда не приходят.
  • AnnotationInput  — окно-«ловушка» мыши с прозрачностью alpha=0.01
	(на экране и в видео почти незаметно). НЕНУЛЕВАЯ альфа обязательна:
	Windows при попиксельной прозрачности пропускает клики сквозь
	пиксели с нулевой альфой — именно поэтому раньше мышь уходила
	рабочему столу, а рисование не работало.

  Оба окна поверх всех окон. Мышь всегда попадает в верхнее hit-testable
  окно — AnnotationInput. Нарисованное попадает в запись автоматически:
  захват кадров (mss) снимает экран, где фигуры уже видны. Поток записи
  в recorder.py не трогаем — запись и рисование не мешают друг другу.

РЕЖИМЫ РАБОТЫ:
  «выбор» (edit) — запись автоматически на паузе, видна панель инструментов.
				  Панель в видео не попадает.
  «эфир» (live)  — нажатие кнопки мыши вне окна рисования скрывает панель
				   и возобновляет запись: рисование идёт в прямом эфире,
				   будто пользователь чертит из ниоткуда.
  «текст»        — клик инструментом «Текст»: появляется рамка с полем
				   ввода, запись ещё на паузе. Enter вставляет текст,
				   Esc отменяет — в обоих случаях рамка и панель
				   скрываются, запись продолжается. Фон поля прозрачный —
				   в видео видны только буквы (набранные на паузе).
  «закреплено» (pin) — Esc в эфире: подписи остаются на экране, мышь
				   снова управляет рабочим столом (окно ввода скрыто).
  «выключено»    — всё закрыто.

Горячие клавиши:
  Ctrl+Shift+A — включить/выключить рисование (можно и из меню трея).
  Esc          — закончить рисование.
"""

import ctypes
import os
import math
import time
import tkinter as tk
from tkinter import colorchooser

import customtkinter as ctk
import mss
from PIL import Image, ImageDraw, ImageFont, ImageTk

from config import resource_path
from lang import tr

# Ключевой цвет прозрачности. Именно этот цвет ОС делает невидимым,
# поэтому его нельзя использовать для рисования (см. _safe_color).
KEY_COLOR = "#ff00ff"

# Стандартная палитра быстрого выбора цвета
PALETTE = ["#e74c3c", "#f39c12", "#f1c40f", "#2ecc71",
		   "#1abc9c", "#3498db", "#9b59b6", "#ffffff"]


class ToolTip:
	"""Мини-подсказка при наведении (копия из главного окна, чтобы избежать циклического импорта)"""

	def __init__(self, widget, text):
		self.widget = widget
		self.text = text
		self.tip_window = None
		self.widget.bind("<Enter>", self.show_tip)
		self.widget.bind("<Leave>", self.hide_tip)

	def show_tip(self, event=None):
		if self.tip_window or not self.text:
			return
		x = self.widget.winfo_rootx() + 10
		y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
		tw = tk.Toplevel(self.widget)
		tw.wm_overrideredirect(True)
		tw.wm_geometry(f"{x:+d}{y:+d}")
		tw.attributes("-topmost", True)
		tk.Label(tw, text=self.text, background="#2c3e50", foreground="#ecf0f1",
				 font=("Arial", "9"), padx=6, pady=3).pack(fill="both", expand=True)
		self.tip_window = tw

	def hide_tip(self, event=None):
		tw = self.tip_window
		self.tip_window = None
		if tw:
			tw.destroy()


def _safe_color(color):
	"""Ключевой цвет невидим на холсте — подменяем его на близкий видимый"""
	if color and color.lower() == KEY_COLOR:
		return "#fe00fe"
	return color


_WINDIR = os.environ.get("WINDIR", r"C:\Windows")
_FONT_CANDIDATES = (
	os.path.join(_WINDIR, "Fonts", "seguib.ttf"),
	os.path.join(_WINDIR, "Fonts", "arialbd.ttf"),
	os.path.join(_WINDIR, "Fonts", "calibrib.ttf"),
)


def _text_to_image(text, color, font_size):
	"""Рендерит многострочный текст в картинку с ЖЁСТКИМИ краями.

	Штатный текст канваса антиалиасится с пурпурным фоном — края букв
	получались розовыми, и текст на видео «двоился» цветом. Здесь края
	бинаризуются: пиксель либо полностью цветной, либо прозрачный."""
	font = None
	for path in _FONT_CANDIDATES:
		try:
			font = ImageFont.truetype(path, font_size)
			break
		except Exception:
			continue
	if font is None:
		font = ImageFont.load_default()
	probe = Image.new("L", (8, 8))
	d = ImageDraw.Draw(probe)
	bbox = d.multiline_textbbox((0, 0), text, font=font)
	w = max(1, bbox[2] - bbox[0] + 2)
	h = max(1, bbox[3] - bbox[1] + 2)
	mask = Image.new("L", (w, h), 0)
	d = ImageDraw.Draw(mask)
	d.multiline_text((-bbox[0], -bbox[1]), text, font=font, fill=255)
	# Порог 110: тонкие штрихи 12-го размера не пропадают,
	# но и розовая «дымка» антиалиасинга не остаётся
	mask = mask.point(lambda a: 255 if a >= 110 else 0)
	rgb = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
	img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
	solid = Image.new("RGBA", (w, h), rgb + (255,))
	img.paste(solid, (0, 0), mask)
	return img


class TextEntryWindow:
	"""Плавающее поле ввода текста — появляется в точке клика на холсте.

	Фон окна вырезается ключевым цветом (прозрачный), поэтому видны
	только сами буквы и цветная рамка поля.
	"""

	def __init__(self, manager, x, y):
		self.manager = manager
		self.x, self.y = x, y

		self.win = tk.Toplevel()
		self.win.wm_overrideredirect(True)
		self.win.attributes("-topmost", True, "-transparentcolor", KEY_COLOR)
		# Поле НЕВИДИМОЕ (глифы вырезаются ключевым цветом): сами буквы рисует
		# холст через update_text_preview — иначе ClearType-антисмешивание
		# шрифта с пурпурным фоном давало «двойной» текст с цветными краями
		self.entry = tk.Text(self.win, bg=KEY_COLOR, fg=KEY_COLOR,
							 insertbackground=KEY_COLOR,
							 font=("Segoe UI", manager.font_size(), "bold"),
							 bd=0, highlightthickness=0, wrap="none",
							 width=8, height=1, padx=0, pady=0,
							 spacing1=0, spacing2=0, spacing3=0)
		self.entry.pack(padx=2, pady=2)

		# Переводим координаты холста в абсолютные экранные
		off_x = manager.display.offset_x
		off_y = manager.display.offset_y
		self.win.geometry(f"{off_x + x:+d}{off_y + y:+d}")

		self.entry.focus_set()
		self.entry.bind("<KeyRelease>", self._on_type)
		self.entry.bind("<Return>", self._on_return)
		self.entry.bind("<Escape>", self._cancel)
		# Клик мимо поля (фокус ушёл) — фиксируем текст
		self.entry.bind("<FocusOut>", self._commit)

	def _text(self):
		"""Текст поля без завершающего перевода строки"""
		return self.entry.get("1.0", "end-1c")

	def _autofit(self):
		"""Подгоняем размеры поля под содержимое (многострочность)"""
		lines = self._text().split("\n")
		self.entry.configure(width=max(8, max(len(l) for l in lines) + 1),
							 height=max(1, len(lines)))

	def _on_return(self, event=None):
		"""Enter — зафиксировать текст; Shift+Enter — перевод строки"""
		if event is not None and (event.state & 0x0001):  # Shift
			self.win.after_idle(self._autofit)
			return None  # разрешаем вставку перевода строки
		self._commit()
		return "break"

	def _on_type(self, event=None):
		"""Каждая нажатая клавиша — обновляем текст с рамкой на холсте"""
		self.manager.update_text_preview(self.x, self.y, self._text())

	def _commit(self, event=None):
		"""Enter / клик мимо поля: текст вставляется, рамка скрывается,
		панель скрывается, запись продолжается"""
		if self.win is None:
			return
		text = self._text().strip()
		self.destroy()
		if text:
			self.manager.commit_text(self.x, self.y, text)
		else:
			self.manager.cancel_text_session()

	def _cancel(self, event=None):
		"""Esc: вставка текста отменяется, панель скрывается, запись продолжается"""
		if self.win is None:
			return
		self.destroy()
		self.manager.cancel_text_session()

	def destroy(self):
		win = self.win
		self.win = None
		if win is not None:
			try:
				win.destroy()
			except Exception:
				pass
		if self.manager.text_entry is self:
			self.manager._clear_text_preview()
			self.manager.text_entry = None


class AnnotationToolbar:
	"""Панель инструментов рисования — маленькое окно поверх экрана.
	Видна ТОЛЬКО на паузе записи — в видео не попадает никогда."""

	WIDTH = 790
	HEIGHT = 112

	def __init__(self, manager, vmon):
		self.manager = manager
		self.color_buttons = {}
		self.tool_buttons = {}

		self.win = ctk.CTkToplevel(manager.app)
		self.win.wm_overrideredirect(True)
		self.win.attributes("-topmost", True)
		self.win.resizable(False, False)
		# Esc работает и когда фокус на панели
		self.win.bind("<Escape>", lambda e: self.manager.pin())
		try:
			self.win.iconbitmap(resource_path("icon.ico"))
		except Exception:
			pass

		frame = ctk.CTkFrame(self.win)
		frame.pack(padx=6, pady=6)

		# === Ряд 1: инструменты ===
		tools_row = ctk.CTkFrame(frame, fg_color="transparent")
		tools_row.pack(fill="x", pady=(0, 4))

		for tool, label in (("line", tr("ann_line")), ("rect", tr("ann_rect")),
							("ellipse", tr("ann_ellipse")), ("circle", tr("ann_circle")),
							("text", tr("ann_text")), ("callout", tr("ann_callout"))):
			btn = ctk.CTkButton(tools_row, text=label, width=72, height=26,
								font=ctk.CTkFont(size=12),
								command=lambda t=tool: self.select_tool(t))
			btn.pack(side="left", padx=2)
			ToolTip(btn, tr(f"ann_tip_{tool}"))
			self.tool_buttons[tool] = btn

		ctk.CTkLabel(tools_row, text="", width=2).pack(side="left")
		self.btn_close = ctk.CTkButton(tools_row, text="✕", width=34, height=26,
										 fg_color="transparent", border_width=2,
										 border_color="#e74c3c",
										 command=lambda: self.manager.hide_all(resume=True))
		self.btn_close.pack(side="right", padx=2)
		ToolTip(self.btn_close, tr("ann_tip_close"))

		# === Ряд 2: цвет, толщина, управление ===
		style_row = ctk.CTkFrame(frame, fg_color="transparent")
		style_row.pack(fill="x")

		for col in PALETTE:
			btn = ctk.CTkButton(style_row, text="", width=24, height=24,
								fg_color=col, hover_color=col,
								command=lambda c=col: self.select_color(c))
			btn.pack(side="left", padx=1)
			self.color_buttons[col] = btn

		self.btn_chooser = ctk.CTkButton(style_row, text="🎨", width=34, height=24,
										 command=self._choose_color)
		self.btn_chooser.pack(side="left", padx=(4, 8))
		ToolTip(self.btn_chooser, tr("ann_tip_color"))

		self.lbl_width_text = ctk.CTkLabel(style_row, text=tr("ann_width"), font=ctk.CTkFont(size=12))
		self.lbl_width_text.pack(side="left")
		self.lbl_width = ctk.CTkLabel(style_row, text=str(manager.width),
									  font=ctk.CTkFont(size=12, weight="bold"), width=20)
		self.lbl_width.pack(side="left", padx=(2, 2))
		self.slider = ctk.CTkSlider(style_row, from_=1, to=12, number_of_steps=11,
									width=90, command=self._on_width)
		self.slider.set(manager.width)
		self.slider.pack(side="left", padx=(0, 8))

		self.btn_undo = ctk.CTkButton(style_row, text=tr("ann_undo"), width=64, height=24,
									  command=self.manager.undo)
		self.btn_undo.pack(side="left", padx=2)
		ToolTip(self.btn_undo, tr("ann_tip_undo"))

		self.btn_clear = ctk.CTkButton(style_row, text="🗑", width=34, height=24,
									   fg_color="transparent", border_width=2,
									   border_color="#e67e22",
									   command=self.manager.clear)
		self.btn_clear.pack(side="left", padx=2)
		ToolTip(self.btn_clear, tr("ann_tip_clear"))

		# Таймер жизни подписей: 1–10 с (автоисчезновение) или вручную
		self.lifetime_values = [f"{n} {tr('ann_sec')}" for n in (1, 2, 3, 4, 5, 10)] + [tr("ann_lt_manual")]
		self.combo_lifetime = ctk.CTkComboBox(style_row, values=self.lifetime_values,
											  width=80, height=24, state="readonly",
											  command=self._on_lifetime)
		self.combo_lifetime.set(self.lifetime_values[self._lifetime_index()])
		self.combo_lifetime.pack(side="left", padx=(8, 0))
		ToolTip(self.combo_lifetime, tr("ann_tip_lifetime"))

		# Подсказка по горячим клавишам внизу панели
		hint = ctk.CTkLabel(frame, text=tr("ann_hint"), font=ctk.CTkFont(size=11),
							text_color="#7f8c8d")
		hint.pack(fill="x", pady=(4, 0))

		# Рамка строго под содержимое — без пустых боков.
		# Размеры узнаём у Tk после построения интерфейса
		self.win.update_idletasks()
		w = self.win.winfo_reqwidth()
		h = self.win.winfo_reqheight()
		x = vmon["left"] + max((vmon["width"] - w) // 2, 0)
		y = vmon["top"] + 12
		self.win.geometry(f"{w}x{h}{x:+d}{y:+d}")

		# Панель таскается за ЛЮБОЙ фон: окно, ряды, подписи, подсказку.
		# Курсор-«перекрестие» стоит ровно там, где перетаскивание работает.
		# У CTk-виджетов видимая часть — внутренний canvas, поэтому биндим и его
		self._drag_offset = None
		self._drag_targets = set()
		for widget in (self.win, frame, tools_row, style_row, hint,
					   self.lbl_width, self.lbl_width_text):
			self._bind_drag(widget)

	def _bind_drag(self, widget):
		"""Вешает перетаскивание панели на виджет и его внутренний canvas
		(у CTk-виджетов события мыши приходят именно на canvas)"""
		targets = [widget]
		inner = getattr(widget, "_canvas", None)
		if inner is not None:
			targets.append(inner)
		for t in targets:
			self._drag_targets.add(t)
			try:
				t.configure(cursor="fleur")
			except Exception:
				pass
			t.bind("<ButtonPress-1>", self._start_drag)
			t.bind("<B1-Motion>", self._on_drag)

		self._refresh_tool_buttons()
		self._refresh_color_buttons()

	def _start_drag(self, event):
		# Биндинг Toplevel срабатывает и для дочерних виджетов. Разрешаем
		# перетаскивание только с фоновых областей, не с бегунка и кнопок.
		if event.widget not in self._drag_targets:
			self._drag_offset = None
			return
		self._drag_offset = (event.x_root - self.win.winfo_x(),
							 event.y_root - self.win.winfo_y())

	def _on_drag(self, event):
		if event.widget not in self._drag_targets:
			return
		if self._drag_offset:
			ox, oy = self._drag_offset
			self.win.geometry(f"{event.x_root - ox:+d}{event.y_root - oy:+d}")

	def _lifetime_index(self):
		"""Индекс выбранного таймера — выбор НЕ сбрасывается между
		открытиями панели (значение живёт в manager.lifetime)"""
		try:
			return [1, 2, 3, 4, 5, 10, 0].index(self.manager.lifetime)
		except ValueError:
			return 6  # «Ручн.»

	def _on_lifetime(self, value):
		if value in self.lifetime_values:
			idx = self.lifetime_values.index(value)
			self.manager.lifetime = [1, 2, 3, 4, 5, 10, 0][idx]

	# --- Обновление состояния кнопок ---
	def _refresh_tool_buttons(self):
		for name, btn in self.tool_buttons.items():
			active = (name == self.manager.tool)
			btn.configure(border_width=2,
						  border_color="#f1c40f" if active else "#3a3a3a")

	def _refresh_color_buttons(self):
		for col, btn in self.color_buttons.items():
			active = (col.lower() == self.manager.color.lower())
			# border_color не принимает "transparent" — у неактивных кнопок
			# рамку просто прячем нулевой толщиной
			btn.configure(border_width=2 if active else 0,
						  border_color="#ffffff" if active else col)

	# --- Обработчики ---
	def select_tool(self, tool):
		self.manager.tool = tool
		self._refresh_tool_buttons()

	def select_color(self, color):
		self.manager.color = _safe_color(color)
		self._refresh_color_buttons()

	def _choose_color(self):
		rgb, hex_color = colorchooser.askcolor(parent=self.win,
											   title=tr("ann_tip_color"))
		if hex_color:
			self.select_color(hex_color)

	def _on_width(self, value):
		self.manager.width = max(1, int(round(value)))
		self.lbl_width.configure(text=str(self.manager.width))

	# --- Видимость ---
	def show(self):
		self.win.deiconify()
		self.win.lift()  # поверх окна-«ловушки» мыши

	def hide(self):
		self.win.withdraw()

	def destroy(self):
		if self.win is not None:
			try:
				self.win.destroy()
			except Exception:
				pass
			self.win = None


class AnnotationDisplay:
	"""Прозрачное окно-холст поверх всего виртуального экрана.

	Показывает нарисованные фигуры. Сквозное для мыши (WS_EX_TRANSPARENT) —
	все события мыши получает соседнее невидимое окно AnnotationInput.
	"""

	def __init__(self, manager, vmon):
		self.manager = manager
		self.offset_x = vmon["left"]
		self.offset_y = vmon["top"]

		self.win = tk.Toplevel()
		self.win.wm_overrideredirect(True)
		self.win.attributes("-topmost", True, "-transparentcolor", KEY_COLOR)
		self.win.geometry(f"{vmon['width']}x{vmon['height']}{self.offset_x:+d}{self.offset_y:+d}")

		self.canvas = tk.Canvas(self.win, bg=KEY_COLOR, highlightthickness=0, cursor="arrow")
		self.canvas.pack(fill="both", expand=True)
		self._images = []  # ссылки на PhotoImage — без них картинки съедает сборщик мусора

		self._set_click_through(True)

	def _set_click_through(self, enable):
		"""WS_EX_TRANSPARENT: мышь пропускаем окну ввода ниже"""
		try:
			hwnd = int(self.win.frame(), 16)
			user32 = ctypes.windll.user32
			user32.GetWindowLongW.restype = ctypes.c_long
			GWL_EXSTYLE = -20
			WS_EX_TRANSPARENT = 0x00000020
			style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
			style = (style | WS_EX_TRANSPARENT) if enable else (style & ~WS_EX_TRANSPARENT)
			user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
		except Exception:
			pass

	def redraw(self):
		self.canvas.delete("all")
		self._images = []  # старые PhotoImage больше не нужны
		for shape in self.manager.shapes:
			self._draw_shape(shape)

	def _draw_shape(self, shape, preview=False):
		"""Рисует фигуру на канвасе; возвращает id созданного элемента"""
		stype = shape["type"]
		color = shape["color"]
		width = shape["width"]
		coords = shape["coords"]
		dash = (4, 4) if preview else None
		if stype == "line":
			return self.canvas.create_line(*coords, fill=color, width=width, dash=dash)
		if stype == "rect":
			return self.canvas.create_rectangle(*coords, outline=color, width=width, dash=dash)
		if stype == "ellipse":
			return self.canvas.create_oval(*coords, outline=color, width=width, dash=dash)
		if stype == "circle":
			x0, y0, x1, y1 = coords
			side = max(abs(x1 - x0), abs(y1 - y0))
			x1 = x0 + side * (1 if x1 >= x0 else -1)
			y1 = y0 + side * (1 if y1 >= y0 else -1)
			return self.canvas.create_oval(x0, y0, x1, y1,
										   outline=color, width=width, dash=dash)
		if stype == "text":
			x, y = coords
			img = _text_to_image(shape["text"], color, shape["font"])
			photo = ImageTk.PhotoImage(img)
			self._images.append(photo)
			return self.canvas.create_image(x, y, image=photo, anchor="nw")
		if stype == "callout":
			# Текст в ТОНКОЙ рамке + стрелка от рамки к точке-«цели»
			x, y = coords
			ax, ay = shape["anchor"]
			img = _text_to_image(shape["text"], color, shape["font"])
			photo = ImageTk.PhotoImage(img)
			self._images.append(photo)
			tid = self.canvas.create_image(x, y, image=photo, anchor="nw")
			bbox = self.canvas.bbox(tid)
			if not bbox:
				return tid
			pad = 4
			rx0, ry0, rx1, ry1 = bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad
			self.canvas.create_rectangle(rx0, ry0, rx1, ry1,
										 outline=color, width=1, dash=dash)
			# Ближайшая к цели точка рамки — от неё и пойдёт стрелка.
			# Если цель попала внутрь рамки — нулевую стрелку не рисуем
			if rx0 <= ax <= rx1 and ry0 <= ay <= ry1:
				return tid
			bx = min(max(ax, rx0), rx1)
			by = min(max(ay, ry0), ry1)
			return self.canvas.create_line(bx, by, ax, ay, fill=color, width=width,
										   arrow="last", dash=dash)
		return None

	def withdraw(self):
		self.win.withdraw()

	def deiconify(self):
		self.win.deiconify()

	def destroy(self):
		if self.win is not None:
			try:
				self.win.destroy()
			except Exception:
				pass
			self.win = None


class AnnotationInput:
	"""Почти невидимое окно-«ловушка» мыши (alpha=0.01).

	ВАЖНО: Windows при попиксельной прозрачности (UpdateLayeredWindow)
	проверяет попадание мыши ДО отправки сообщений окну — пиксели с
	НУЛЕВОЙ альфой клики пропускают насквозь. Поэтому:
	  • alpha=0.0 НЕ подходит (окно стало бы полностью сквозным для мыши);
	  • alpha=0.01 (ненулевая!) — окно ловит мышь, а на экране и в видео
		его практически не видно (затемнение ~1%).

	В режиме рисования окно перехватывает мышь; при закреплении (pin)
	просто прячется, отдавая управление рабочему столу.
	"""

	def __init__(self, manager, vmon):
		self.manager = manager

		self.win = tk.Toplevel()
		self.win.wm_overrideredirect(True)
		self.win.attributes("-topmost", True, "-alpha", 0.01)
		self.win.geometry(f"{vmon['width']}x{vmon['height']}{vmon['left']:+d}{vmon['top']:+d}")

		self.canvas = tk.Canvas(self.win, bg="#000000", highlightthickness=0, cursor="cross")
		self.canvas.pack(fill="both", expand=True)

		self.canvas.bind("<ButtonPress-1>", lambda e: manager.on_press(e.x, e.y))
		self.canvas.bind("<B1-Motion>", lambda e: manager.on_motion(e.x, e.y))
		self.canvas.bind("<ButtonRelease-1>", lambda e: manager.on_release(e.x, e.y))
		self.win.bind("<Escape>", lambda e: manager.pin())

		# Окно ввода должно быть ВЫШЕ холста отображения
		self.win.lift()
		print(f"🎨 [Аннотации] Окно ввода создано: {vmon['width']}x{vmon['height']}"
			  f"+{vmon['left']}+{vmon['top']}, alpha=0.01")

	def set_active(self, on):
		"""on=True — окно ловит мышь (рисование); on=False — прячем окно,
		мышь снова управляет рабочим столом"""
		if on:
			self.win.deiconify()
			self.canvas.configure(cursor="cross")
			# Фокус клавиатуры обязателен: иначе Esc уходит в другое окно
			# и режим рисования не выключается
			try:
				self.win.focus_force()
			except Exception:
				pass
		else:
			self.win.withdraw()

	def withdraw(self):
		self.win.withdraw()

	def deiconify(self):
		self.win.deiconify()

	def destroy(self):
		if self.win is not None:
			try:
				self.win.destroy()
			except Exception:
				pass
			self.win = None


class AnnotationManager:
	"""Управляет аннотациями: состояние, фигуры, окна отображения и ввода,
	панель инструментов"""

	def __init__(self, app):
		self.app = app
		self.state = "off"        # off / edit (панель видна, запись на паузе) / live / pin
		self.shapes = []          # Список нарисованных фигур (словари)
		self.tool = "line"
		self.color = "#f1c40f"
		self.width = 3
		self.display = None       # Окно-холст (видит зритель и видео)
		self.input = None         # Невидимое окно ввода мыши
		self.toolbar = None
		self.text_entry = None
		self._suspended = False
		self._paused_by_edit = False
		self._drew_something = False
		self._start = None        # Начало текущего штриха (координаты холста)
		self._preview_id = None   # id превью-фигуры на канвасе
		self._vmon = None
		self.lifetime = 0         # Время жизни подписей в секундах; 0 = вручную (не исчезают)
		self._expiry_job = None   # Таймер проверки автоисчезновения
		self._text_preview_ids = []  # id превью текста и рамки на холсте
		self._callout_anchor = None  # точка-«цель» выноски (куда указывает стрелка)
		self._callout_line = None    # id пунктирной линии при оттяжке выноски
		self._text_preview_photos = []  # ссылки на PhotoImage превью текста

	# === Переключение режимов ===
	def toggle(self):
		if self._suspended:
			return
		if self.state == "edit":
			self._finish_edit_session()
		else:
			self.show_edit()

	def show_edit(self):
		"""Открывает панель рисования и ставит запись на паузу, если она ещё идёт."""
		already_paused = self.app.recorder.is_recording and self.app.recorder.is_paused
		self._paused_by_edit = bool(self.app.recorder.is_recording and not already_paused)
		# Останавливаем захват до появления окна ввода и панели инструментов.
		if self._paused_by_edit:
			self.app.annotation_pause()

		self._suspended = False
		self._ensure_windows()
		self.state = "edit"
		self.input.set_active(True)
		self.toolbar.show()
		self._schedule_expiry()

	def pin(self):
		"""Esc вне панели закрепляет подписи и отдаёт мышь рабочему столу."""
		self._destroy_text_entry()
		self._clear_transient_canvas()
		if self.state == "off":
			return
		if self.state == "edit":
			self._finish_edit_session()
			return
		self.state = "pin"
		if self.input:
			self.input.set_active(False)

	def hide_all(self, resume=False):
		"""Убирает аннотации с экрана. Паузу снимает только по явному resume=True."""
		should_resume = bool(resume and self._paused_by_edit)
		self.state = "off"
		self._paused_by_edit = False
		self._suspended = False
		self.shapes = []
		self._start = None
		self._preview_id = None
		self._callout_anchor = None
		self._callout_line = None
		self._cancel_expiry()
		self._destroy_text_entry()
		if self.toolbar:
			self.toolbar.destroy()
			self.toolbar = None
		if self.input:
			self.input.destroy()
			self.input = None
		if self.display:
			self.display.destroy()
			self.display = None
		if should_resume and self._can_resume_owned_pause():
			self.app.annotation_resume()

	def close_edit(self, resume=False):
		"""Закрывает панель рисования; по умолчанию текущая пауза сохраняется."""
		self._finish_edit_session(resume=resume)

	def _can_resume_owned_pause(self):
		return self.app.recorder.is_recording and self.app.recorder.is_paused

	def _clear_transient_canvas(self):
		if not self.display:
			return
		for item_id in (self._preview_id, self._callout_line):
			if item_id is not None:
				try:
					self.display.canvas.delete(item_id)
				except Exception:
					pass
		self._preview_id = None
		self._callout_line = None

	def _finish_edit_session(self, resume=None):
		"""Убирает панель и окно ввода до возобновления захвата."""
		if self.state != "edit":
			return
		should_resume = self._paused_by_edit if resume is None else bool(resume)

		self._suspended = False
		self._destroy_text_entry()
		self._clear_transient_canvas()
		if self.toolbar:
			self.toolbar.hide()
		if self.input:
			self.input.set_active(False)
		self._paused_by_edit = False

		if self.shapes:
			self.state = "pin"
			if self.display:
				self.display.deiconify()
				self.display.redraw()
		else:
			self.state = "off"
			if self.toolbar:
				self.toolbar.destroy()
				self.toolbar = None
			if self.input:
				self.input.destroy()
				self.input = None
			if self.display:
				self.display.destroy()
				self.display = None

		if should_resume and self._can_resume_owned_pause():
			self.app.annotation_resume()

	# === Пауза записи: прячем аннотации, чтобы не перекрывать главное окно ===
	def suspend(self):
		if self.state == "off" or self.state == "edit":
			return
		self._suspended = True
		self._destroy_text_entry()
		if self.display:
			self.display.withdraw()
		if self.input:
			self.input.withdraw()
		if self.toolbar:
			self.toolbar.hide()

	def resume(self):
		if not self._suspended:
			return
		self._suspended = False
		if self.state == "off":
			return
		if self.display:
			self.display.deiconify()
		if self.input and self.state == "live" and self.app.recorder.is_paused:
			self.input.deiconify()
		if self.toolbar and self.state == "edit" and self.app.recorder.is_paused:
			self.toolbar.show()

	# === События мыши (приходят из окна ввода) ===
	def on_press(self, x, y):
		if self.state not in ("edit", "live"):
			return
		if self.text_entry:
			# Клик мимо поля текста — сначала фиксируем его, дальше по новому клику
			self.text_entry._commit()
			return
		if self.tool == "text":
			self.request_text(x, y)
			return
		if self.tool == "callout":
			# Выноска: НАЖАЛИ на объект (это точка-«цель» стрелки),
			# дальше тянем в сторону — там появится текст в рамке
			self._callout_anchor = (x, y)
			if self.display:
				self._callout_line = self.display.canvas.create_line(
					x, y, x, y, fill=self.color, width=1, dash=(4, 4))
			return
		# Рисуем, НЕ снимая паузу: запись продолжится только по Esc /
		# повторному Ctrl+Shift+A — тогда все элементы попадут в видео
		self._start = (x, y)
		self._preview_id = self._preview_shape(x, y)

	def on_motion(self, x, y):
		if self._callout_line is not None:
			ax, ay = self._callout_anchor
			self.display.canvas.coords(self._callout_line, ax, ay, x, y)
			return
		if self._start is None:
			return
		if self._preview_id:
			self.display.canvas.delete(self._preview_id)
		self._preview_id = self._preview_shape(x, y)

	def _raise_toolbar(self):
		"""Панель должна быть ВЫШЕ окна-«ловушки» мыши. Клик по холсту
		поднимает ловушку над панелью (так работает Windows), и кнопки
		перестают нажиматься — возвращаем панель наверх после каждого штриха"""
		if self.toolbar and self.toolbar.win is not None and self.state == "edit":
			try:
				self.toolbar.win.lift()
			except Exception:
				pass

	def on_release(self, x, y):
		if self._callout_line is not None:
			# Отпустили: пунктир убрали, в точке отпускания открываем поле текста
			try:
				self.display.canvas.delete(self._callout_line)
			except Exception:
				pass
			self._callout_line = None
			ax, ay = self._callout_anchor
			self._callout_anchor = None
			if math.hypot(x - ax, y - ay) < 5:
				return  # почти не оттянули — выноску не создаём
			# request_text сбрасывает якорь через _destroy_text_entry —
			# поэтому цель стрелки задаём ПОСЛЕ открытия поля текста
			self.request_text(x, y)
			self._callout_anchor = (ax, ay)  # для превью стрелки при наборе
			self._raise_toolbar()
			return
		if self._start is None:
			return
		if self._preview_id:
			self.display.canvas.delete(self._preview_id)
		self._preview_id = None
		x0, y0 = self._start
		self._start = None
		shape = self._build_shape(x0, y0, x, y, final=True)
		if shape:
			self.add_shape(shape)
		self._raise_toolbar()

	def _preview_shape(self, x, y):
		shape = self._build_shape(self._start[0], self._start[1], x, y, final=False)
		if shape:
			return self.display._draw_shape(shape, preview=True)
		return None

	def _build_shape(self, x0, y0, x1, y1, final):
		"""Формирует фигуру из координат мыши; final=True — проверяет минимальный размер"""
		tool = self.tool
		color = self.color
		width = self.width
		if tool == "line":
			if final and math.hypot(x1 - x0, y1 - y0) < 5:
				return None
			return {"type": "line", "coords": (x0, y0, x1, y1), "color": color, "width": width}
		if tool in ("rect", "ellipse"):
			if final and (abs(x1 - x0) < 5 or abs(y1 - y0) < 5):
				return None
			return {"type": tool, "coords": (x0, y0, x1, y1), "color": color, "width": width}
		if tool == "circle":
			# Круг рисуется как эллипс: от угла с растягиванием,
			# сторона квадрата = большая из сторон рамки выделения
			if final and abs(x1 - x0) < 5 and abs(y1 - y0) < 5:
				return None
			return {"type": "circle", "coords": (x0, y0, x1, y1), "color": color, "width": width}
		return None

	def _apply_lifetime(self, shape):
		"""Если выбран авто-режим (1–10 с), помечаем фигуру сроком исчезновения"""
		if self.lifetime > 0:
			shape["expire_at"] = time.time() + self.lifetime
		return shape

	def _schedule_expiry(self):
		if self._expiry_job is None:
			self._last_tick = time.time()
			self._expiry_job = self.app.after(300, self._expire_tick)

	def _expire_tick(self):
		"""Каждые 300 мс удаляет фигуры, у которых вышло время жизни.
		Пока открыта панель аннотаций (запись на паузе) таймер ЗАМОРОЖЕН:
		сроки всех фигур просто сдвигаются вперёд на прошедшее время"""
		self._expiry_job = None
		now = time.time()
		dt = now - getattr(self, "_last_tick", now)
		self._last_tick = now
		if self.state == "edit" or self._suspended:
			for s in self.shapes:
				if s.get("expire_at"):
					s["expire_at"] += dt
		else:
			before = len(self.shapes)
			self.shapes = [s for s in self.shapes
						   if not s.get("expire_at") or s["expire_at"] > now]
			if len(self.shapes) != before and self.display:
				self.display.redraw()
		if self.state != "off":
			self._schedule_expiry()

	def _cancel_expiry(self):
		if self._expiry_job is not None:
			try:
				self.app.after_cancel(self._expiry_job)
			except Exception:
				pass
			self._expiry_job = None

	# === Фигуры ===
	def add_shape(self, shape):
		self.shapes.append(self._apply_lifetime(shape))
		if self.display:
			self.display.redraw()

	def undo(self):
		if self.shapes:
			self.shapes.pop()
			if self.display:
				self.display.redraw()

	def clear(self):
		self.shapes = []
		if self.display:
			self.display.redraw()

	# === Текст ===
	def font_size(self):
		"""Размер шрифта текста: 12 при минимальной толщине линии,
		ровная пропорциональная шкала до 36 при максимальной"""
		return round(12 + (self.width - 1) * 24 / 11)

	def request_text(self, x, y):
		"""Клик инструментом «Текст»: появляется рамка с полем ввода.
		Запись остаётся на паузе — видео продолжится только после Enter/Esc"""
		if self.state != "edit":
			return
		self._destroy_text_entry()
		self.text_entry = TextEntryWindow(self, x, y)

	def commit_text(self, x, y, text):
		"""Enter: текст вставлен. Сессия ПРОДОЛЖАЕТСЯ — панель открыта,
		запись на паузе, можно добавлять следующие элементы.
		Если тянули выноску — добавляем стрелку к рамке"""
		anchor = self._callout_anchor
		self._callout_anchor = None
		if anchor is not None:
			shape = {"type": "callout", "coords": (x, y), "anchor": anchor,
					 "color": self.color, "width": self.width,
					 "text": text, "font": self.font_size()}
		else:
			shape = {"type": "text", "coords": (x, y),
					 "color": self.color, "width": self.width,
					 "text": text, "font": self.font_size()}
		self.shapes.append(self._apply_lifetime(shape))
		if self.display:
			self.display.redraw()
		self._raise_toolbar()

	def cancel_text_session(self):
		"""Esc в поле текста: отменена только вставка — сессия рисования
		продолжается, панель остаётся открытой"""
		self._callout_anchor = None
		self._raise_toolbar()

	def update_text_preview(self, x, y, text):
		"""Рисует на холсте набираемый текст и рамку вокруг него —
		вместо видимого поля ввода (у него шрифт двоился)"""
		self._clear_text_preview()
		if not self.display or not text:
			return
		canvas = self.display.canvas
		font_size = self.font_size()
		img = _text_to_image(text, self.color, font_size)
		photo = ImageTk.PhotoImage(img)
		self._text_preview_photos.append(photo)
		tid = canvas.create_image(x, y, image=photo, anchor="nw")
		bbox = canvas.bbox(tid)
		if bbox:
			pad = 4
			rid = canvas.create_rectangle(bbox[0] - pad, bbox[1] - pad,
										  bbox[2] + pad, bbox[3] + pad,
										  outline=self.color, width=1, dash=(4, 2))
			self._text_preview_ids = [rid, tid]
			if self._callout_anchor is not None:
				# Превью стрелки выноски: от ближайшей точки рамки к цели
				ax, ay = self._callout_anchor
				if not (bbox[0] - pad <= ax <= bbox[2] + pad
						and bbox[1] - pad <= ay <= bbox[3] + pad):
					bx = min(max(ax, bbox[0] - pad), bbox[2] + pad)
					by = min(max(ay, bbox[1] - pad), bbox[3] + pad)
					aid = canvas.create_line(bx, by, ax, ay, fill=self.color,
											 width=self.width, arrow="last", dash=(4, 2))
					self._text_preview_ids.append(aid)
		else:
			self._text_preview_ids = [tid]

	def _clear_text_preview(self):
		if self.display:
			for i in self._text_preview_ids:
				try:
					self.display.canvas.delete(i)
				except Exception:
					pass
		self._text_preview_ids = []
		self._text_preview_photos = []

	def _destroy_text_entry(self):
		self._clear_text_preview()
		self._callout_anchor = None
		if self.text_entry:
			self.text_entry.destroy()

	# === Служебное ===
	def _ensure_windows(self):
		if self._vmon is None:
			with mss.MSS() as sct:
				self._vmon = dict(sct.monitors[0])
		if self.display is None or self.display.win is None:
			self.display = AnnotationDisplay(self, self._vmon)
			self.display.redraw()
		else:
			self.display.deiconify()
		if self.input is None or self.input.win is None:
			self.input = AnnotationInput(self, self._vmon)
		else:
			self.input.deiconify()
		if self.toolbar is None or self.toolbar.win is None:
			self.toolbar = AnnotationToolbar(self, self._vmon)
