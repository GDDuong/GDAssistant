"""Local Chat headings. Each pair is English, Vietnamese."""
import os
from datetime import datetime
from pathlib import Path
from random import choice

from PySide6.QtCore import QLocale, QSettings

from gd_core.translations import get_text


_HOLIDAYS = {
    (1, 1): (
        ("Happy New Year!", "Chúc mừng năm mới!"),
        ("Hello, {year}!", "Xin chào {year}!"),
        ("First idea of {year}?", "Ý tưởng đầu năm {year}?"),
        ("New year, new plans?", "Năm mới, kế hoạch mới?"),
    ),
    (2, 14): (
        ("Happy Valentine’s Day!", "Valentine vui vẻ!"),
        ("Writing a love note?", "Viết lời nhắn yêu thương nhé?"),
    ),
    (10, 31): (
        ("Happy Halloween!", "Halloween vui vẻ!"),
        ("Got a spooky idea?", "Có ý tưởng ma quái nào không?"),
    ),
    (12, 24): (
        ("Happy Christmas Eve!", "Đêm Giáng sinh an lành!"),
        ("One last gift idea?", "Cần gợi ý quà Noel không?"),
    ),
    (12, 25): (
        ("Merry Christmas!", "Giáng sinh vui vẻ!"),
        ("What’s on your wish list?", "Bạn ước gì dịp Noel này?"),
    ),
    (12, 31): (
        ("One last idea for {year}?", "Ý tưởng cuối năm {year}?"),
        ("Looking back on {year}?", "Cùng nhìn lại năm {year}?"),
        ("Plans for the new year?", "Năm mới có kế hoạch gì chưa?"),
    ),
}

# End hour (exclusive) in local time.
_PERIODS = (
    (5, (
        ("Still up?", "Bạn vẫn thức à?"),
        ("A late-night idea?", "Ý tưởng lúc đêm khuya?"),
        ("What’s keeping you up?", "Điều gì làm bạn thao thức?"),
        ("Quiet hours, big ideas?", "Đêm yên tĩnh, ý tưởng lớn?"),
    )),
    (12, (
        ("Good morning!", "Chào buổi sáng!"),
        ("What’s first today?", "Hôm nay bắt đầu với gì nhỉ?"),
        ("Ready to start the day?", "Sẵn sàng cho ngày mới chưa?"),
        ("Let’s plan the morning.", "Lên kế hoạch buổi sáng nhé."),
        ("What’s on today’s list?", "Hôm nay cần làm gì nhỉ?"),
    )),
    (17, (
        ("Good afternoon!", "Chào buổi chiều!"),
        ("What’s next today?", "Hôm nay làm gì tiếp nhỉ?"),
        ("Time for a fresh idea?", "Thử một ý tưởng mới nhé?"),
        ("How’s your day going?", "Hôm nay bạn thế nào?"),
        ("What can we finish today?", "Hôm nay mình hoàn tất gì nhỉ?"),
    )),
    (22, (
        ("Good evening!", "Chào buổi tối!"),
        ("How was your day?", "Hôm nay của bạn thế nào?"),
        ("What’s on for tonight?", "Tối nay có kế hoạch gì?"),
        ("Planning tomorrow?", "Lên kế hoạch ngày mai nhé?"),
        ("Time to unwind?", "Thư giãn một chút nhé?"),
    )),
    (24, (
        ("One more thing tonight?", "Tối nay còn việc gì không?"),
        ("A thought before bed?", "Trước khi ngủ, bạn nghĩ gì?"),
        ("Ready to wrap up today?", "Khép lại ngày hôm nay nhé?"),
        ("Up late with an idea?", "Đêm rồi, có ý tưởng gì mới?"),
    )),
)

