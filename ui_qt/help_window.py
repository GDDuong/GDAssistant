"""Offline Chat help and license."""
from html import escape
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

        guides = [
            ("Gửi tin nhắn đầu tiên", "Mở Cài đặt bằng biểu tượng bánh răng và kiểm tra khóa API Gemini. Chọn mô hình cạnh ô nhập. Nhấn Enter để gửi hoặc Shift+Enter để xuống dòng. Dùng dấu + để đính kèm tệp. Kiểm tra nội dung trước khi gửi cho Gemini."),
            ("Tìm và sắp xếp", "Nhấn Ctrl+N để tạo cuộc trò chuyện. Dùng Ctrl+L để nhập tin nhắn và Ctrl+K để tìm kiếm. Trong danh sách, nhấn Shift+F10 hoặc chọn nút ⋯ để mở menu. Nhập một cụm từ trong tiêu đề hoặc nội dung vào ô tìm kiếm. Bật Hiện lưu trữ nếu không thấy cuộc trò chuyện. Nhấp chuột phải để ghim, đổi tên hoặc lưu trữ. Trong Cài đặt, chọn Mở lại lần trước để tiếp tục khi khởi động."),
            ("Trong khi chờ", "Bạn có thể soạn tin tiếp theo hoặc chuyển sang cuộc trò chuyện khác. Nhấn Esc để dừng phản hồi đang xem. Thao tác đã thực hiện sẽ không được hoàn tác. Kiểm tra hoạt động của công cụ trước khi thử lại."),
            ("Các biểu tượng dưới tin nhắn", "Di chuột để xem tên nút. Hai trang giấy sao chép cả câu trả lời. Dấu ngoặc mã cho phép chọn đoạn mã. Dấu tích xác nhận đã sao chép."),
            ("Sửa câu hỏi hoặc tạo lại", "Chọn bút chì để sửa và gửi lại, hoặc hai mũi tên để hỏi lại cùng câu hỏi. Với cuộc trò chuyện đã lưu, ứng dụng mở nhánh mới và giữ nguyên bản gốc. Hãy đính kèm lại ảnh hoặc tệp nhị phân trong tin nhắn mới. Công cụ có thể chạy lại."),
            ("Mô hình và ngữ cảnh", "Mở danh sách mô hình để chọn mức suy luận được hỗ trợ. Mức cao hơn có thể mất thêm thời gian. Chỉ báo ngữ cảnh ước tính phần dung lượng đã dùng. Khi gần đầy, hãy yêu cầu tóm tắt rồi dán bản tóm tắt vào cuộc trò chuyện mới."),
            ("Trò chuyện tạm thời", "Chọn Trò chuyện tạm thời trong menu Tệp. " + get_text("temporary_info", lang)),
        ] if vi else [
            ("Send your first message", "Open Settings with the gear and check your Gemini API key. Pick a model beside the composer. Press Enter to send or Shift+Enter for a new line. Use + to attach a file. Review its contents before sending it to Gemini."),
            ("Find and organize chats", "Press Ctrl+N for a new chat, Ctrl+L to focus the composer or Ctrl+K to search. In the list, press Shift+F10 or choose ⋯ to open conversation actions. Search for a phrase from the title or a message. Turn on Show archived if a conversation is missing. Right-click a chat to pin, rename or archive it. To resume where you left off, choose Last Opened under On startup in Settings."),
            ("While a reply is running", "Draft your next question or switch chats to work on another request. Escape stops the reply in the current chat. It cannot undo completed actions. Check tool activity before choosing Retry, especially if a tool may have changed a file."),
            ("Copy text or code", "Hover over an icon for its name. The two overlapping pages copy the full response. The code brackets copy just the code. If there are several blocks, choose one from the menu. A check mark confirms the copy."),
            ("Edit or regenerate", "Use the pencil to revise and resend a prompt. Use the circular arrows to ask the same question again. In saved chats, both start a new branch with the earlier messages and leave the original intact. Reattach images or binary files in a new message. Tool actions may run again."),
            ("Choose effort and manage context", "Open the model menu to choose a supported thinking level. Higher effort may take longer. The context meter estimates how much of the model’s window is in use. When it is nearly full, ask for a summary and paste it into a new chat."),
            ("Start a temporary chat", "Choose File → Temporary Chat. " + get_text("temporary_info", lang)),
        ]
        guide = QTextBrowser()
        guide.setHtml("".join(f"<h3>{escape(title)}</h3><p>{escape(body)}</p>" for title, body in guides))
        self.tabs.addTab(guide, "Hướng dẫn" if vi else "Guides")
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
