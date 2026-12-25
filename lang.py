# -*- coding: utf-8 -*-
"""Простая система локализации интерфейса (Русский / English)."""

STRINGS = {
	"ru": {
		# --- Главное окно: подсказки ---
		"tip_start": "Начать запись",
		"tip_pause": "Пауза / Продолжить (Ctrl+Space)",
		"tip_stop": "Остановить и сохранить (Ctrl+Shift+Space)",
		"tip_edit": "Открыть кадровый редактор",
		"tip_path": "Выбрать папку сохранения",
		"tip_alpha": "Прозрачность окна",
		"tip_theme": "Сменить тему (Светлая/Темная)",
		"tip_help": "Справка и горячие клавиши",
		"tip_mic": "Включить/Выключить запись звука",
		"tip_open_dir": "Открыть папку с видео",
		"tip_format": "Формат итогового файла (MP4 / AVI / GIF)",
		"tip_lang": "Язык интерфейса",
		"tip_clear_cache": "Очистить временный кэш записи",
		"tip_tray": "Видеорекордер — идёт запись",
		"tray_show": "Показать окно",
		"tray_pause": "Пауза / Продолжить",
		"tray_annot": "Аннотации на экране",
		"tray_stop": "Остановить и сохранить",
		"btn_build": "Собрать видео",
		"tip_build": "Собрать видео из временного файла записи",
		"compiling_title": "Идёт сборка видео...",
		"compiling_wait": "Пожалуйста, подождите",

		# --- Главное окно: элементы ---
		"mic_on": "🎙 ВКЛ",
		"mic_off": "🎙 ВЫКЛ",
		"entry_path_placeholder": "📁 Локальный путь к файлу...",
		"timer_idle": "⏱ 00:00:00",
		"cache_label": "📦 Кэш записи: {mb:.1f} МБ",
		"disk_free": "💽 Диск ({drive}): {gb:.1f} ГБ свободнo",
		"disk_low": "⚠️ Место: {gb:.1f} ГБ",
		"monitor_name": "Экран {i}",
		"option_area": "🔲 Область...",
		"mic_default": "🎙 Системный микрофон",

		# --- Диалоги главного окна ---
		"dlg_editor_title": "Редактор",
		"dlg_no_frames": "Нет кадров! Сначала запишите видео.",

		# --- Окно справки ---
		"help_title": "Справка и информация о программе",
		"help_intro": "Видеорекордер версия - {version}",
		"help_h_logic": "ЛОГИКА РАБОТЫ",
		"help_b_logic": "При нажатии кнопки «Запись» главное окно приложения автоматически "
						"скрывается (чтобы не попадать в кадр), а в системном трее появляется "
						"иконка записи. При приостановке записи окно возвращается на экран.",
		"help_h_keys": "ГОРЯЧИЕ КЛАВИШИ",
		"help_b_keys": "• Ctrl + Space — Пауза / Продолжить запись\n"
					   "• Ctrl + Shift + Space — Остановка записи (сохранить или удалить)\n"
					   "• Ctrl + Shift + A — Рисование на экране (аннотации)",
		"help_h_explorer": "ПРОВОДНИК",
		"help_b_explorer": "Кнопка [📂] открывает папку с вашей видеозаписью и автоматически "
						   "выделяет созданный файл в системе.",
		"help_h_status": "СТАТУС-БАР",
		"help_b_status": "Внизу окна отображается текущий хронометраж, объем временного "
						 "видеокэша и оставшееся свободное место на диске. "
						 "Кнопка [🗑] рядом с кэшем удаляет временные файлы последней записи.",
		"help_h_new": "НОВОЕ В ВЕРСИИ {version}",
		"help_b_new": "• Аннотации на экране во время записи: линия, прямоугольник, эллипс, "
					  "круг и текст с выбором цвета и толщины (Ctrl+Shift+A).\n"
					  "• На видео отображаются нажатые клавиши (плашка внизу кадра); "
					  "сочетания управления рекордером не показываются.\n"
					  "• Выбор области записи работает на всех мониторах — можно выделять "
					  "область даже через несколько экранов сразу.\n"
					  "• Выбор формата итогового файла: MP4, AVI или GIF. Финальное видео "
					  "максимально сжимается кодеком H.264 через ffmpeg.\n"
					  "• В редакторе доступна автоподрезка до заданного тайма "
					  "(например, ровно до 3:00) — с начала, с конца или с двух сторон.\n"
					  "• Язык интерфейса: Русский / English — переключатель в главном окне.",
		# --- Аннотации на экране ---
		"ann_line": "Линия",
		"ann_rect": "Прямоуг.",
		"ann_ellipse": "Эллипс",
		"ann_circle": "Круг",
		"ann_text": "Текст",
		"ann_callout": "Выноска",
		"ann_tip_line": "Нарисовать линию",
		"ann_tip_rect": "Нарисовать прямоугольник",
		"ann_tip_ellipse": "Нарисовать эллипс",
		"ann_tip_circle": "Нарисовать круг",
		"ann_tip_text": "Добавить текст",
		"ann_tip_callout": "Выноска: указать на объект, оттянуть в сторону и ввести текст",
		"ann_tip_color": "Выбрать цвет",
		"ann_width": "Толщина:",
		"ann_tip_undo": "Убрать последний элемент",
		"ann_undo": "Отмена",
		"save_title": "Остановка записи",
		"save_ask": "Сохранить эту запись в файл?\n\nДа — сохранить\nНет — выйти без сохранения\nОтмена — продолжить запись",
		"ann_tip_clear": "Убрать все подписи",
		"ann_tip_pin": "Закончить рисование (Esc)",
		"ann_tip_close": "Скрыть все подписи",
		"ann_sec": "с",
		"ann_lt_manual": "Ручн.",
		"ann_tip_lifetime": "Время жизни подписей: автоисчезновение через 1–10 с или вручную",
		"ann_hint": "Esc / Ctrl+Shift+A — закрыть панель и продолжить запись • Панель таскается мышью за фон",
		"help_h_annot": "АННОТАЦИИ НА ЭКРАНЕ",
		"help_b_annot": "• Ctrl+Shift+A — рисование поверх экрана во время записи: линия, "
						"прямоугольник, эллипс, круг и текст с выбором цвета и толщины.\n"
						"• При включении рисования запись автоматически встаёт на паузу — "
						"панель инструментов в видео не попадает.\n"
						"• Пока панель открыта, запись стоит на паузе — рисуйте сколько "
						"нужно элементов. Esc закрывает панель и продолжает запись: "
						"все элементы появляются в видео.\n"
						"• Текст: клик по месту — появится рамка, Enter вставляет текст "
						"(панель остаётся), Esc в поле отменяет только вставку.\n"
						"• Выноска: нажать на объект и оттянуть в сторону — там появится "
						"рамка с текстом, а к объекту пойдёт стрелка.\n"
						"• Esc — закончить рисование: подписи остаются на экране, мышь "
						"снова управляет рабочим столом.",

		"donate_title": "Поддержать разработчика (Донат)",
		"donate_hint": "Отсканируйте QR-код или перейдите по ссылке:",
		"donate_link": "https://boosty.to/kvmsoft",
		"about_text": "Разработчик: ©KVMSoft, программист Козлов Владислав \nОкружение: Python 3.12 / CustomTkinter / Pillow",
		"btn_ok": "Понятно",

		# --- Редактор ---
		"ed_title": "Кадровый редактор (Множественная обрезка)",
		"btn_cut": "Ножницы ✂",
		"btn_close": "Закрыть",
		"btn_mark_start": "Метка СТАРТ [",
		"btn_mark_end": "Метка КОНЕЦ ]",
		"btn_reset": "Сбросить метки ↺",
		"autotrim_label": "⏱ Автоподрезка до:",
		"time_hint": "(чч:мм:сс / мм:сс)",
		"mode_start": "С начала",
		"mode_end": "С конца",
		"mode_both": "С двух сторон",
		"btn_autotrim": "Обрезать ⏱",
		"st_frame": "Кадр: {idx} / {total}",
		"st_selection": " | Выделение: от {start}...",
		"st_cut_count": " | Вырезано фрагментов: {n}",
		"err_title": "Ошибка",
		"msg_already_marked": "Эта область уже помечена на удаление!",
		"msg_end_before_start": "Метка КОНЕЦ должна быть строго правее метки СТАРТ!",
		"msg_no_fragments": "Вы не выбрали ни одного фрагмента для удаления.",
		"msg_trim_done": "Вырезано кадров: {n}. Не забудьте нажать «Собрать видео».",
		"dlg_clear_title": "Очистка кэша",
		"dlg_clear_msg": "Удалить временное видео и звук последней записи из кэша?",
		"dlg_recording_active": "Идёт запись!",
		"dlg_recording_active_msg": "Нельзя очищать кэш во время записи. Сначала остановите запись.",
		"msg_bad_time": "Введите корректное целевое время.\nФорматы: 180, 3:00 или 1:03:00",
		"msg_shorter": "Видео уже короче целевого времени.\nТекущая длительность: {time}",
		"msg_autotrim_done": "Автообрезка {mode}: удалено {n} кадров.\nИтоговая длительность: {time} (~{sec:.1f} сек).\nНе забудьте нажать «Собрать видео».",
		"info_title": "Инфо",
		"success_title": "Успех",
		"msg_compile_error": "Не удалось собрать файл. Проверьте наличие ffmpeg, выбранный путь и свободное место на диске.",
		"msg_editor_while_recording": "Редактор доступен после остановки записи. Дождитесь остановки текущей записи.",
	},

	"en": {
		# --- Main window: tooltips ---
		"tip_start": "Start recording",
		"tip_pause": "Pause / Resume (Ctrl+Space)",
		"tip_stop": "Stop and save (Ctrl+Shift+Space)",
		"tip_edit": "Open frame editor",
		"tip_path": "Choose save folder",
		"tip_alpha": "Window opacity",
		"tip_theme": "Switch theme (Light/Dark)",
		"tip_help": "Help and hotkeys",
		"tip_mic": "Enable/Disable audio recording",
		"tip_open_dir": "Open video folder",
		"tip_format": "Output format (MP4 / AVI / GIF)",
		"tip_lang": "Interface language",
		"tip_clear_cache": "Clear recording cache",
		"tip_tray": "Video Recorder — recording",
		"tray_show": "Show window",
		"tray_pause": "Pause / Resume",
		"tray_annot": "Screen annotations",
		"tray_stop": "Stop and save",
		"btn_build": "Build video",
		"tip_build": "Build video from the temporary recording",
		"compiling_title": "Building video...",
		"compiling_wait": "Please wait",

		# --- Main window: widgets ---
		"mic_on": "🎙 ON",
		"mic_off": "🎙 OFF",
		"entry_path_placeholder": "📁 Local file path...",
		"timer_idle": "⏱ 00:00:00",
		"cache_label": "📦 Recording cache: {mb:.1f} MB",
		"disk_free": "💽 Disk ({drive}): {gb:.1f} GB free",
		"disk_low": "⚠️ Space: {gb:.1f} GB",
		"monitor_name": "Screen {i}",
		"option_area": "🔲 Area...",
		"mic_default": "🎙 System microphone",

		# --- Main window dialogs ---
		"dlg_editor_title": "Editor",
		"dlg_no_frames": "No frames! Record a video first.",

		# --- Help window ---
		"help_title": "Help and program information",
		"help_intro": "Video Recorder version - {version}",
		"help_h_logic": "HOW IT WORKS",
		"help_b_logic": "When you press «Record», the main window is automatically hidden "
						"(so it does not appear in the video) and a recording tray icon "
						"appears. When recording is paused, the window comes back.",
		"help_h_keys": "HOTKEYS",
		"help_b_keys": "• Ctrl + Space — Pause / Resume recording\n"
					   "• Ctrl + Shift + Space — Stop recording (save or discard)\n"
					   "• Ctrl + Shift + A — Draw on the screen (annotations)",
		"help_h_explorer": "EXPLORER",
		"help_b_explorer": "The [📂] button opens the folder with your video and highlights "
						   "the created file.",
		"help_h_status": "STATUS BAR",
		"help_b_status": "The bottom of the window shows the current duration, the size of "
						 "the temporary video cache and the free disk space. The [🗑] button "
						 "next to the cache deletes temporary files of the last recording.",
		"help_h_new": "NEW IN VERSION {version}",
		"help_b_new": "• Screen annotations while recording: line, rectangle, ellipse, "
					  "circle and text with color and width selection (Ctrl+Shift+A).\n"
					  "• Pressed keys are shown on the video (a bar at the bottom of the "
					  "frame); recorder hotkeys are not displayed.\n"
					  "• Area selection now works across all monitors — you can even "
					  "select an area spanning several screens.\n"
					  "• Output format choice: MP4, AVI or GIF. The final video is maximally "
					  "compressed with the H.264 codec via ffmpeg.\n"
					  "• The editor can auto-trim the video to an exact timecode "
					  "(e.g. exactly 3:00) — from the start, the end, or both sides.\n"
					  "• Interface language: Русский / English — switch in the main window.",
		# --- Screen annotations ---
		"ann_line": "Line",
		"ann_rect": "Rect",
		"ann_ellipse": "Ellipse",
		"ann_circle": "Circle",
		"ann_text": "Text",
		"ann_callout": "Callout",
		"ann_tip_line": "Draw a line",
		"ann_tip_rect": "Draw a rectangle",
		"ann_tip_ellipse": "Draw an ellipse",
		"ann_tip_circle": "Draw a circle",
		"ann_tip_text": "Add text",
		"ann_tip_callout": "Callout: point at an object, drag aside and type text",
		"ann_tip_color": "Choose color",
		"ann_width": "Width:",
		"ann_tip_undo": "Remove the last item",
		"ann_undo": "Undo",
		"save_title": "Stop recording",
		"save_ask": "Save this recording to a file?\n\nYes — save\nNo — exit without saving\nCancel — keep recording",
		"ann_tip_clear": "Remove all annotations",
		"ann_tip_pin": "Finish drawing (Esc)",
		"ann_tip_close": "Hide all annotations",
		"ann_sec": "s",
		"ann_lt_manual": "Manual",
		"ann_tip_lifetime": "Annotation lifetime: auto-hide after 1–10 s or manual",
		"ann_hint": "Esc / Ctrl+Shift+A — close the panel and resume recording • Drag the panel by its background",
		"help_h_annot": "SCREEN ANNOTATIONS",
		"help_b_annot": "• Ctrl+Shift+A — draw over the screen while recording: line, rectangle, "
						"ellipse, circle and text with color and width selection.\n"
						"• Turning annotations on automatically pauses the recording — the "
						"toolbar never appears in the video.\n"
						"• While the toolbar is open, the recording stays paused — draw "
						"as much as you need. Esc closes the toolbar and resumes: all "
						"elements appear in the video.\n"
						"• Text: click the spot — a frame appears; Enter inserts the text "
						"(toolbar stays open), Esc in the field cancels only the insertion.\n"
						"• Callout: press on an object and drag aside — a framed text "
						"appears there with an arrow pointing at the object.\n"
						"• Esc — finish drawing: annotations stay on screen and the mouse "
						"controls the desktop again.",

		"donate_title": "Support the developer (Donate)",
		"donate_hint": "Scan the QR code or follow the link:",
		"donate_link": "https://boosty.to/kvmsoft",
		"about_text": "Developer: ©KVMSoft, programmer Vladislav Kozlov \nStack: Python 3.12 / CustomTkinter / Pillow",
		"btn_ok": "Got it",

		# --- Editor ---
		"ed_title": "Frame editor (Multi-trim)",
		"btn_cut": "Cut ✂",
		"btn_close": "Close",
		"btn_mark_start": "Mark START [",
		"btn_mark_end": "Mark END ]",
		"btn_reset": "Reset marks ↺",
		"autotrim_label": "⏱ Auto-trim to:",
		"time_hint": "(hh:mm:ss / mm:ss)",
		"mode_start": "From start",
		"mode_end": "From end",
		"mode_both": "Both sides",
		"btn_autotrim": "Trim ⏱",
		"st_frame": "Frame: {idx} / {total}",
		"st_selection": " | Selection: from {start}...",
		"st_cut_count": " | Cut fragments: {n}",
		"err_title": "Error",
		"msg_already_marked": "This region is already marked for deletion!",
		"msg_end_before_start": "The END mark must be strictly to the right of the START mark!",
		"msg_no_fragments": "You have not selected any fragments to delete.",
		"msg_trim_done": "Frames cut: {n}. Do not forget to press «Build video».",
		"dlg_clear_title": "Clear cache",
		"dlg_clear_msg": "Delete the temporary video and audio of the last recording?",
		"dlg_recording_active": "Recording in progress!",
		"dlg_recording_active_msg": "Cannot clear the cache while recording. Stop the recording first.",
		"msg_bad_time": "Enter a valid target time.\nFormats: 180, 3:00 or 1:03:00",
		"msg_shorter": "The video is already shorter than the target time.\nCurrent duration: {time}",
		"msg_autotrim_done": "Auto-trim {mode}: {n} frames removed.\nFinal duration: {time} (~{sec:.1f} sec).\nDo not forget to press «Build video».",
		"info_title": "Info",
		"success_title": "Success",
		"msg_compile_error": "Failed to build the file. Check that ffmpeg is available and the output folder is writable and has free space.",
		"msg_editor_while_recording": "The editor is available after recording stops. Stop the current recording first.",
	},
}

_lang = "ru"


def set_language(code):
	"""Переключает текущий язык ('ru' или 'en')"""
	global _lang
	_lang = code if code in STRINGS else "ru"


def get_language():
	return _lang


def tr(key, **kwargs):
	"""Возвращает строку на текущем языке; kwargs подставляются через format"""
	text = STRINGS.get(_lang, {}).get(key) or STRINGS["ru"].get(key) or key
	return text.format(**kwargs) if kwargs else text
