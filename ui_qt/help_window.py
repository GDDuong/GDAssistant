"""Offline Chat help and license."""
from pathlib import Path

from PySide6.QtWidgets import QDialog, QTabWidget, QTextBrowser, QVBoxLayout

from gd_core.translations import CHAT_ACTIONS, get_text


class HelpWindow(QDialog):
    def __init__(self, parent, lang, palette):
        super().__init__(parent)
        self.setWindowTitle(get_text("help", lang))
        self.resize(620, 480)
        self.tabs = QTabWidget()
        QVBoxLayout(self).addWidget(self.tabs)
        self.setStyleSheet(f"""
            QDialog, QTextBrowser, QTabBar::tab {{ background: {palette["panel"]}; color: {palette["foreground"]}; }}
            QTabBar::tab {{ padding: 9px 14px; }}
            QTabBar::tab:selected {{ border-bottom: 3px solid {palette["accent"]}; }}
            QTextBrowser {{ padding: 14px; border: none; }}
        """)
        vi = lang == "vi"

        def page(title, content):
            view = QTextBrowser()
            view.setPlainText(content)
            self.tabs.addTab(view, title)

        page("Hướng dẫn" if vi else "Guides", """Bắt đầu
Mở Cài đặt từ menu Tệp để kiểm tra khóa API Gemini. Chọn mô hình bên cạnh ô nhập, viết yêu cầu rồi nhấn Enter. Dùng dấu + để đính kèm tệp.

Quản lý trò chuyện
Tìm cuộc trò chuyện trong thanh bên. Nhấp chuột phải để ghim. Nhấn Esc để dừng trả lời. Bạn có thể soạn tin tiếp theo trong lúc chờ.

Chỉnh sửa và gửi lại
Sửa câu hỏi hoặc tạo lại câu trả lời để mở nhánh mới. Các thao tác có thể chạy lại. Hãy đính kèm lại ảnh trong tin nhắn mới.""" if vi else """Getting started
Open File → Settings to check your Gemini API key. Pick a model beside the composer, type a question and press Enter. Use + to attach files.

Managing chats
Search the sidebar and right-click a conversation to pin it. Press Escape to stop a reply. You can draft another message while waiting.

Revisiting an answer
Edit a prompt or regenerate a reply to start a new branch. Saved chats keep the original. Tool actions may run again. Send a new message to reattach images. Use Copy code to choose a block when a reply contains several.""")
        page("Hỏi đáp" if vi else "FAQ", ("""Vì sao không có phản hồi?
Kiểm tra kết nối, mô hình và hạn mức API trước khi thử lại.

Đóng cửa sổ có thoát ứng dụng không?
Ứng dụng vẫn chạy ở khay hệ thống. Chọn Thoát từ menu Tệp để thoát hẳn.

Trò chuyện tạm thời hoạt động thế nào?
""" if vi else """Why did my request fail?
Check your connection, model access and API quota before using Retry.

Does closing the window quit the app?
It stays in the system tray. Use File → Exit to quit.

What happens in File → Temporary Chat?
""") + get_text("temporary_info", lang))
        intro = ("Công cụ có thể gửi dữ liệu màn hình đến Gemini và thao tác trên máy. Đóng nội dung nhạy cảm trước khi dùng."
                 if vi else "Tools can send screen contents to Gemini and act on your computer. Close sensitive material first. Check activity during a reply to see which tools run.")
        page("Công cụ" if vi else "Tools", intro + "\n\n" + "\n".join(
            f"{labels[int(vi)]}  ·  {name}" for name, labels in sorted(CHAT_ACTIONS.items())))
        license_text = (Path(__file__).resolve().parents[1] / "LICENSE").read_text(encoding="utf-8")
        page("Giấy phép" if vi else "About & license", f"{parent.windowTitle()}\n\n{license_text}")
