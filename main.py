import sys
import os
import requests
import yt_dlp

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget,
    QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton,
    QMessageBox, QProgressBar,
    QFileDialog, QComboBox, QListWidget
)
from PyQt6.QtGui import QPixmap
from PyQt6.QtCore import Qt, QObject, pyqtSignal, QRunnable, QThreadPool


# ================== DARK THEME ==================
def dark_theme():
    return """
    QWidget {
        background-color: #2b2b2b;
        color: #f0f0f0;
    }
    QLineEdit, QTextEdit, QListWidget, QComboBox {
        background-color: #3c3c3c;
        color: #f0f0f0;
        border: 1px solid #555;
    }
    QPushButton {
        background-color: #444;
        color: #f0f0f0;
        border: 1px solid #555;
        padding: 5px;
    }
    QProgressBar {
        border: 1px solid #555;
        text-align: center;
        color: #f0f0f0;
    }
    QProgressBar::chunk {
        background-color: #00aa00;
    }
    """


# ================== SIGNALS ==================
class WorkerSignals(QObject):
    progress = pyqtSignal(int)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)


# ================== DOWNLOAD TASK ==================
class DownloadTask(QRunnable):
    def __init__(self, url, path, mode, cookies):
        super().__init__()
        self.url = url
        self.path = path
        self.mode = mode
        self.cookies = cookies
        self.signals = WorkerSignals()

    def run(self):
        try:
            ydl_opts = {
                "outtmpl": os.path.join(self.path, "%(title)s.%(ext)s"),
                "progress_hooks": [self._progress_hook],
                "quiet": True
            }

            if self.cookies:
                ydl_opts["cookiefile"] = self.cookies

            if self.mode == "audio":
                ydl_opts["format"] = "bestaudio"
            elif self.mode == "video_only":
                ydl_opts["format"] = "bestvideo"
            else:
                ydl_opts["format"] = "best"

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([self.url])

            self.signals.finished.emit(self.url)

        except Exception as e:
            self.signals.error.emit(str(e))

    def _progress_hook(self, d):
        if d["status"] == "downloading":
            percent = d.get("_percent_str", "0%").replace("%", "")
            try:
                self.signals.progress.emit(int(float(percent)))
            except ValueError:
                pass


# ================== MAIN WINDOW ==================
class VideoDownloader(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Downloader")
        self.resize(650, 550)

        self.download_dir = os.path.abspath("downloads")
        os.makedirs(self.download_dir, exist_ok=True)

        self.cookies_file = None

        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)  # очередь (1 за раз)

        self._build_ui()

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        # URL
        row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://youtube.com/...")
        row.addWidget(QLabel("URL:"))
        row.addWidget(self.url_input)
        layout.addLayout(row)

        # Buttons
        btns = QHBoxLayout()
        self.preview_btn = QPushButton("Превью")
        self.preview_btn.clicked.connect(self.load_preview)
        btns.addWidget(self.preview_btn)

        self.folder_btn = QPushButton("Папка")
        self.folder_btn.clicked.connect(self.select_folder)
        btns.addWidget(self.folder_btn)

        self.cookies_btn = QPushButton("Cookies")
        self.cookies_btn.clicked.connect(self.select_cookies)
        btns.addWidget(self.cookies_btn)

        layout.addLayout(btns)

        # Preview
        self.preview = QLabel("Превью")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedHeight(160)
        self.preview.setStyleSheet("border:1px solid gray")
        layout.addWidget(self.preview)

        # Settings
        self.type_box = QComboBox()
        self.type_box.addItems([
            "Видео + звук",
            "Видео без звука",
            "Только аудио"
        ])
        layout.addWidget(self.type_box)

        # Queue
        layout.addWidget(QLabel("Очередь загрузок:"))
        self.queue_list = QListWidget()
        layout.addWidget(self.queue_list)

        # Download
        self.download_btn = QPushButton("Добавить в очередь")
        self.download_btn.clicked.connect(self.add_to_queue)
        layout.addWidget(self.download_btn)

        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        self.status = QLabel("Готово")
        layout.addWidget(self.status)

    # ================== LOGIC ==================
    def load_preview(self):
        url = self.url_input.text().strip()
        if not url:
            return QMessageBox.warning(self, "Ошибка", "Введите ссылку")

        video_id = url.split("v=")[-1][:11]
        img_url = f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg"

        try:
            r = requests.get(img_url, timeout=10)
            pixmap = QPixmap()
            pixmap.loadFromData(r.content)
            self.preview.setPixmap(
                pixmap.scaled(
                    self.preview.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
            )
            self.status.setText("Превью загружено")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка загрузки")
        if folder:
            self.download_dir = folder

    def select_cookies(self):
        file, _ = QFileDialog.getOpenFileName(self, "Cookies", "", "*.txt")
        if file:
            self.cookies_file = file

    def add_to_queue(self):
        url = self.url_input.text().strip()
        if not url:
            return QMessageBox.warning(self, "Ошибка", "Введите ссылку")

        mode_map = {
            "Видео + звук": "video_audio",
            "Видео без звука": "video_only",
            "Только аудио": "audio"
        }

        task = DownloadTask(
            url,
            self.download_dir,
            mode_map[self.type_box.currentText()],
            self.cookies_file
        )

        task.signals.progress.connect(self.progress.setValue)
        task.signals.finished.connect(self.task_finished)
        task.signals.error.connect(self.task_error)

        self.queue_list.addItem(url)
        self.pool.start(task)

        self.status.setText("Добавлено в очередь")

    def task_finished(self, url):
        self.status.setText("Загрузка завершена")
        self.queue_list.takeItem(0)
        self.progress.setValue(0)

    def task_error(self, msg):
        QMessageBox.critical(self, "Ошибка", msg)
        self.status.setText("Ошибка")


# ================== START ==================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(dark_theme())
    win = VideoDownloader()
    win.show()
    app.exec()