_EVERYDAY = (
    ("What’s on your mind?", "Bạn đang nghĩ gì?"),
    ("What are we making?", "Mình cùng làm gì nhỉ?"),
    ("Want to explore an idea?", "Thử khám phá ý tưởng mới?"),
    ("What can I help with?", "Mình giúp gì được bạn?"),
    ("What are you curious about?", "Bạn đang tò mò về điều gì?"),
    ("Need a second opinion?", "Cần thêm một góc nhìn?"),
    ("What’s the big question?", "Câu hỏi lớn hôm nay là gì?"),
    ("Let’s start small.", "Bắt đầu từ việc nhỏ nhé."),
    ("Tell me the short version.", "Kể ngắn gọn cho mình nghe nhé."),
    ("Got a minute to brainstorm?", "Cùng nghĩ vài ý tưởng nhé?"),
    ("What’s worth a closer look?", "Bạn muốn xem kỹ điều gì?"),
    ("I’m all ears.", "Mình nghe đây."),
    ("How can I make today easier?", "Mình giúp gì cho hôm nay nhẹ hơn?"),
    ("What’s the tricky part?", "Phần nào khó nhất?"),
    ("One question at a time.", "Từng câu hỏi một nhé."),
    ("Have a wild idea?", "Có ý tưởng táo bạo nào không?"),
    ("Where did we leave off?", "Mình đang làm đến đâu nhỉ?"),
    ("What’s the plan?", "Kế hoạch là gì nào?"),
    ("Something on your screen?", "Có gì trên màn hình vậy?"),
    ("What caught your eye?", "Điều gì khiến bạn chú ý?"),
    ("Let’s talk it through.", "Cùng bàn thử nhé."),
    ("Need a quick answer?", "Cần câu trả lời nhanh không?"),
    ("What’s the next step?", "Bước tiếp theo là gì?"),
    ("Start with a rough idea.", "Cứ nói ý tưởng ban đầu nhé."),
    ("A little help getting started?", "Cần giúp để bắt đầu không?"),
    ("What would you like to learn?", "Bạn muốn học gì?"),
    ("Thinking out loud?", "Cứ nói điều bạn đang nghĩ nhé."),
    ("What are we exploring?", "Mình khám phá gì đây?"),
    ("What’s puzzling you?", "Có gì khiến bạn băn khoăn?"),
    ("Let’s figure it out.", "Cùng tìm cách nhé."),
    ("What’s the goal?", "Mục tiêu của bạn là gì?"),
    ("Ready when you are.", "Mình sẵn sàng rồi."),
    ("What needs a fresh look?", "Thử nhìn lại điều gì nhỉ?"),
    ("Need a hand with a file?", "Cần giúp với tệp nào không?"),
    ("What’s in your notes?", "Bạn ghi chú gì thế?"),
    ("Have a draft to polish?", "Có bản nháp nào cần sửa?"),
    ("What’s the story?", "Chuyện là thế nào?"),
    ("Want a quick recap?", "Cần tóm tắt nhanh không?"),
    ("What should we try next?", "Tiếp theo mình thử gì nhỉ?"),
    ("What are you working on?", "Bạn đang làm gì thế?"),
    ("Show me what you’ve got.", "Cho mình xem thử nào."),
    ("What’s on your desk today?", "Hôm nay bạn có việc gì?"),
    ("Need a sounding board?", "Muốn chia sẻ ý tưởng không?"),
    ("Got a question or two?", "Có câu nào muốn hỏi không?"),
    ("Let’s find the right words.", "Cùng tìm cách diễn đạt nhé."),
    ("Which option looks better?", "Bạn đang cân nhắc lựa chọn nào?"),
    ("What’s missing?", "Còn thiếu gì nhỉ?"),
    ("Let’s put ideas in order.", "Cùng sắp xếp ý tưởng nhé."),
    ("Any loose ends?", "Còn việc gì dang dở không?"),
    ("What’s your starting point?", "Bạn muốn bắt đầu từ đâu?"),
    ("Want to compare a few ideas?", "Cùng so sánh vài ý tưởng nhé?"),
    ("What would you change?", "Bạn muốn thay đổi điều gì?"),
    ("What’s the simplest version?", "Cách đơn giản nhất là gì?"),
    ("Something worth sharing?", "Có gì muốn chia sẻ không?"),
    ("Let’s sketch out a plan.", "Cùng phác thảo kế hoạch nhé."),
    ("What’s new with you?", "Dạo này bạn có gì mới?"),
    ("What are we reading?", "Mình đọc gì đây?"),
    ("Need a clearer explanation?", "Cần giải thích rõ hơn không?"),
    ("What sparked that idea?", "Điều gì gợi cho bạn ý tưởng đó?"),
    ("What’s at the top of the list?", "Việc nào cần ưu tiên?"),
    ("Let’s take it step by step.", "Mình làm từng bước nhé."),
    ("Your call. Where to first?", "Bạn chọn nhé. Bắt đầu từ đâu?"),
    ("What needs sorting out?", "Có gì cần sắp xếp lại?"),
    ("Bring me a challenge.", "Thử thách mình đi."),
    ("Let’s try a different angle.", "Thử góc nhìn khác nhé."),
    ("Is there a shortcut?", "Có cách nào nhanh hơn không?"),
    ("What’s the fun part?", "Phần nào thú vị nhất?"),
    ("Want to make a checklist?", "Lập danh sách việc cần làm nhé?"),
    ("What do you want to know?", "Bạn muốn biết điều gì?"),
    ("Got a few ideas to test?", "Có ý tưởng nào muốn thử?"),
    ("Let’s get unstuck.", "Cùng gỡ rối nhé."),
    ("What’s the first question?", "Câu hỏi đầu tiên là gì?"),
    ("A quick task or a deep dive?", "Làm nhanh hay tìm hiểu kỹ?"),
    ("Any plans taking shape?", "Có kế hoạch nào mới không?"),
    ("What are we choosing between?", "Bạn đang phân vân điều gì?"),
    ("Need a little inspiration?", "Cần chút cảm hứng không?"),
    ("What’s the main idea?", "Ý chính là gì nhỉ?"),
    ("Let’s make a first draft.", "Viết bản nháp đầu tiên nhé."),
    ("What would help right now?", "Lúc này bạn cần gì nhất?"),
    ("What are we writing?", "Mình viết gì đây?"),
    ("Let’s connect the dots.", "Cùng xâu chuỗi các ý nhé."),
    ("What’s worth a second read?", "Có gì cần đọc lại không?"),
    ("What’s the next small win?", "Việc nhỏ tiếp theo là gì?"),
    ("Want to talk through a decision?", "Cùng bàn trước khi quyết nhé?"),
    ("What should we save for later?", "Để dành việc gì cho sau nhỉ?"),
    ("Try me with a question.", "Đố mình một câu đi."),
    ("What’s on the agenda?", "Hôm nay có mục nào cần bàn?"),
    ("Let’s make sense of it.", "Cùng tìm hiểu cho rõ nhé."),
    ("What have you been wondering?", "Bạn đang thắc mắc điều gì?"),
    ("What’s the latest idea?", "Ý tưởng mới nhất là gì?"),
    ("Just a thought? That works.", "Ý tưởng còn sơ khai cũng được."),
    ("What do you see so far?", "Đến giờ bạn thấy gì rồi?"),
    ("Have a number to check?", "Có con số nào cần kiểm tra?"),
    ("What deserves more time?", "Điều gì đáng dành thêm thời gian?"),
    ("Let’s start with one line.", "Bắt đầu bằng một dòng nhé."),
    ("Anything you’d like to revisit?", "Bạn muốn xem lại điều gì?"),
    ("What do we tackle first?", "Mình xử lý việc nào trước?"),
    ("Let’s find a way forward.", "Cùng tìm hướng đi tiếp nhé."),
    ("What’s the best outcome?", "Bạn mong kết quả thế nào?"),
    ("A question before we begin?", "Bạn muốn hỏi gì trước khi bắt đầu?"),
    ("What’s been on your list?", "Còn việc nào trong danh sách?"),
    ("Let’s turn notes into a plan.", "Từ ghi chú đến kế hoạch nhé."),
    ("What’s worth trying once?", "Có gì đáng thử một lần?"),
    ("What do you want to finish?", "Bạn muốn hoàn thành việc gì?"),
    ("What would you like to share?", "Bạn muốn chia sẻ gì nào?"),
    ("What can we simplify?", "Mình đơn giản hóa phần nào nhé?"),
)


