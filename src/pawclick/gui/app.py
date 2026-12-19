import ctypes
import logging
import multiprocessing as mp
import os
import sys
import threading
from importlib import resources

import customtkinter
from PIL import Image

from pawclick.hotkeys import HotkeyManager
from pawclick.scripts import ScriptLibrary, application_dir
from pawclick.runner import ScriptRunner

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s", level=logging.INFO
)

customtkinter.set_appearance_mode("dark")  # Modes: system (default), light, dark
customtkinter.set_default_color_theme(
    "green"
)  # Themes: blue (default), dark-blue, green
customtkinter.set_widget_scaling(2)


def get_icon_path():
    try:
        with resources.path("pawclick.assets", "icon.ico") as icon_path:
            return str(icon_path)
    except Exception as e:
        icon_path = os.path.join(os.path.dirname(sys.executable), "assets", "icon.ico")
        if os.path.exists(icon_path):
            return icon_path
        icon_path = os.path.join(
            getattr(sys, "_MEIPASS", os.path.abspath(".")), "assets", "icon.ico"
        )
        if os.path.exists(icon_path):
            return icon_path
    return ""


ICON_PATH = get_icon_path()


def disable_ime(root):
    try:
        hwnd = root.winfo_id()
        ctypes.windll.imm32.ImmAssociateContext(hwnd, None)
    except Exception as e:
        logging.warning("Error disabling IME: %s", e)


class Button(customtkinter.CTkButton):
    def __init__(self, master=None, **kwargs):
        self.origin_fg_color = None
        self.disabled_fg_color = "#808080"
        super().__init__(master=master, **kwargs)

    def _draw(self, no_color_updates=False):
        if self.origin_fg_color is None:
            self.origin_fg_color = self._fg_color
        self._fg_color = (
            self.disabled_fg_color
            if self._state == "disabled"
            else self.origin_fg_color
        )
        super()._draw(no_color_updates=no_color_updates)

    def configure(self, require_redraw=False, **kwargs):
        if "fg_color" in kwargs:
            self.origin_fg_color = kwargs["fg_color"]
        super().configure(require_redraw, **kwargs)


class CustomHotkeyDialog(customtkinter.CTkToplevel):
    def __init__(self):
        super().__init__()
        disable_ime(self)

        self.title("Custom Hotkey")
        self.geometry("450x250")
        self.result = None
        self.current_key = None

        # Make dialog modal
        self.transient(self.master)
        self.grab_set()

        # Current key label
        self.key_label = customtkinter.CTkLabel(
            self, text="Press any key...", font=("Helvetica", 14)
        )
        self.key_label.pack(pady=10)

        # Button frame
        button_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        button_frame.pack(pady=20)

        # OK button
        self.ok_button = customtkinter.CTkButton(
            button_frame, text="OK", width=80, command=self.on_ok
        )
        self.ok_button.pack(side="left", padx=10)
        self.ok_button.configure(state="disabled")

        # Cancel button
        self.cancel_button = customtkinter.CTkButton(
            button_frame, text="Cancel", width=80, command=self.on_cancel
        )
        self.cancel_button.pack(side="left", padx=10)

        import keyboard

        self._keyboard_hook = keyboard.hook(self.on_key_press)

        # Center the dialog
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def on_key_press(self, event):
        self.current_key = event.name
        self.key_label.configure(text=f"{self.current_key}")
        self.ok_button.configure(state="normal")

    def on_ok(self):
        self.result = self.current_key
        self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()

    def destroy(self):
        import keyboard

        try:
            keyboard.unhook(self._keyboard_hook)
        except Exception:
            try:
                keyboard.unhook(self.on_key_press)
            except Exception:
                pass
        super().destroy()


