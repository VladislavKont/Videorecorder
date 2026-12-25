import math
import os
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk
import cv2
from PIL import Image

import config
from config import resource_path
from lang import tr


class ToolTip:
	"""Мини-подсказка при наведении (аналогична главному окну)."""

	def __init__(self, widget, text):
		self.widget = widget
		self.text = text
		self.tip_window = None
		self.widget.bind("<Enter>", self.show_tip)
		self.widget.bind("<Leave>", self.hide_tip)

	def show_tip(self, event=None):
		if self.tip_window or not self.text:
			return
		x = self.widget.winfo_rootx() + 15
		y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
		tw = tk.Toplevel(self.widget)
		tw.wm_overrideredirect(True)
		tw.wm_geometry(f"{x:+d}{y:+d}")
		tw.attributes("-topmost", True)
		tk.Label(
			tw, text=self.text, justify="left", background="#2c3e50",
			foreground="#ecf0f1", relief="flat", borderwidth=1,
			font=("Arial", "9", "normal"), padx=6, pady=3
		).pack(fill="both", expand=True)
		self.tip_window = tw

	def hide_tip(self, event=None):
		tw = self.tip_window
		self.tip_window = None
		if tw:
			tw.destroy()


def _compress_ranges(values):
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


class FrameEditorWindow(ctk.CTkToplevel):
	def __init__(self, parent, on_compile_needed_callback, video_path=None):
		super().__init__(parent)
		self.title(tr("ed_title"))
		self.geometry("680x610")
		try:
			self.iconbitmap(resource_path("icon.ico"))
		except Exception:
			pass
		self.attributes("-topmost", True)
		self.resizable(True, True)

		self.grid_rowconfigure(0, weight=1)
		self.grid_rowconfigure(1, weight=0)
		self.grid_columnconfigure(0, weight=1)

		self.screenshot_panel = ctk.CTkFrame(self)
		self.screenshot_panel.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
		self.screenshot_panel.grid_columnconfigure(0, weight=1)
		self.screenshot_panel.grid_rowconfigure(0, weight=1)

		self.bottom_buttons_frame = ctk.CTkFrame(self, fg_color="transparent")
		self.bottom_buttons_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
		self.bottom_buttons_frame.grid_columnconfigure(0, weight=1)
		self.bottom_buttons_frame.grid_columnconfigure(1, weight=0)

		self.buttons_container = ctk.CTkFrame(self.bottom_buttons_frame, fg_color="transparent")
		self.buttons_container.grid(row=0, column=1, sticky="e")

		self.btn_cut = ctk.CTkButton(
			self.buttons_container, text=tr("btn_cut"), fg_color="#e74c3c",
			hover_color="#c0392b", command=self._apply_trim
		)
		self.btn_cut.pack(side="left", padx=5)

		self.btn_build = ctk.CTkButton(
			self.buttons_container, text=f"💾 {tr('btn_build')}",
			fg_color="#2ecc71", hover_color="#27ae60", command=self._build_video
		)
		self.btn_build.pack(side="left", padx=5)
		ToolTip(self.btn_build, tr("tip_build"))

		self.btn_save = ctk.CTkButton(
			self.buttons_container, text=tr("btn_close"), fg_color="#7f8c8d",
			hover_color="#95a5a6", command=self.destroy
		)
		self.btn_save.pack(side="left", padx=5)

		self.on_compile_callback = on_compile_needed_callback
		self.video_path = video_path or self._find_video_path()
		self._cap = None
		self._cap_pos = 0
		self._original_total_frames = self._open_capture_and_count()
		self._source_indices = list(range(self._original_total_frames))
		self.total_frames = self._original_total_frames
		self.editor_frames = list(range(self.total_frames))

		self.cut_intervals = []
		self.current_start = None

		self.setup_ui()
		self.protocol("WM_DELETE_WINDOW", self.destroy)
		self.preview_label.bind(
			"<Configure>",
			lambda e: self._update_editor_preview(int(self.tk_slider.get()))
		)
		self._update_editor_preview(0)

	def _find_video_path(self):
		for name in (config.TEMP_VIDEO_NAME, config.TEMP_CV_VIDEO_NAME):
			path = os.path.join(config.TEMP_DIR, name)
			if os.path.isfile(path) and os.path.getsize(path) > 0:
				return path
		return None

	def _open_capture(self):
		if self._cap is not None:
			try:
				self._cap.release()
			except Exception:
				pass
		self._cap = cv2.VideoCapture(self.video_path) if self.video_path else None
		self._cap_pos = 0
		if self._cap is not None and not self._cap.isOpened():
			self._cap.release()
			self._cap = None

	def _open_capture_and_count(self):
		if not self.video_path or not os.path.isfile(self.video_path):
			return 0
		self._open_capture()
		if self._cap is None:
			return 0
		count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
		if count <= 0:
			count = 0
			while True:
				ret = self._cap.grab()
				if not ret:
					break
				count += 1
			self._open_capture()
		return count

	def _close_capture(self):
		if self._cap is not None:
			try:
				self._cap.release()
			except Exception:
				pass
			self._cap = None

	def destroy(self):
		self._close_capture()
		super().destroy()

	def setup_ui(self):
		self.preview_label = ctk.CTkLabel(self.screenshot_panel, text="", fg_color="#2b2b2b")
		self.preview_label.grid(row=0, column=0, sticky="nsew", pady=(10, 5), padx=15)

		self.lbl_info = ctk.CTkLabel(
			self.screenshot_panel, text="", font=ctk.CTkFont(size=12, weight="bold")
		)
		self.lbl_info.grid(row=1, column=0, sticky="ew", pady=2)

		self.timeline_canvas = tk.Canvas(
			self.screenshot_panel, height=16, bg="#2b2b2b", highlightthickness=0
		)
		self.timeline_canvas.grid(row=2, column=0, sticky="ew", padx=20, pady=(5, 0))

		self.tk_slider = tk.Scale(
			self.screenshot_panel, from_=0, to=max(self.total_frames - 1, 0),
			orient="horizontal", showvalue=False, bg="#1f1f1f", fg="#ffffff",
			highlightthickness=0, troughcolor="#2b2b2b", activebackground="#3a3a3a",
			command=self._on_slider_move
		)
		self.tk_slider.grid(row=3, column=0, sticky="ew", padx=15, pady=(0, 10))

		self.trim_frame = ctk.CTkFrame(self.screenshot_panel, fg_color="transparent")
		self.trim_frame.grid(row=4, column=0, pady=10)

		self.btn_set_start = ctk.CTkButton(
			self.trim_frame, text=tr("btn_mark_start"), width=120, fg_color="#2ecc71",
			hover_color="#27ae60", command=self._set_trim_start
		)
		self.btn_set_start.pack(side="left", padx=5)

		self.btn_set_end = ctk.CTkButton(
			self.trim_frame, text=tr("btn_mark_end"), width=120, fg_color="#e67e22",
			hover_color="#d35400", state="disabled", command=self._set_trim_end
		)
		self.btn_set_end.pack(side="left", padx=5)

		self.btn_reset = ctk.CTkButton(
			self.trim_frame, text=tr("btn_reset"), width=110, fg_color="#7f8c8d",
			hover_color="#95a5a6", command=self._reset_cuts
		)
		self.btn_reset.pack(side="left", padx=5)

		self.autotrim_frame = ctk.CTkFrame(self.screenshot_panel, fg_color="transparent")
		self.autotrim_frame.grid(row=5, column=0, pady=(0, 10))

		ctk.CTkLabel(
			self.autotrim_frame, text=tr("autotrim_label"), font=ctk.CTkFont(size=12)
		).pack(side="left", padx=(0, 5))

		self.entry_target_time = ctk.CTkEntry(
			self.autotrim_frame, width=76, height=26, placeholder_text="03:00"
		)
		self.entry_target_time.pack(side="left", padx=(0, 8))
		ctk.CTkLabel(
			self.autotrim_frame, text=tr("time_hint"), font=ctk.CTkFont(size=11),
			text_color="#7f8c8d"
		).pack(side="left", padx=(0, 10))

		self.trim_mode_var = ctk.StringVar(value="end")
		self.mode_labels = {
			"start": tr("mode_start"), "end": tr("mode_end"), "both": tr("mode_both")
		}
		self.mode_seg = ctk.CTkSegmentedButton(
			self.autotrim_frame, values=list(self.mode_labels.values()),
			command=self._on_mode_changed, width=260
		)
		self.mode_seg.set(self.mode_labels["end"])
		self.mode_seg.pack(side="left", padx=(0, 8))

		self.btn_autotrim = ctk.CTkButton(
			self.autotrim_frame, text=tr("btn_autotrim"), width=100,
			fg_color="#9b59b6", hover_color="#8e44ad", command=self._apply_auto_trim
		)
		self.btn_autotrim.pack(side="left", padx=5)

	def _on_slider_move(self, value):
		self._update_editor_preview(int(float(value)))

	def _read_source_frame(self, source_index):
		if self._cap is None:
			return None
		try:
			if source_index != self._cap_pos:
				self._cap.set(cv2.CAP_PROP_POS_FRAMES, int(source_index))
			ret, frame = self._cap.read()
			self._cap_pos = source_index + 1
			if not ret or frame is None:
				self._open_capture()
				self._cap.set(cv2.CAP_PROP_POS_FRAMES, int(source_index))
				ret, frame = self._cap.read()
				self._cap_pos = source_index + 1
			return frame if ret else None
		except Exception:
			return None

	def _update_editor_preview(self, idx):
		if self.total_frames > 0 and len(self._source_indices) > 0:
			idx = max(0, min(int(idx), self.total_frames - 1))
			source_index = self._source_indices[idx]
			frame = self._read_source_frame(source_index)
			if frame is not None:
				pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
				max_w = max(self.preview_label.winfo_width(), 510)
				max_h = max(self.preview_label.winfo_height(), 260)
				pil_img.thumbnail((max_w, max_h))
				ctk_img = ctk.CTkImage(
					light_image=pil_img, dark_image=pil_img, size=pil_img.size
				)
				self.preview_label.configure(image=ctk_img)
				self.preview_label.image = ctk_img

			status_text = tr("st_frame", idx=idx + 1, total=self.total_frames)
			if self.current_start is not None:
				status_text += tr("st_selection", start=self.current_start)
			status_text += tr("st_cut_count", n=len(self.cut_intervals))
			self.lbl_info.configure(text=status_text)
		else:
			self.lbl_info.configure(text=tr("dlg_no_frames"))
		self._redraw_timeline()

	def _redraw_timeline(self):
		self.update_idletasks()
		width = self.timeline_canvas.winfo_width()
		if width <= 1:
			width = 500
		self.timeline_canvas.delete("all")
		if self.total_frames <= 1:
			return
		dx = width / (self.total_frames - 1)

		for start, end in self.cut_intervals:
			self.timeline_canvas.create_rectangle(
				start * dx, 0, end * dx, 16, fill="#e74c3c", outline=""
			)
		if self.current_start is not None:
			current_pos = self.tk_slider.get()
			x_start = self.current_start * dx
			x_curr = current_pos * dx
			if current_pos >= self.current_start:
				self.timeline_canvas.create_rectangle(
					x_start, 0, x_curr, 16, fill="#f39c12", outline=""
				)
			self.timeline_canvas.create_line(
				x_start, 0, x_start, 16, fill="#2ecc71", width=2
			)
		curr_x = self.tk_slider.get() * dx
		self.timeline_canvas.create_line(curr_x, 0, curr_x, 16, fill="#3498db", width=2)

	def _set_trim_start(self):
		if self.total_frames <= 0:
			return
		curr = int(self.tk_slider.get())
		for start, end in self.cut_intervals:
			if start <= curr <= end:
				messagebox.showerror(tr("err_title"), tr("msg_already_marked"))
				return
		self.current_start = curr
		self.btn_set_end.configure(state="normal")
		self.btn_set_start.configure(state="disabled")
		self._update_editor_preview(curr)

	def _set_trim_end(self):
		curr = int(self.tk_slider.get())
		if self.current_start is None or curr <= self.current_start:
			messagebox.showerror(tr("err_title"), tr("msg_end_before_start"))
			return
		self.cut_intervals.append((self.current_start, curr))
		self.current_start = None
		self.btn_set_start.configure(state="normal")
		self.btn_set_end.configure(state="disabled")
		self._update_editor_preview(curr)

	def _reset_cuts(self):
		self.cut_intervals = []
		self.current_start = None
		self.btn_set_start.configure(state="normal")
		self.btn_set_end.configure(state="disabled")
		self._update_editor_preview(int(self.tk_slider.get()))

	def _on_mode_changed(self, value):
		reverse = {label: code for code, label in self.mode_labels.items()}
		self.trim_mode_var.set(reverse.get(value, "end"))

	def _parse_time(self, time_str):
		time_str = time_str.strip()
		if not time_str:
			return None
		parts = time_str.split(":")
		if len(parts) > 3:
			return None
		try:
			parts = [float(part) for part in parts]
		except ValueError:
			return None
		if any(not math.isfinite(part) or part < 0 for part in parts):
			return None
		if len(parts) == 1:
			return parts[0]
		if len(parts) == 2:
			return parts[0] * 60 + parts[1]
		return parts[0] * 3600 + parts[1] * 60 + parts[2]

	def _reset_editor_state(self):
		self.total_frames = len(self._source_indices)
		self.editor_frames = list(range(self.total_frames))
		self.cut_intervals = []
		self.current_start = None
		self.btn_set_start.configure(state="normal")
		self.btn_set_end.configure(state="disabled")
		self.tk_slider.configure(to=max(self.total_frames - 1, 0))
		self.tk_slider.set(0)

	def _apply_auto_trim(self):
		target_seconds = self._parse_time(self.entry_target_time.get())
		if target_seconds is None or target_seconds <= 0:
			messagebox.showerror(tr("err_title"), tr("msg_bad_time"))
			return

		total = self.total_frames
		target_frames = max(1, int(round(target_seconds * config.FPS)))
		current_seconds = total / config.FPS
		if total <= target_frames:
			current_time = f"{int(current_seconds // 60):02d}:{int(current_seconds % 60):02d}"
			messagebox.showinfo(tr("info_title"), tr("msg_shorter", time=current_time))
			return

		excess = total - target_frames
		mode = self.trim_mode_var.get()
		if mode == "start":
			deleted_indices = list(range(excess))
			self._source_indices = self._source_indices[excess:]
		elif mode == "end":
			deleted_indices = list(range(total - excess, total))
			self._source_indices = self._source_indices[:-excess]
		else:
			head = excess // 2
			tail = excess - head
			deleted_indices = list(range(head)) + list(range(total - tail, total))
			end_index = total - tail if tail else len(self._source_indices)
			self._source_indices = self._source_indices[head:end_index]

		deleted_count = len(deleted_indices)
		self._reset_editor_state()
		target_h = int(target_seconds // 3600)
		target_m = int((target_seconds % 3600) // 60)
		target_s = int(target_seconds % 60)
		target_time = f"{target_h:02d}:{target_m:02d}:{target_s:02d}"
		mode_label = self.mode_labels.get(mode, mode)
		messagebox.showinfo(
			tr("success_title"),
			tr("msg_autotrim_done", mode=mode_label, n=deleted_count,
			   time=target_time, sec=self.total_frames / config.FPS)
		)
		self._update_editor_preview(0)

	def _kept_ranges_for_build(self):
		ranges = _compress_ranges(self._source_indices)
		if ranges == [(0, self._original_total_frames)]:
			return None
		return ranges

	def _build_video(self):
		kept_ranges = self._kept_ranges_for_build()
		self.destroy()
		self.on_compile_callback(kept_ranges)

	def _apply_trim(self):
		if not self.cut_intervals:
			messagebox.showinfo(tr("info_title"), tr("msg_no_fragments"))
			return

		indices_to_delete = set()
		for start, end in self.cut_intervals:
			indices_to_delete.update(range(start, min(end + 1, self.total_frames)))
		old_total = self.total_frames
		self._source_indices = [
			source_idx for timeline_idx, source_idx in enumerate(self._source_indices)
			if timeline_idx not in indices_to_delete
		]
		deleted_count = old_total - len(self._source_indices)
		self._reset_editor_state()
		self._update_editor_preview(0)
		messagebox.showinfo(tr("success_title"), tr("msg_trim_done", n=deleted_count))