def home_greeting(lang: str, previous: str = "", now: datetime | None = None, recent=()) -> str:
    now = now or datetime.now()
    vi = lang == "vi"
    special = [pair[vi].format(year=now.year)
               for pair in _HOLIDAYS.get((now.month, now.day), ())]
    if vi and (now.month, now.day) == (9, 2):
        special = ["Mừng Quốc khánh Việt Nam!", "Ngày 2 tháng 9 vui vẻ!"]

    period = next(lines for end, lines in _PERIODS if now.hour < end)
    context = [pair[vi] for pair in period]
    locale = QLocale("vi_VN" if vi else "en_US")
    day = locale.dayName(now.isoweekday())
    date = locale.toString(now.date(), "d/M" if vi else "MMM d")
    context.extend([
        f"{day} làm gì nhỉ?" if vi else f"What’s on for {day}?",
        f"Kế hoạch ngày {date}?" if vi else f"Plans for {date}?",
    ])
    if now.weekday() >= 5:
        context.extend(["Cuối tuần vui vẻ!", "Cuối tuần làm gì nhỉ?"] if vi else
                       ["Happy weekend!", "Any weekend plans?"])
    elif now.weekday() == 0:
        context.append("Tuần mới, mục tiêu mới?" if vi else "New week, new goals?")
    if now.day == 1:
        context.append("Tháng mới có gì mới?" if vi else "New month, new plans?")

    # Lead with a holiday once, then mix in time and calendar lines among the
    # everyday prompts. A short holiday list must never trap the user in a loop.
    excluded = set(recent)
    excluded.add(previous)
    if special and not excluded.intersection(special):
        return choice(special)
    everyday = [pair[vi] for pair in _EVERYDAY] + [get_text("home_heading", lang)]
    weighted = special * 4 + context * 6 + everyday
    return choice([line for line in weighted if line not in excluded])


def next_greeting(lang: str, previous: str) -> str:
    """Remember only displayed headings, never prompts or conversation data."""
    folder = Path(os.getenv("APPDATA", str(Path.home()))) / "GD Assistant"
    settings = QSettings(str(folder / "greetings.ini"), QSettings.IniFormat)
    key = "recent/vi" if lang == "vi" else "recent/en"
    recent = (settings.value(key, "", type=str) or "").splitlines()[-80:]
    line = home_greeting(lang, previous, recent=recent)
    settings.setValue(key, "\n".join(recent[-79:] + [line]))
    return line
