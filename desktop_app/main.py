import ctypes
import sys
from ui.main_window import InfoViaDesktopApp


def _ativar_dpi_windows():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def main():
    _ativar_dpi_windows()
    app = InfoViaDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
