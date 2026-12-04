"""起動: python3 -m soramado"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QMessageBox


def light_default() -> bool:
    """軽いモードを使うか。設定がなければ、メモリが 8GB より少ないパソコンで使う。"""
    from PySide6.QtCore import QSettings
    v = QSettings("Soramado", "Soramado").value("view/light")
    if v is not None:
        return str(v).lower() == "true"
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) < 7.5 * 2 ** 20
    except (OSError, ValueError):
        pass
    return False


def main() -> int:
    light = light_default()
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.OpenGL)
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(0 if light else 4)          # 軽いモードでは、ふちのギザギザ取り（MSAA）をしない
    QSurfaceFormat.setDefaultFormat(fmt)
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    app = QApplication(sys.argv)
    app.setApplicationName("Soramado")
    app.setApplicationDisplayName("そらみ窓")
    app.setDesktopFileName("soramado")

    from .app import make_window, parse_launch
    opts = parse_launch(sys.argv[1:])
    try:
        w = make_window()
        w.show()
        if opts:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(300, lambda: w.apply_launch(opts))
    except Exception as exc:  # noqa: BLE001
        QMessageBox.critical(None, "そらみ窓", f"起動できませんでした。\n\n{exc}")
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
