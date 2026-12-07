import sys
import os
import traceback

# Under pythonw.exe (the Windows launcher) there is no console, so errors would vanish: write them to crash.log
if sys.stderr is None or sys.stdout is None:
    _log = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'crash.log'), 'a', buffering=1, encoding='utf-8')
    sys.stderr = sys.stderr or _log
    sys.stdout = sys.stdout or _log
    import faulthandler
    faulthandler.enable(_log)  # also records native crashes (e.g. inside Qt)

def _log_exception(exc_type, exc, tb):
    traceback.print_exception(exc_type, exc, tb)
sys.excepthook = _log_exception

# Add the src directory to the python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), 'src')))

from ui.main_window import MainWindow
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from qt_material import apply_stylesheet

def main():
    app = QApplication(sys.argv)
    
    # Apply a modern dark theme
    apply_stylesheet(app, theme='dark_teal.xml')
    
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'icon.png')))
    window = MainWindow(app)
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
