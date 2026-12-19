"""PawClick desktop GUI built with CustomTkinter."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import messagebox
from typing import Optional

import customtkinter
from PIL import ImageTk

from pawclick.hotkeys import HotkeyManager
from pawclick.runner import ScriptRunner
from pawclick.scripts import ScriptLibrary, application_dir

from .tray import TrayController, get_icon_path, is_tray_available, load_icon_image

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

customtkinter.set_appearance_mode("dark")
customtkinter.set_default_color_theme("green")

HOTKEY_PRESETS = [
    *(f"F{i}" for i in range(1, 13)),
    "Esc",
    "mouse.left",
    "mouse.right",
    "mouse.middle",
]

COLORS = {
    "bg_app": "#111418",
    "bg_surface": "#181D23",
    "bg_elevated": "#212830",
    "bg_hover": "#262F3A",
    "bg_selected": "#173328",
    "border": "#2A323D",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#92A1B6",
    "accent": "#16A34A",
    "accent_hover": "#15803D",
    "accent_soft": "#132F23",
    "accent_text": "#4ADE80",
    "amber": "#D97706",
    "amber_hover": "#B45309",
    "amber_soft": "#332510",
    "amber_text": "#FBBF24",
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
    "danger_soft": "#32171B",
    "danger_border": "#6B242B",
    "danger_text": "#FCA5A5",
    "idle_soft": "#222933",
    "disabled_bg": "#252B33",
    "disabled_text": "#5E6978",
}


def _ui_font_family() -> str:
    if sys.platform == "win32":
        return "Microsoft JhengHei UI"
    if sys.platform == "darwin":
        return "PingFang TC"
    return "Noto Sans CJK TC"


def _mono_font_family() -> str:
    if sys.platform == "win32":
        return "Consolas"
    if sys.platform == "darwin":
        return "Menlo"
    return "DejaVu Sans Mono"


def _disable_ime(window) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = window.winfo_id()
        ctypes.windll.imm32.ImmAssociateContext(hwnd, None)
    except Exception as exc:
        logger.debug("Could not disable IME: %s", exc)


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _edit_script_file(path: Path) -> None:
    if sys.platform == "win32":
        try:
            os.startfile(str(path), "edit")
            return
        except OSError:
            subprocess.Popen(["notepad.exe", str(path)])
            return
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-t", str(path)])
        return
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if editor:
        subprocess.Popen([editor, str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _reveal_script_file(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", f"/select,{path}"])
    else:
        _open_folder(path.parent)


def _error_summary(text: str, max_len: int = 56) -> str:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    summary = lines[-1] if lines else "發生未預期的錯誤"
    if len(summary) > max_len:
        return summary[: max_len - 1] + "…"
    return summary


def _bind_wraplength(container, label, padding: int = 28) -> None:
    def on_resize(event):
        scale = customtkinter.ScalingTracker.get_widget_scaling(label) or 1.0
        logical_w = max(180, int(event.width / scale) - padding)
        label.configure(wraplength=logical_w)

    container.bind("<Configure>", on_resize, add="+")


class ConfirmDialog(customtkinter.CTkToplevel):
    """Compact dark-themed modal confirmation dialog."""

    def __init__(
        self,
        master,
        title: str,
        message: str,
        confirm_text: str = "確定",
        cancel_text: str = "取消",
        danger: bool = False,
        font_family: str = "",
    ):
        super().__init__(master, fg_color=COLORS["bg_surface"])
        self.confirmed = False
        self.title(title)
        self.resizable(False, False)
        self.transient(master)

        icon_path = get_icon_path()
        if sys.platform == "win32" and icon_path:
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        family = font_family or _ui_font_family()
        body_font = customtkinter.CTkFont(family=family, size=20)
        btn_font = customtkinter.CTkFont(family=family, size=20, weight="bold")

        container = customtkinter.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=20, pady=18)

        label = customtkinter.CTkLabel(
            container,
            text=message,
            font=body_font,
            text_color=COLORS["text_primary"],
            justify="left",
            wraplength=360,
        )
        label.pack(anchor="w", pady=(0, 18))

        actions = customtkinter.CTkFrame(container, fg_color="transparent")
        actions.pack(fill="x")

        cancel_btn = customtkinter.CTkButton(
            actions,
            text=cancel_text,
            font=body_font,
            width=88,
            height=36,
            corner_radius=6,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_primary"],
            command=self._cancel,
        )
        cancel_btn.pack(side="right", padx=(8, 0))

        confirm_btn = customtkinter.CTkButton(
            actions,
            text=confirm_text,
            font=btn_font,
            width=104,
            height=36,
            corner_radius=6,
            fg_color=COLORS["danger"] if danger else COLORS["accent"],
            hover_color=COLORS["danger_hover"] if danger else COLORS["accent_hover"],
            text_color="#FFFFFF",
            command=self._confirm,
        )
        confirm_btn.pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _e: self._cancel())
        self.bind("<Return>", lambda _e: self._confirm())

        self.update_idletasks()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        px = master.winfo_rootx() + (master.winfo_width() - w) // 2
        py = master.winfo_rooty() + (master.winfo_height() - h) // 2
        tk.Toplevel.geometry(self, f"+{max(0, px)}+{max(0, py)}")

        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_set()

    def _confirm(self) -> None:
        self.confirmed = True
        self.destroy()

    def _cancel(self) -> None:
        self.confirmed = False
        self.destroy()


class App(customtkinter.CTk):
    """Main PawClick desktop window."""

    SYNC_INTERVAL_MS = 50
    SCAN_INTERVAL_MS = 1500

    def __init__(self):
        super().__init__(fg_color=COLORS["bg_app"])
        _disable_ime(self)

        self.icon_path = get_icon_path()
        self.hotkey_manager = HotkeyManager()
        self.library = ScriptLibrary(application_dir())
        self.runner: Optional[ScriptRunner] = None

        self._scripts: list[str] = []
        self._script_buttons: dict[str, customtkinter.CTkButton] = {}
        self._selected_script: Optional[str] = None
        self._applied_settings: Optional[dict] = None
        self._runner_started: bool = False
        self._stopped_display: bool = False
        self._hotkey_error: Optional[str] = None
        self._script_error: Optional[str] = None
        self._last_snapshot = None
        self._suppress_settings = False
        self._closing = False
        self._sync_job: Optional[str] = None
        self._scan_job: Optional[str] = None
        self._icon_photo = None

        self._state_changed = threading.Event()
        self._tray_restore_event = threading.Event()
        self._tray_quit_event = threading.Event()
        self._tray_available = is_tray_available()
        self._tray = TrayController(
            title="PawClick",
            icon_path=self.icon_path,
            on_restore=self._tray_restore_event.set,
            on_quit=self._tray_quit_event.set,
        )
        self._minimize_to_tray_var = tk.BooleanVar(value=False)

        self._configure_window()
        self._init_fonts()
        self._build_layout()
        self._load_initial_scripts()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._sync_job = self.after(self.SYNC_INTERVAL_MS, self._sync_runner)
        self._scan_job = self.after(self.SCAN_INTERVAL_MS, self._refresh_scripts)

    # ------------------------------------------------------------------
    # Window & Typography Setup
    # ------------------------------------------------------------------

    def _configure_window(self) -> None:
        self.title("PawClick")
        self.geometry("800x570")
        self.minsize(760, 560 if self._tray_available else 530)
        self.resizable(True, True)

        if sys.platform == "win32":
            if self.icon_path and os.path.exists(self.icon_path):
                try:
                    self.iconbitmap(self.icon_path)
                except Exception:
                    logger.debug("Failed to set Windows iconbitmap", exc_info=True)
        else:
            try:
                img = load_icon_image(self.icon_path, size=(32, 32))
                self._icon_photo = ImageTk.PhotoImage(img)
                self.wm_iconphoto(True, self._icon_photo)
            except Exception:
                logger.debug("Failed to set wm_iconphoto", exc_info=True)

    def _init_fonts(self) -> None:
        family = _ui_font_family()
        mono = _mono_font_family()
        self._font_family = family
        self.font_title = customtkinter.CTkFont(family=family, size=24, weight="bold")
        self.font_section = customtkinter.CTkFont(family=family, size=20, weight="bold")
        self.font_body = customtkinter.CTkFont(family=family, size=20)
        self.font_btn = customtkinter.CTkFont(family=family, size=20, weight="bold")
        self.font_small = customtkinter.CTkFont(family=family, size=16)
        self.font_badge = customtkinter.CTkFont(family=family, size=18, weight="bold")
        self.font_mono = customtkinter.CTkFont(family=mono, size=16)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0, minsize=270)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_sidebar()
        self._build_workspace()

    def _build_header(self) -> None:
        header = customtkinter.CTkFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=0,
            border_width=0,
            height=48,
        )
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        brand = customtkinter.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w", padx=14, pady=9)

        icon_img = load_icon_image(self.icon_path, size=(24, 24))
        self._header_icon = customtkinter.CTkImage(
            light_image=icon_img, dark_image=icon_img, size=(24, 24)
        )
        customtkinter.CTkLabel(brand, image=self._header_icon, text="").pack(
            side="left", padx=(0, 8)
        )
        customtkinter.CTkLabel(
            brand,
            text="PawClick",
            font=self.font_title,
            text_color=COLORS["text_primary"],
        ).pack(side="left")

        right_bar = customtkinter.CTkFrame(header, fg_color="transparent")
        right_bar.grid(row=0, column=1, sticky="e", padx=14, pady=9)

        self.status_badge = customtkinter.CTkLabel(
            right_bar,
            text="● 無腳本",
            font=self.font_badge,
            fg_color=COLORS["idle_soft"],
            text_color=COLORS["text_secondary"],
            corner_radius=12,
            padx=10,
            pady=3,
        )
        self.status_badge.pack(side="left")

        if self._tray_available:
            self.btn_tray = customtkinter.CTkButton(
                right_bar,
                text="縮至系統匣",
                font=self.font_small,
                width=106,
                height=30,
                corner_radius=6,
                fg_color=COLORS["bg_elevated"],
                hover_color=COLORS["bg_hover"],
                text_color=COLORS["text_secondary"],
                command=self._minimize_to_tray,
            )
            self.btn_tray.pack(side="left", padx=(10, 0))

        divider = customtkinter.CTkFrame(
            header, fg_color=COLORS["border"], height=1, corner_radius=0
        )
        divider.grid(row=1, column=0, columnspan=2, sticky="ew")

    def _build_sidebar(self) -> None:
        sidebar = customtkinter.CTkFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        sidebar.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=12)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(1, weight=1)

        top = customtkinter.CTkFrame(sidebar, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        top.grid_columnconfigure(1, weight=1)

        customtkinter.CTkLabel(
            top,
            text="腳本清單",
            font=self.font_section,
            text_color=COLORS["text_primary"],
        ).grid(row=0, column=0, sticky="w")

        self.script_count_label = customtkinter.CTkLabel(
            top,
            text="0",
            font=self.font_small,
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            corner_radius=8,
            padx=6,
            pady=1,
        )
        self.script_count_label.grid(row=0, column=1, sticky="w", padx=(6, 0))

        btn_refresh = customtkinter.CTkButton(
            top,
            text="↻",
            font=self.font_body,
            width=30,
            height=30,
            corner_radius=6,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            command=self._manual_refresh_scripts,
        )
        btn_refresh.grid(row=0, column=2, padx=(4, 4))

        btn_folder = customtkinter.CTkButton(
            top,
            text="資料夾",
            font=self.font_small,
            width=66,
            height=30,
            corner_radius=6,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_primary"],
            command=self._open_scripts_folder,
        )
        btn_folder.grid(row=0, column=3)

        self.script_list = customtkinter.CTkScrollableFrame(
            sidebar,
            fg_color="transparent",
            scrollbar_button_color=COLORS["bg_elevated"],
            scrollbar_button_hover_color=COLORS["bg_hover"],
            width=234,
        )
        self.script_list.grid(row=1, column=0, sticky="nsew", padx=4, pady=2)

        hint = customtkinter.CTkLabel(
            sidebar,
            text="右鍵腳本可編輯 · 自動掃描",
            font=self.font_small,
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        hint.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 8))

    def _build_workspace(self) -> None:
        workspace = customtkinter.CTkFrame(self, fg_color="transparent")
        workspace.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=12)
        workspace.grid_columnconfigure(0, weight=1)
        workspace.grid_rowconfigure(4, weight=1)

        # Row 0: Selected script header
        script_header = customtkinter.CTkFrame(workspace, fg_color="transparent")
        script_header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        script_header.grid_columnconfigure(0, weight=1)

        self.script_title_label = customtkinter.CTkLabel(
            script_header,
            text="未選取腳本",
            font=self.font_title,
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.script_title_label.grid(row=0, column=0, sticky="ew")

        self.btn_edit_script = customtkinter.CTkButton(
            script_header,
            text="編輯腳本",
            font=self.font_small,
            width=92,
            height=32,
            corner_radius=6,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_primary"],
            command=self._edit_selected_script,
        )
        self.btn_edit_script.grid(row=0, column=1, padx=(8, 0))

        # Row 1: Primary Control Card
        control_card = customtkinter.CTkFrame(
            workspace,
            fg_color=COLORS["bg_surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        control_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        control_card.grid_columnconfigure(0, weight=1)
        control_card.grid_columnconfigure(1, weight=1)

        self.btn_primary = customtkinter.CTkButton(
            control_card,
            text="▶ 開始",
            font=self.font_btn,
            height=42,
            corner_radius=8,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color="#FFFFFF",
            command=self.toggle_start_pause,
        )
        self.btn_primary.grid(row=0, column=0, sticky="ew", padx=(12, 6), pady=(12, 6))

        self.btn_stop = customtkinter.CTkButton(
            control_card,
            text="■ 停止",
            font=self.font_btn,
            height=42,
            corner_radius=8,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            text_color="#FFFFFF",
            command=self.stop_script,
        )
        self.btn_stop.grid(row=0, column=1, sticky="ew", padx=(6, 12), pady=(12, 6))

        self.status_detail_label = customtkinter.CTkLabel(
            control_card,
            text="請從左側清單選取腳本",
            font=self.font_small,
            text_color=COLORS["text_secondary"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.status_detail_label.grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 10)
        )
        _bind_wraplength(control_card, self.status_detail_label, padding=28)

        # Row 2: Per-script Settings Card
        settings_card = customtkinter.CTkFrame(
            workspace,
            fg_color=COLORS["bg_surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        self.settings_card = settings_card
        settings_card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        settings_card.grid_columnconfigure(1, weight=1)

        customtkinter.CTkLabel(
            settings_card,
            text="熱鍵與執行設定",
            font=self.font_section,
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))

        self.hotkey_combos: dict[str, customtkinter.CTkComboBox] = {}
        hotkey_labels = [
            ("start", "開始熱鍵"),
            ("pause", "暫停熱鍵"),
            ("stop", "停止熱鍵"),
        ]
        for row_idx, (action, label_text) in enumerate(hotkey_labels, start=1):
            customtkinter.CTkLabel(
                settings_card,
                text=label_text,
                font=self.font_body,
                text_color=COLORS["text_secondary"],
                anchor="w",
                width=84,
            ).grid(row=row_idx, column=0, sticky="w", padx=(12, 8), pady=4)

            combo = customtkinter.CTkComboBox(
                settings_card,
                values=HOTKEY_PRESETS,
                font=self.font_body,
                dropdown_font=self.font_body,
                height=34,
                corner_radius=6,
                fg_color=COLORS["bg_elevated"],
                border_color=COLORS["border"],
                button_color=COLORS["bg_hover"],
                button_hover_color=COLORS["accent"],
                dropdown_fg_color=COLORS["bg_elevated"],
                dropdown_hover_color=COLORS["bg_selected"],
                dropdown_text_color=COLORS["text_primary"],
                text_color=COLORS["text_primary"],
                text_color_disabled=COLORS["disabled_text"],
                command=lambda _choice, _a=action: self._on_settings_changed(),
            )
            combo.grid(row=row_idx, column=1, sticky="ew", padx=(0, 12), pady=4)
            combo.bind("<Return>", self._on_hotkey_entry_return, add="+")
            combo.bind("<FocusOut>", lambda _e: self._on_settings_changed(), add="+")
            self.hotkey_combos[action] = combo

        customtkinter.CTkLabel(
            settings_card,
            text="循環執行",
            font=self.font_body,
            text_color=COLORS["text_secondary"],
            anchor="w",
            width=84,
        ).grid(row=4, column=0, sticky="w", padx=(12, 8), pady=(6, 4))

        self.loop_switch = customtkinter.CTkSwitch(
            settings_card,
            text="重複執行 run()",
            font=self.font_body,
            text_color=COLORS["text_primary"],
            text_color_disabled=COLORS["disabled_text"],
            progress_color=COLORS["accent"],
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["text_primary"],
            button_hover_color="#FFFFFF",
            command=self._on_settings_changed,
        )
        self.loop_switch.grid(row=4, column=1, sticky="w", padx=(0, 12), pady=(6, 4))

        customtkinter.CTkLabel(
            settings_card,
            text="可選擇鍵盤或滑鼠按鍵，也能輸入組合鍵，例如 Ctrl+F1。",
            font=self.font_small,
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=5, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 10))

        # Row 3: Inline Hotkey Error Banner (hidden unless needed)
        self.hotkey_error_frame = customtkinter.CTkFrame(
            workspace,
            fg_color=COLORS["amber_soft"],
            corner_radius=8,
            border_width=1,
            border_color=COLORS["amber"],
        )
        self.hotkey_error_frame.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        self.hotkey_error_frame.grid_columnconfigure(0, weight=1)

        self.hotkey_error_label = customtkinter.CTkLabel(
            self.hotkey_error_frame,
            text="",
            font=self.font_small,
            text_color=COLORS["amber_text"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.hotkey_error_label.grid(row=0, column=0, sticky="ew", padx=10, pady=7)
        _bind_wraplength(self.hotkey_error_frame, self.hotkey_error_label, padding=24)
        self.hotkey_error_frame.grid_remove()

        # Row 4: Script Execution Error Panel (hidden unless needed, expands cleanly)
        self.script_error_frame = customtkinter.CTkFrame(
            workspace,
            fg_color=COLORS["danger_soft"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["danger_border"],
        )
        self.script_error_frame.grid(row=4, column=0, sticky="nsew", pady=(0, 10))
        self.script_error_frame.grid_columnconfigure(0, weight=1)
        self.script_error_frame.grid_rowconfigure(1, weight=1)

        err_header = customtkinter.CTkFrame(self.script_error_frame, fg_color="transparent")
        err_header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        err_header.grid_columnconfigure(0, weight=1)

        self.script_error_summary = customtkinter.CTkLabel(
            err_header,
            text="⚠ 執行錯誤",
            font=self.font_badge,
            text_color=COLORS["danger_text"],
            anchor="w",
        )
        self.script_error_summary.grid(row=0, column=0, sticky="ew")

        customtkinter.CTkButton(
            err_header,
            text="複製",
            font=self.font_small,
            width=46,
            height=30,
            corner_radius=5,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_primary"],
            command=self._copy_script_error,
        ).grid(row=0, column=1, padx=(6, 4))

        customtkinter.CTkButton(
            err_header,
            text="關閉",
            font=self.font_small,
            width=46,
            height=30,
            corner_radius=5,
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            command=self._dismiss_script_error,
        ).grid(row=0, column=2)

        self.script_error_box = customtkinter.CTkTextbox(
            self.script_error_frame,
            font=self.font_mono,
            fg_color=COLORS["bg_app"],
            text_color=COLORS["danger_text"],
            border_width=1,
            border_color=COLORS["danger_border"],
            corner_radius=6,
            height=96,
            wrap="word",
        )
        self.script_error_box.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.script_error_box.configure(state="disabled")
        self.script_error_frame.grid_remove()

        # Row 5: Optional Windows tray close behavior
        if self._tray_available:
            footer = customtkinter.CTkFrame(workspace, fg_color="transparent")
            footer.grid(row=5, column=0, sticky="ew")
            customtkinter.CTkCheckBox(
                footer,
                text="關閉視窗時縮至系統匣",
                font=self.font_small,
                text_color=COLORS["text_secondary"],
                variable=self._minimize_to_tray_var,
                checkbox_width=16,
                checkbox_height=16,
                corner_radius=4,
                fg_color=COLORS["accent"],
                hover_color=COLORS["accent_hover"],
            ).pack(side="right")

    # ------------------------------------------------------------------
    # Script Discovery & List UI
    # ------------------------------------------------------------------

    def _load_initial_scripts(self) -> None:
        self._scripts = self.library.names()
        self._render_script_list()
        preferred = self.library.preferred(self._scripts)
        if preferred:
            self._activate_script(preferred, save=False)
        else:
            self._clear_selection()

    def _manual_refresh_scripts(self) -> None:
        self._scan_scripts()

    def _refresh_scripts(self) -> None:
        if self._closing:
            return
        self._scan_scripts()
        self._scan_job = self.after(self.SCAN_INTERVAL_MS, self._refresh_scripts)

    def _scan_scripts(self) -> None:
        names = self.library.names()
        if names != self._scripts:
            self._scripts = names
            self._render_script_list()
        elif not self._selected_script or self._selected_script in names:
            return

        if self._selected_script is None:
            preferred = self.library.preferred(names)
            if preferred:
                self._activate_script(preferred, save=False)
        elif self._selected_script not in names:
            if not self._is_running():
                preferred = self.library.preferred(names)
                if preferred:
                    self._activate_script(preferred, save=False)
                else:
                    self._clear_selection()
        else:
            self._update_script_list_styles()

    def _render_script_list(self) -> None:
        for child in self.script_list.winfo_children():
            child.destroy()
        self._script_buttons.clear()
        self.script_count_label.configure(text=str(len(self._scripts)))

        if not self._scripts:
            empty = customtkinter.CTkFrame(self.script_list, fg_color="transparent")
            empty.pack(fill="x", padx=6, pady=24)
            customtkinter.CTkLabel(
                empty,
                text="尚未找到腳本",
                font=self.font_section,
                text_color=COLORS["text_secondary"],
            ).pack(pady=(0, 4))
            customtkinter.CTkLabel(
                empty,
                text="請將包含 run() 的 .py 檔\n放入 scripts 資料夾",
                font=self.font_small,
                text_color=COLORS["text_muted"],
                justify="center",
            ).pack(pady=(0, 10))
            customtkinter.CTkButton(
                empty,
                text="開啟腳本資料夾",
                font=self.font_small,
                height=32,
                corner_radius=6,
                fg_color=COLORS["bg_elevated"],
                hover_color=COLORS["bg_hover"],
                text_color=COLORS["text_primary"],
                command=self._open_scripts_folder,
            ).pack()
            return

        for name in self._scripts:
            btn = customtkinter.CTkButton(
                self.script_list,
                text=name,
                font=self.font_body,
                height=38,
                corner_radius=6,
                anchor="w",
                border_width=1,
                fg_color="transparent",
                hover_color=COLORS["bg_hover"],
                border_color=COLORS["bg_surface"],
                text_color=COLORS["text_primary"],
                command=lambda n=name: self.select_script(n),
            )
            btn.pack(fill="x", padx=2, pady=2)
            btn.bind(
                "<Button-3>",
                lambda event, n=name: self._show_script_context_menu(event, n),
                add="+",
            )
            if sys.platform == "darwin":
                btn.bind(
                    "<Button-2>",
                    lambda event, n=name: self._show_script_context_menu(event, n),
                    add="+",
                )
            self._script_buttons[name] = btn

        self._update_script_list_styles()

    def _update_script_list_styles(self) -> None:
        running = self._is_running()
        for name, btn in self._script_buttons.items():
            selected = name == self._selected_script
            prefix = "● " if (selected and running) else ""
            btn.configure(
                text=f"{prefix}{name}",
                fg_color=COLORS["bg_selected"] if selected else "transparent",
                hover_color=COLORS["bg_selected"] if selected else COLORS["bg_hover"],
                border_color=COLORS["accent"] if selected else COLORS["bg_surface"],
                text_color=COLORS["accent_text"] if selected else COLORS["text_primary"],
            )

    def _show_script_context_menu(self, event, script_name: str) -> None:
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            activebackground=COLORS["bg_selected"],
            activeforeground=COLORS["accent_text"],
            bd=0,
            relief="flat",
        )
        menu.add_command(
            label="編輯腳本",
            command=lambda n=script_name: self._edit_script(n),
        )
        menu.add_command(
            label="在資料夾中顯示",
            command=lambda n=script_name: self._reveal_script(n),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ------------------------------------------------------------------
    # Script Selection, Settings & Standby Runner Management
    # ------------------------------------------------------------------

    def select_script(self, script_name: str) -> None:
        if script_name == self._selected_script:
            return
        if self._is_running():
            dialog = ConfirmDialog(
                self,
                title="切換腳本",
                message=(
                    f"腳本「{self._selected_script}」正在執行中。\n"
                    f"確定要停止目前腳本並切換至「{script_name}」嗎？"
                ),
                confirm_text="停止並切換",
                cancel_text="取消",
                danger=True,
                font_family=self._font_family,
            )
            self.wait_window(dialog)
            if not dialog.confirmed:
                return
        self._activate_script(script_name, save=True)

    def _activate_script(self, script_name: str, save: bool) -> None:
        self._stop_current_runner()
        self._selected_script = script_name
        self._script_error = None
        self._hotkey_error = None
        self._runner_started = False
        self._stopped_display = False
        self._applied_settings = None

        settings = self.library.settings(script_name)
        self._apply_settings_to_widgets(settings)
        self._prepare_runner(script_name, settings, save=save)
        self._update_script_list_styles()
        self._refresh_ui()

    def _clear_selection(self) -> None:
        self._stop_current_runner()
        self._selected_script = None
        self._applied_settings = None
        self._runner_started = False
        self._stopped_display = False
        self._hotkey_error = None
        self._script_error = None
        self._apply_settings_to_widgets(self.library.settings(None))
        self._update_script_list_styles()
        self._refresh_ui()

    def _stop_current_runner(self) -> None:
        if self.runner is not None:
            try:
                self.runner.stop()
            except Exception:
                logger.exception("Error while stopping previous runner")
            self.runner = None
        self._state_changed.clear()
        self._last_snapshot = None

    def _apply_settings_to_widgets(self, settings: dict) -> None:
        self._suppress_settings = True
        try:
            for action, combo in self.hotkey_combos.items():
                combo.configure(state="normal")
                combo.set(settings.get(action, ""))
            self.loop_switch.configure(state="normal")
            if settings.get("loop"):
                self.loop_switch.select()
            else:
                self.loop_switch.deselect()
        finally:
            self._suppress_settings = False

    def _current_ui_settings(self) -> dict:
        return {
            "start": self.hotkey_combos["start"].get().strip(),
            "pause": self.hotkey_combos["pause"].get().strip(),
            "stop": self.hotkey_combos["stop"].get().strip(),
            "loop": bool(self.loop_switch.get()),
        }

    def _on_hotkey_entry_return(self, _event=None) -> None:
        self._on_settings_changed()
        self.focus_set()

    def _on_settings_changed(self) -> None:
        if self._suppress_settings or not self._selected_script or self._is_running():
            return

        new_settings = self._current_ui_settings()
        if (
            self._applied_settings == new_settings
            and self._hotkey_error is None
            and self.runner is not None
            and not self.runner.stopped
        ):
            return

        self._stop_current_runner()
        self._runner_started = False
        self._prepare_runner(self._selected_script, new_settings, save=True)
        self._refresh_ui()

    def _prepare_runner(self, script_name: str, settings: dict, save: bool) -> bool:
        """Create a standby ScriptRunner without starting it.

        Never clears self._script_error so runtime errors cannot be masked.
        """
        script_path = self.library.directory / f"{script_name}.py"
        if not script_path.is_file():
            self.runner = None
            self._applied_settings = None
            self._hotkey_error = f"找不到腳本檔案：{script_path}"
            return False

        self._hotkey_error = None

        def create(start, pause, stop):
            return ScriptRunner(
                start, pause, stop,
                hotkeys=self.hotkey_manager,
                script_name=script_name,
                scripts_dir=str(self.library.directory),
                working_dir=str(self.library.directory.parent),
                loop=settings["loop"],
                on_state_change=self.on_script_state_change,
            )

        try:
            if not all(settings[key] for key in self.hotkey_combos):
                raise ValueError("請完整填寫三個快捷鍵")
            self.runner = create(settings["start"], settings["pause"], settings["stop"])
        except Exception as exc:
            logger.warning("Cannot register hotkeys for %s: %s", script_name, exc)
            self._hotkey_error = f"熱鍵未啟用，仍可使用按鈕。{exc}"
            self.runner = create(None, None, None)
        else:
            if save:
                self.library.remember(script_name, settings)
        self._applied_settings = settings.copy()
        return True

    # ------------------------------------------------------------------
    # Execution Controls & State Synchronization
    # ------------------------------------------------------------------

    def _runner_snapshot(self):
        runner = self.runner
        if runner is None:
            return (True, True, False, None, None)
        return runner.snapshot()

    def _is_running(self) -> bool:
        paused, stopped, pause_pending, _, _ = self._runner_snapshot()
        return (not stopped) and ((not paused) or pause_pending)

    def toggle_start_pause(self) -> None:
        if not self._selected_script:
            return

        paused, stopped, pause_pending, _, _ = self._runner_snapshot()
        if not stopped and not paused and not pause_pending:
            self.pause_script()
        else:
            self.start_script()

    def start_script(self) -> None:
        if not self._selected_script:
            return

        settings = self._current_ui_settings()
        self._script_error = None
        self._stopped_display = False

        needs_prepare = (
            self.runner is None
            or self.runner.stopped
            or settings != self._applied_settings
        )
        if needs_prepare:
            self._stop_current_runner()
            self._runner_started = False
            if not self._prepare_runner(self._selected_script, settings, save=True):
                self._refresh_ui()
                return

        try:
            self.runner.start()
            self._runner_started = True
        except Exception:
            self._script_error = traceback.format_exc()
            self._runner_started = False
            logger.exception("Failed to start script %s", self._selected_script)

        self._last_snapshot = self._runner_snapshot()
        self._refresh_ui()

    def pause_script(self) -> None:
        if self.runner is None or self.runner.stopped:
            return
        try:
            self.runner.pause()
        except Exception:
            self._script_error = traceback.format_exc()
            logger.exception("Failed to pause script %s", self._selected_script)
        self._last_snapshot = self._runner_snapshot()
        self._refresh_ui()

    def stop_script(self) -> None:
        if self.runner is None:
            return
        try:
            self.runner.stop()
        except Exception:
            logger.exception("Failed to stop script %s", self._selected_script)

        err = getattr(self.runner, "error", None)
        self._runner_started = False
        if err:
            self._script_error = err
            self._stopped_display = False
        else:
            self._stopped_display = True
            if self._selected_script and not self._script_error:
                self._prepare_runner(
                    self._selected_script, self._current_ui_settings(), save=False
                )

        self._state_changed.clear()
        self._last_snapshot = self._runner_snapshot()
        self._refresh_ui()

    def on_script_state_change(self, paused: bool, stopped: bool) -> None:
        # Never touch Tk from a hook or listener thread.
        self._state_changed.set()

    def _sync_runner(self) -> None:
        if self._closing:
            return

        if self._tray_quit_event.is_set():
            self._tray_quit_event.clear()
            self._quit_app()
            return

        if self._tray_restore_event.is_set():
            self._tray_restore_event.clear()
            self._restore_from_tray()

        snapshot = self._runner_snapshot()
        if self._state_changed.is_set() or snapshot != self._last_snapshot:
            self._state_changed.clear()
            self._last_snapshot = snapshot
            paused, stopped, _pause_pending, err, completed = snapshot

            if err and err != self._script_error:
                self._script_error = err
                self._runner_started = False
                self._stopped_display = False
            elif not stopped and (not paused or completed is not None):
                self._runner_started = True
                self._stopped_display = False
            elif stopped and self.runner is not None and not err and not self._script_error:
                self.runner.wait()  # Esc may still be releasing the previous hooks.
                # Re-arm standby runner after a clean stop (e.g. Esc hotkey)
                # so both manual Start and global Start hotkey work immediately.
                self._runner_started = False
                self._stopped_display = True
                if self._selected_script:
                    self._prepare_runner(
                        self._selected_script, self._current_ui_settings(), save=False
                    )
                    self._last_snapshot = self._runner_snapshot()

            self._refresh_ui()

        self._sync_job = self.after(self.SYNC_INTERVAL_MS, self._sync_runner)

    # ------------------------------------------------------------------
    # UI State Rendering
    # ------------------------------------------------------------------

    def _refresh_ui(self) -> None:
        has_script = self._selected_script is not None
        paused, stopped, pause_pending, _, completed = self._runner_snapshot()
        running = (not stopped) and ((not paused) or pause_pending)

        # Title & Edit button
        self.script_title_label.configure(
            text=f"{self._selected_script}.py" if has_script else "未選取腳本",
            text_color=COLORS["text_primary"] if has_script else COLORS["text_muted"],
        )
        self.btn_edit_script.configure(
            state="normal" if has_script else "disabled",
            fg_color=COLORS["bg_elevated"] if has_script else COLORS["disabled_bg"],
            text_color=COLORS["text_primary"] if has_script else COLORS["disabled_text"],
        )

        # Status badge, detail line, and control buttons
        settings = self._current_ui_settings()
        start_hint = settings["start"] or "未設定"
        if not has_script:
            badge_text, badge_bg, badge_fg = "● 無腳本", COLORS["idle_soft"], COLORS["text_muted"]
            detail = "請將含 run() 的 .py 腳本放入 scripts 資料夾"
            primary_text, primary_state = "▶ 開始", "disabled"
            primary_fg, primary_hover = COLORS["disabled_bg"], COLORS["disabled_bg"]
            stop_state = "disabled"
        elif self._script_error:
            badge_text, badge_bg, badge_fg = "● 發生錯誤", COLORS["danger_soft"], COLORS["danger_text"]
            detail = "修正腳本後，按「重新開始」再試一次。"
            primary_text, primary_state = "▶ 重新開始", "normal"
            primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            stop_state = "disabled"
        elif not stopped and pause_pending:
            badge_text, badge_bg, badge_fg = "● 暫停中…", COLORS["amber_soft"], COLORS["amber_text"]
            detail = "正在等候腳本暫停。按「繼續」可取消，按「停止」可立即中斷。"
            if paused:
                primary_text, primary_state = "▶ 繼續", "normal"
                primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            else:
                primary_text, primary_state = "暫停中…", "disabled"
                primary_fg, primary_hover = COLORS["disabled_bg"], COLORS["disabled_bg"]
            stop_state = "normal"
        elif not stopped and not paused:
            badge_text, badge_bg, badge_fg = "● 執行中", COLORS["accent_soft"], COLORS["accent_text"]
            if settings["loop"]:
                detail = "循環執行中。腳本會在下一個可暫停的位置回應。"
            else:
                detail = "本輪完成後可再次執行。"
            primary_text, primary_state = "⏸ 暫停", "normal"
            primary_fg, primary_hover = COLORS["amber"], COLORS["amber_hover"]
            stop_state = "normal"
        elif not stopped and completed is not None:
            badge_text, badge_bg, badge_fg = "● 已完成", COLORS["accent_soft"], COLORS["accent_text"]
            detail = f"已完成第 {completed} 次執行。按「停止」可結束工作程序。"
            primary_text, primary_state = "▶ 再次執行", "normal"
            primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            stop_state = "normal"
        elif not stopped and paused and self._runner_started:
            badge_text, badge_bg, badge_fg = "● 已暫停", COLORS["amber_soft"], COLORS["amber_text"]
            detail = "按「繼續」接續執行，或按「停止」結束工作程序。"
            primary_text, primary_state = "▶ 繼續", "normal"
            primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            stop_state = "normal"
        elif self._stopped_display:
            badge_text, badge_bg, badge_fg = "● 已停止", COLORS["idle_soft"], COLORS["text_secondary"]
            if self._hotkey_error:
                detail = "按「開始」重新執行。全域熱鍵未啟用。"
            else:
                detail = f"按「開始」或 {start_hint} 重新執行。"
            primary_text, primary_state = "▶ 開始", "normal"
            primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            stop_state = "disabled"
        else:
            badge_text, badge_bg, badge_fg = "● 待命", COLORS["accent_soft"], COLORS["accent_text"]
            if self._hotkey_error:
                detail = "全域熱鍵未啟用。請使用上方按鈕。"
            else:
                detail = f"按「開始」或 {start_hint} 執行腳本。"
            primary_text, primary_state = "▶ 開始", "normal"
            primary_fg, primary_hover = COLORS["accent"], COLORS["accent_hover"]
            stop_state = "disabled"

        self.status_badge.configure(
            text=badge_text, fg_color=badge_bg, text_color=badge_fg
        )
        self.status_detail_label.configure(text=detail)
        self.btn_primary.configure(
            text=primary_text,
            state=primary_state,
            fg_color=primary_fg if primary_state == "normal" else COLORS["disabled_bg"],
            hover_color=primary_hover,
            text_color="#FFFFFF" if primary_state == "normal" else COLORS["disabled_text"],
        )
        self.btn_stop.configure(
            state=stop_state,
            fg_color=COLORS["danger"] if stop_state == "normal" else COLORS["disabled_bg"],
            hover_color=COLORS["danger_hover"],
            text_color="#FFFFFF" if stop_state == "normal" else COLORS["disabled_text"],
        )

        # Settings enabled while standby/paused/stopped, locked while running
        settings_state = "normal" if (has_script and not running) else "disabled"
        for combo in self.hotkey_combos.values():
            combo.configure(state=settings_state)
        self.loop_switch.configure(state=settings_state)

        # Hotkey error banner
        if self._hotkey_error:
            self.hotkey_error_label.configure(text=f"⚠ {self._hotkey_error}")
            self.hotkey_error_frame.grid()
        else:
            self.hotkey_error_frame.grid_remove()

        # Script error traceback panel
        if self._script_error:
            self.script_error_summary.configure(
                text=f"⚠ 執行錯誤：{_error_summary(self._script_error)}"
            )
            self.script_error_box.configure(state="normal")
            self.script_error_box.delete("1.0", "end")
            self.script_error_box.insert("1.0", self._script_error.strip())
            self.script_error_box.configure(state="disabled")
            self.settings_card.grid_remove()
            self.script_error_frame.grid()
        else:
            self.script_error_frame.grid_remove()
            self.settings_card.grid()

        self._update_script_list_styles()

    # ------------------------------------------------------------------
    # File Actions, Error Helpers & System Tray
    # ------------------------------------------------------------------

    def _open_scripts_folder(self) -> None:
        try:
            _open_folder(self.library.directory)
        except OSError as exc:
            messagebox.showerror("無法開啟腳本資料夾", str(exc), parent=self)

    def _edit_selected_script(self) -> None:
        if self._selected_script:
            self._edit_script(self._selected_script)

    def _edit_script(self, script_name: str) -> None:
        path = self.library.directory / f"{script_name}.py"
        if not path.is_file():
            messagebox.showerror("找不到腳本", str(path), parent=self)
            return
        try:
            _edit_script_file(path)
        except OSError as exc:
            messagebox.showerror("無法開啟編輯器", str(exc), parent=self)

    def _reveal_script(self, script_name: str) -> None:
        path = self.library.directory / f"{script_name}.py"
        try:
            _reveal_script_file(path)
        except OSError as exc:
            messagebox.showerror("無法開啟檔案位置", str(exc), parent=self)

    def _copy_script_error(self) -> None:
        if not self._script_error:
            return
        self.clipboard_clear()
        self.clipboard_append(self._script_error)

    def _dismiss_script_error(self) -> None:
        self._script_error = None
        if (
            self._selected_script
            and (self.runner is None or self.runner.stopped)
        ):
            self._prepare_runner(
                self._selected_script, self._current_ui_settings(), save=False
            )
            self._last_snapshot = self._runner_snapshot()
        self._refresh_ui()

    def _minimize_to_tray(self) -> None:
        if not self._tray_available:
            return
        if self._tray.start():
            self.withdraw()

    def _restore_from_tray(self) -> None:
        self._tray.stop()
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
        except tk.TclError:
            pass

    def on_close(self) -> None:
        if self._tray_available and self._minimize_to_tray_var.get():
            self._minimize_to_tray()
            if self._tray.active:
                return
        self._quit_app()

    def _quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True

        for job in (self._sync_job, self._scan_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._sync_job = None
        self._scan_job = None

        try:
            self._tray.stop()
            if self.runner is not None:
                self.runner.stop()
                self.runner = None
        finally:
            self.hotkey_manager.close()
            self.destroy()

    def run(self) -> None:
        self.mainloop()


def main() -> None:
    app = App()
    app.run()


if __name__ == "__main__":
    main()