class App(customtkinter.CTk):
    def __init__(self):
        self.runner = None
        self._state_changed = threading.Event()
        self.hotkey_manager = HotkeyManager()
        self.library = ScriptLibrary(application_dir())
        self.hotkey_options = {
            "function_keys": [
                "F1",
                "F2",
                "F3",
                "F4",
                "F5",
                "F6",
                "F7",
                "F8",
                "F9",
                "F10",
                "F11",
                "F12",
            ],
            "mouse": ["mouse.left", "mouse.right", "mouse.middle"],
        }

        super().__init__()
        disable_ime(self)

        self.title("PawClick")
        self.minsize(600, 800)
        if os.path.exists(ICON_PATH):
            self.iconbitmap(ICON_PATH)

        self.font = customtkinter.CTkFont(size=16, family="Noto Sans CJK TC")
        self.create_widgets()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(40, self._sync_runner)
        self.after(1500, self._refresh_scripts)

    def on_close(self):
        try:
            if self.runner:
                self.runner.stop()
                self.runner = None
        finally:
            self.hotkey_manager.close()
            self.destroy()

    def create_hotkey_menu(self, parent, default_value):
        options = []
        for key_group in self.hotkey_options.values():
            if isinstance(key_group, list):
                options.extend(key_group)
        options.append("Custom...")

        def on_hotkey_select(choice):
            if choice == "Custom...":
                dialog = CustomHotkeyDialog()
                self.wait_window(dialog)
                if dialog.result:
                    menu.last_choice = dialog.result
                    menu.set(dialog.result)
                else:
                    menu.set(menu.last_choice)
            else:
                menu.last_choice = choice

        menu = customtkinter.CTkOptionMenu(
            parent, width=100, font=self.font, values=options, command=on_hotkey_select
        )
        menu.last_choice = default_value
        menu.set(default_value)
        return menu

    def create_widgets(self):
        image = (
            Image.open(ICON_PATH)
            if os.path.exists(ICON_PATH)
            else Image.new("RGBA", (10, 10), (255, 0, 0, 0))
        )
        icon = customtkinter.CTkImage(light_image=image, size=(60, 60))
        label = customtkinter.CTkLabel(self, image=icon, text="")
        label.pack(side="top", pady=10)

        # --- Script Selection ---
        frame = customtkinter.CTkFrame(self, fg_color="transparent")
        frame.pack(expand=True, ipadx=10, pady=10)

        scripts = self.library.names()
        selected = self.library.preferred(scripts)
        settings = self.library.settings(selected)
        self.menu_scripts = customtkinter.CTkOptionMenu(
            frame, width=160, font=self.font, values=scripts,
            command=self._restore_settings,
        )
        self.menu_scripts.configure(
            button_color=self.menu_scripts.cget("fg_color"),
            button_hover_color=self.menu_scripts.cget("fg_color"),
        )
        self.menu_scripts.set(selected or "Select Script")
        self.menu_scripts.pack(side="left")

        self.btn_load = Button(
            frame, width=80, font=self.font, text="Load", command=self.load_script
        )
        self.btn_load.pack(side="right")

        # --- Hotkey Configuration ---
        hotkey_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        hotkey_frame.pack(expand=True, pady=10)

        self.entry_hotkeys = {}
        row = 0
        for hotkey in ["start", "pause", "stop"]:
            label = customtkinter.CTkLabel(
                hotkey_frame, font=self.font, text=f"{hotkey.capitalize()}:"
            )
            label.grid(row=row, column=0, padx=10, ipady=10)

            menu = self.create_hotkey_menu(hotkey_frame, settings[hotkey])
            menu.grid(row=row, column=1)
            self.entry_hotkeys[hotkey] = menu
            row += 1

        label = customtkinter.CTkLabel(hotkey_frame, font=self.font, text="Loop:")
        label.grid(row=row, column=0, padx=10, ipady=10)
        self.checkbox_loop = customtkinter.CTkCheckBox(
            hotkey_frame,
            text="",
            width=50,
            height=28,
            checkbox_height=22,
            checkbox_width=22,
        )
        self.checkbox_loop.grid(row=row, column=1)
        self.entry_hotkeys["loop"] = self.checkbox_loop
        if settings["loop"]:
            self.checkbox_loop.select()

        # --- Button Frame ---
        btn_frame = customtkinter.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(expand=True, pady=10, ipadx=10)

        self.btn_pause = Button(
            btn_frame,
            width=100,
            font=self.font,
            text="Start",
            command=self.pause_script,
        )
        self.btn_pause.pack(side="left")
        self.btn_stop = Button(
            btn_frame, width=100, font=self.font, text="Stop", command=self.stop_script
        )
        self.btn_stop.configure(fg_color="#B00020", hover_color="#800018")
        self.btn_stop.pack(side="right")

        self.btn_pause.configure(state="disabled")
        self.btn_stop.configure(state="disabled")

    def _refresh_scripts(self):
        if self.runner is None or self.runner.stopped:
            names = self.library.names()
            if names != self.menu_scripts.cget("values"):
                self.menu_scripts.configure(values=names)
                if self.menu_scripts.get() not in names:
                    selected = self.library.preferred(names)
                    self.menu_scripts.set(selected or "Select Script")
                    self._restore_settings(selected)
        self.after(1500, self._refresh_scripts)

    def _restore_settings(self, script_name):
        settings = self.library.settings(script_name)
        for action in ("start", "pause", "stop"):
            menu = self.entry_hotkeys[action]
            menu.last_choice = settings[action]
            menu.set(settings[action])
        if settings["loop"]:
            self.checkbox_loop.select()
        else:
            self.checkbox_loop.deselect()

    def on_script_state_change(self, paused, stopped):
        # A hook or listener can notify while Tk is blocking in stop().
        # Never call Tcl from that thread, even to schedule an after() call.
        self._state_changed.set()

    def _sync_runner(self):
        if self._state_changed.is_set():
            self._state_changed.clear()
            # A late notification from a previous session must not overwrite
            # the current session's state.
            state = self.runner.state() if self.runner else (True, True)
            self._apply_state(*state)
        self.after(40, self._sync_runner)

    def _apply_state(self, paused, stopped):
        self.btn_load.configure(state="normal" if stopped else "disabled")
        self.menu_scripts.configure(state="normal" if stopped else "disabled")
        self.btn_pause.configure(state="disabled" if stopped else "normal")
        self.btn_stop.configure(state="disabled" if stopped else "normal")
        self.btn_pause.configure(text="Start" if paused else "Pause")

        for key in self.entry_hotkeys:
            self.entry_hotkeys[key].configure(state="normal" if stopped else "disabled")

    def load_script(self):
        script_name = self.menu_scripts.get()
        if not script_name or script_name == "Select Script":
            logging.error("No script selected.")
            return
        script_path = self.library.directory / f"{script_name}.py"
        if not script_path.is_file():
            logging.error("Script not found: %s", script_path)
            return

        try:
            if self.runner:
                self.runner.stop()
                self.runner = None

            settings = {key: menu.get() for key, menu in self.entry_hotkeys.items()}
            settings["loop"] = bool(settings["loop"])
            self.runner = ScriptRunner(
                hotkeys=self.hotkey_manager,
                startkey=settings["start"],
                pausekey=settings["pause"],
                stopkey=settings["stop"],
                script_name=script_name,
                scripts_dir=str(self.library.directory),
                working_dir=str(self.library.directory.parent),
                loop=settings["loop"],
                on_state_change=self.on_script_state_change,
            )

            self._apply_state(*self.runner.state())
            self.library.remember(script_name, settings)
            logging.info("Loaded %s successfully.", script_name)
        except Exception as e:
            logging.error(f"Error executing script {script_name}: {e}")

    def pause_script(self):
        if not self.runner:
            return
        if self.runner.paused:
            self.runner.start()
        else:
            self.runner.pause()

    def stop_script(self):
        if self.runner:
            self.runner.stop()
            self.runner = None
            self._apply_state(True, True)

    def run(self):
        self.mainloop()


def main():
    mp.freeze_support()
    app = App()
    app.run()


if __name__ == "__main__":
    main()
