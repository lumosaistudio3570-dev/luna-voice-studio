/* LUNA · English UI. Từ điển VI→EN + quy tắc cho chuỗi động. Tiếng Việt là gốc; khi về VI thì khôi phục nguyên bản. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};

  const D = {
    /* ---- Khung ứng dụng ---- */
    "LÀM VIỆC": "WORKSPACE", "HỆ THỐNG": "SYSTEM", "Tổng quan": "Overview", "Kho giọng": "Voice Library", "Tạo audio": "Create audio",
    "Hàng đợi": "Queue", "Thành phẩm": "Outputs", "Cài đặt": "Settings", "Dữ liệu": "Data", "Cộng đồng & Giới thiệu": "Community & About",
    "Thông báo": "Notifications", "Thu nhỏ": "Minimize", "Phóng to": "Maximize", "Đóng": "Close", "Đóng LUNA": "Close LUNA", "Giao diện": "Interface",
    "Ngôn ngữ": "Language", "Đơn giản": "Simple", "Nâng cao": "Advanced", "Điều hướng chính": "Main navigation", "Trạng thái hệ thống": "System status",
    "Tổng quan · Alt+1": "Overview · Alt+1", "Tạo audio · Alt+2": "Create audio · Alt+2", "Voice Store · Kho giọng": "Voice Store · Voice Library",
    "Không gian làm việc": "Workspace", "Workspace mới": "New workspace", "Workspace của bạn": "Your workspace", "Chưa có Workspace": "No workspace",
    "Chưa tạo Workspace": "No workspace yet", "Workspace đang khởi tạo": "Workspace is starting", "Engine & Model": "Engine & Model",
    "Giọng đọc & audio": "Voice & audio", "Kiểm tra hệ thống": "System check", "Quản lý dữ liệu": "Data manager", "Phiên hiện tại": "Current session",
    "Đang chuẩn bị giao diện…": "Preparing the interface…", "Đang tải dữ liệu…": "Loading data…", "Mọi thứ đã sẵn sàng.": "Everything is ready.",
    "LUNA Desktop Runtime đang hoạt động bình thường.": "LUNA Desktop Runtime is running normally.", "Desktop Experience đã sẵn sàng": "Desktop Experience is ready",
    "LUNA đã phục hồi sau phiên đóng chưa hoàn tất.": "LUNA recovered from an unfinished session.", "Chưa có hoạt động.": "No activity yet.",
    "LUNA phát hiện lần chạy trước chưa shutdown sạch; persistent jobs được phục hồi theo checkpoint.": "LUNA detected the last run did not shut down cleanly; persistent jobs were restored from checkpoints.",
    "Không kết nối được Native Bridge.": "Could not connect to the Native Bridge.", "Không thể kết nối LUNA Core.": "Could not connect to LUNA Core.",
    "Chưa kết nối được Core. Hãy thử làm mới.": "Could not reach Core. Try refreshing.", "Một số dữ liệu chưa khả dụng.": "Some data is not available yet.",

    /* ---- Chào mừng / Workspace ---- */
    "Tạo Workspace đầu tiên": "Create your first workspace", "Workspace là thư mục LUNA lưu toàn bộ audio và dự án giọng đọc của bạn.": "A workspace is the folder where LUNA keeps all your audio and voice projects.",
    "Quy trình LUNA": "LUNA workflow", "Dán văn bản": "Paste text", "Chọn giọng": "Choose voice", "Tên Workspace": "Workspace name", "Vị trí lưu dữ liệu": "Data location",
    "Mặc định: thư mục Documents": "Default: Documents folder", "Chọn thư mục": "Choose folder", "Dữ liệu người dùng tách khỏi chương trình.": "User data is kept separate from the program.",
    "Bạn có thể dùng vị trí mặc định hoặc chọn thư mục riêng.": "Use the default location or choose your own folder.", "Hủy": "Cancel", "Tạo Workspace & bắt đầu": "Create workspace & start",
    "Tạo Workspace mới": "Create new workspace", "Hãy nhập tên Workspace.": "Enter a workspace name.", "Tên Workspace không được để trống.": "Workspace name cannot be empty.",
    "Không tạo được Workspace.": "Could not create the workspace.", "Đang tạo cấu trúc Workspace an toàn...": "Creating a safe workspace structure...",
    "Cần tạo Workspace đầu tiên": "Create your first workspace", "Chưa có Workspace. Nhấn “Tạo mới” để bắt đầu.": "No workspace yet. Click “Create new” to start.",
    "Chào mừng bạn đến với LUNA!": "Welcome to LUNA!", "Chúc bạn một ngày tràn đầy cảm hứng và sáng tạo.": "Have an inspired, creative day.",
    "LUNA giúp biến văn bản thành giọng nói tự nhiên, nhanh và dễ dùng.": "LUNA turns text into natural speech, fast and easy.", "Màn hình chào": "Welcome screen",
    "Để lần sau": "Maybe later", "Tiếp tục": "Continue", "+ Tạo mới": "+ Create new", "Tạo mới": "Create new", "Đổi tên": "Rename", "Đổi thư mục": "Change folder",

    /* ---- Trang chủ ---- */
    "Biến văn bản thành": "Turn text into", "giọng nói": "speech", "sống động": "that feels alive", "Biến kịch bản thành": "Turn scripts into", "giọng đọc tự nhiên.": "natural narration.",
    "Một giọng đọc hoặc cả câu chuyện nhiều nhân vật. Chọn giọng, dán văn bản, nhận audio trong vài giây.": "One narrator or a whole multi-character story. Pick a voice, paste text, get audio in seconds.",
    "Tạo audio ngay": "Create audio now", "Khám phá kho giọng": "Explore the voice library", "GIỌNG CỦA BẠN": "YOUR VOICES", "Giọng của bạn": "Your voices", "Xem tất cả →": "View all →",
    "Giọng trước": "Previous voice", "Giọng tiếp theo": "Next voice", "Thao tác nhanh": "Quick actions", "Tác vụ gần đây": "Recent tasks", "Dự án gần đây": "Recent projects",
    "Chưa có dự án gần đây.": "No recent projects.", "Chưa có tác vụ gần đây.": "No recent tasks.", "Đã cập nhật · tối đa 8 tác vụ gần đây": "Updated · up to 8 recent tasks",
    "01 · TẠO AUDIO": "01 · CREATE AUDIO", "02 · KHO GIỌNG": "02 · VOICE LIBRARY", "03 · Kho giọng": "03 · Voice Library", "Chuyển văn bản thành audio": "Turn text into audio",
    "Chọn, tải và nhân bản giọng": "Choose, download and clone voices", "Tìm, nghe thử và tải giọng.": "Find, preview and download voices.", "Không gian sản xuất giọng nói.": "Your voice production space.",
    "Giọng đã tải": "Downloaded voices", "Đang xử lý (gần đây)": "In progress (recent)", "Hoàn thành (gần đây)": "Completed (recent)", "Dung lượng": "Storage",
    "Tìm một giọng khiến câu chuyện": "Find a voice that gives your story", "có linh hồn.": "a soul.", "Chưa có giọng đã tải": "No downloaded voices yet", "Mở Kho giọng →": "Open Voice Library →",

    /* ---- Tạo audio (Studio) ---- */
    "Một giọng": "Single voice", "Nhiều người": "Multi-speaker", "Đa ngôn ngữ": "Multilingual", "Clone giọng": "Voice clone", "Tạo hàng loạt": "Batch create", "Thư mục lưu": "Save folder",
    "Sáng / Tối": "Light / Dark", "Chọn file": "Choose file", "Dán hoặc kéo thả văn bản vào đây…": "Paste or drop your text here…", "Thử câu mẫu": "Try a sample", "Mở file": "Open file",
    "Xóa": "Clear", "Lịch sử": "History", "Làm mới": "Refresh", "Mở thư mục": "Open folder", "Nghe": "Play", "Thư mục": "Folder", "Đang đọc danh sách audio.": "Reading the audio list.",
    "Chưa có audio đã lưu bằng phiên bản này.": "No audio saved with this version yet.", "Chưa có audio": "No audio yet", "Chưa chọn giọng": "No voice selected", "Bấm để chọn": "Click to choose",
    "Tìm giọng…": "Search voices…", "Tìm giọng đã sẵn sàng": "Search ready voices", "Tìm giọng đã sẵn sàng…": "Search ready voices…", "Không thấy giọng phù hợp": "No matching voice",
    "Phong cách đọc": "Reading style", "Đang tạo…": "Generating…", "Đang tạo audio…": "Generating audio…", "Tạo tiếp phần còn thiếu": "Resume missing parts",
    "Chưa sẵn sàng để tạo audio.": "Not ready to create audio yet.", "Sẵn sàng tạo audio.": "Ready to create audio.", "Nhập văn bản hoặc chọn file trước.": "Enter text or choose a file first.",
    "Hãy nhập văn bản hoặc chọn file trước.": "Enter text or choose a file first.", "Chọn giọng đọc trước.": "Choose a voice first.", "Giọng không khả dụng.": "This voice is unavailable.",
    "Giọng chưa tải hoặc chưa đạt kiểm định. Hãy vào Kho giọng để kiểm định.": "This voice is not downloaded or verified yet. Verify it in the Voice Library.",
    "Tạo audio thất bại. Xem lỗi và đoạn bị lỗi bên dưới. Có thể thử lại sau khi khắc phục.": "Audio creation failed. See the error and failed segment below. You can retry after fixing it.",
    "Tạo audio thất bại.": "Audio creation failed.", "Không tạo được audio.": "Could not create audio.", "Không tạo tiếp được.": "Could not resume.",
    "Đang kết nối lại tiến trình… máy đang bận tạo giọng": "Reconnecting to the task… your PC is busy generating speech",
    "Tiến trình vẫn chạy nền. Xem Hàng đợi để theo dõi.": "The task is still running in the background. Check the Queue to follow it.",
    "Hãy thả file TXT, SRT, VTT hoặc MD.": "Drop a TXT, SRT, VTT or MD file.", "File lớn hơn 8 MB.": "File is larger than 8 MB.", "Nhiều file: dùng nút Tạo hàng loạt ở góc trên.": "Multiple files: use Batch create at the top.",
    "Thay văn bản hiện tại bằng câu mẫu?": "Replace the current text with the sample?", "Thay văn bản hiện tại bằng ví dụ?": "Replace the current text with the example?",
    "Không chọn được giọng này.": "Could not select this voice.", "Văn bản đã dán": "Pasted text", "Vừa tạo": "Just created", "Mở audio": "Open audio", "Mở file audio": "Open audio file",
    "Mở thư mục audio": "Open audio folder", "Thư mục lưu audio": "Audio save folder", "Đang đọc vị trí lưu…": "Reading save location…", "Đã lưu audio": "Audio saved",
    "Audio từ phiên trước": "Audio from a previous session", "Giọng đã tạo": "Generated voice", "Thư mục lưu trước": "Previous save folder", "Trang trước": "Previous page", "Trang sau": "Next page",
    "Không phát được audio. Hãy mở thư mục để kiểm tra.": "Could not play the audio. Open the folder to check.", "Không phát được trong ứng dụng. Dùng Mở file.": "Cannot play in the app. Use Open file.",
    "Trình phát không đọc được audio. Dùng nút Mở file để phát bằng ứng dụng hệ thống.": "The player cannot read this audio. Use Open file to play it in your system app.",
    "Không tìm thấy audio hợp lệ.": "No valid audio found.", "Không mở được audio.": "Could not open the audio.", "Không đọc được audio.": "Could not read the audio.",
    "SẴN SÀNG": "READY", "Sẵn sàng": "Ready", "Sẵn sàng.": "Ready.", "ĐANG CHỜ": "QUEUED", "Đang chờ": "Queued", "ĐANG TẠO": "GENERATING", "ĐANG GHÉP": "MERGING", "HOÀN THÀNH": "COMPLETED",
    "Hoàn thành": "Completed", "LỖI": "ERROR", "Lỗi": "Error", "Có lỗi": "Error", "LỖI AUDIO": "AUDIO ERROR", "THẤT BẠI": "FAILED", "ĐÃ HỦY": "CANCELLED", "Đã hủy": "Cancelled", "ĐANG HỦY...": "CANCELLING...",
    "CHƯA CHỌN": "NOT SELECTED", "ĐÃ CHỌN": "SELECTED", "CHƯA HOÀN TẤT": "INCOMPLETE", "AUDIO PHIÊN TRƯỚC": "PREVIOUS SESSION AUDIO", "Tạm dừng": "Pause", "Thử lại": "Retry", "Đang xử lý": "Processing",
    "Đang xử lý...": "Processing...", "Đang xử lý…": "Processing…", "Đang chuẩn bị...": "Preparing...", "Đang chuẩn bị…": "Preparing…", "LUNA đang chuẩn bị…": "LUNA is preparing…",
    "Đang kiểm tra...": "Checking...", "Đang kiểm tra": "Checking", "Đang cập nhật…": "Updating…", "Đang tải…": "Loading…", "Đang lưu...": "Saving...", "Đã lưu.": "Saved.", "Đã lưu": "Saved",
    "Đã hoàn tất.": "Done.", "Hoàn tất ✓": "Done ✓", "Đã lưu tự động": "Saved automatically", "Đang hoạt động ✓": "Running ✓", "Không có tác vụ": "No tasks", "Tác vụ": "Task",
    "1 · CHỌN NỘI DUNG": "1 · CHOOSE CONTENT", "2 · CHỌN GIỌNG": "2 · CHOOSE VOICE", "3 · TẠO VOICE": "3 · CREATE VOICE", "Nội dung": "Content", "Giọng": "Voice",
    "Dán nội dung cần đọc": "Paste the content to read", "Dán văn bản hoặc chọn file từ máy tính.": "Paste text or choose a file from your computer.", "Văn bản cần đọc": "Text to read",
    "Chọn file kịch bản": "Choose a script file", "Chưa chọn file": "No file selected", "Chọn nhiều tệp & tạo": "Choose files & create", "Tạo audio hàng loạt": "Batch audio",
    "Mỗi tệp một audio · dùng giọng và thông số đã chọn": "One audio per file · uses the selected voice and settings", "Tối đa 100 tệp · TXT, SRT, VTT, MD": "Up to 100 files · TXT, SRT, VTT, MD",
    "Chưa có lô audio.": "No batch yet.", "Tạo audio hoàn chỉnh": "Create full audio", "Tạo giọng đọc": "Create narration", "GIỌNG ĐÃ CHỌN": "SELECTED VOICE", "Kịch bản": "Script",
    "Chọn nội dung, giọng và phong cách. Studio Mode tự xử lý nhịp, khoảng nghỉ và độ rõ.": "Choose content, voice and style. Studio Mode handles pacing, pauses and clarity.",
    "Hủy các tác vụ chưa hoàn thành? Audio đã xuất được giữ nguyên.": "Cancel unfinished tasks? Exported audio is kept.", "Hãy chờ tác vụ hiện tại hoàn tất.": "Please wait for the current task to finish.",
    "Tạo lại đoạn này và ghép thành file audio mới? Các đoạn không đổi sẽ được dùng lại nếu còn hợp lệ.": "Regenerate this segment and merge into a new audio file? Unchanged segments are reused when still valid.",

    /* ---- Tùy chỉnh đọc ---- */
    "Tùy chỉnh cách đọc": "Reading options", "Tùy chỉnh giọng": "Voice options", "Tốc độ đọc": "Reading speed", "Độ lớn giọng": "Voice volume", "Độ rõ": "Clarity", "Cường độ": "Intensity",
    "Nghỉ câu (ms)": "Sentence pause (ms)", "Nghỉ đoạn (ms)": "Paragraph pause (ms)", "Nghỉ cuối câu": "Pause after sentence", "Nghỉ xuống đoạn": "Pause after paragraph", "Khoảng nghỉ sau dòng": "Pause after line",
    "Cân âm lượng": "Normalize volume", "Cân bằng âm lượng từng đoạn": "Normalize volume per segment", "Hoàn thiện âm thanh": "Audio finishing", "Giữ nguyên": "Keep as is", "Giữ xử lý hiện tại": "Keep current processing",
    "Thuyết minh": "Narration", "Thuyết minh · âm lượng rõ hơn": "Narration · clearer volume", "Tự đọc dấu câu": "Auto punctuation pacing", "Chuẩn hóa ký hiệu Việt / Trung": "Normalize Vietnamese / Chinese symbols",
    "Từ điển phát âm (mỗi dòng: từ=cách đọc)": "Pronunciation dictionary (one per line: word=reading)", "Xử lý giọng": "Voice processing", "Chất lượng & phát âm": "Quality & pronunciation",
    "Cảm xúc nâng cao": "Advanced emotion", "Cảm xúc / phong cách": "Emotion / style", "Sắc thái": "Tone", "Phong cách": "Style", "Chuẩn": "Standard", "Rõ": "Clear", "Rõ chữ": "Crisp", "Rất rõ": "Very clear",
    "Mềm": "Soft", "Thấp": "Low", "Dịu": "Gentle", "Tự nhiên": "Natural", "tự nhiên": "natural", "Kể chuyện": "Storytelling", "Tin tức": "News", "Điện ảnh": "Cinematic", "Tài liệu": "Documentary",
    "Bí ẩn": "Mystery", "Kinh dị": "Horror", "Cảm xúc": "Emotional", "Năng lượng": "Energetic", "Trẻ trung": "Youthful", "Bình tĩnh": "Calm", "Trầm ấm": "Warm & deep", "Dịu ngọt": "Sweet",
    "Căng thẳng": "Tense", "Buồn / cảm xúc": "Sad / emotional", "Thì thầm": "Whisper", "Mạnh mẽ": "Powerful", "Ấm áp": "Warm", "Dễ thương": "Cute", "dễ thương": "cute", "Ngọt": "Sweet",
    "Review phim": "Movie review", "Tóm tắt phim": "Movie recap", "Nhanh": "Fast", "Nhanh gọn": "Snappy", "Hành động": "Action", "hội thoại": "dialogue", "hoạt bát": "lively", "mạnh": "strong", "sáng": "bright", "Sáng": "Bright", "ấm": "warm", "Trầm": "Deep",
    "Đã lưu ✓": "Saved ✓", "Mặc định": "Default", "Tạo cấu hình": "Create preset", "Tên / Nhãn": "Name / label",

    /* ---- Nhiều người / Đa ngôn ngữ ---- */
    "CHẾ ĐỘ LỒNG TIẾNG": "VOICEOVER MODE", "Chọn cách đọc kịch bản": "Choose how to read the script", "NHIỀU NHÂN VẬT": "MULTI-CHARACTER", "Nhiều người đọc": "Multiple speakers",
    "Nhập nội dung và nhận diện người đọc": "Enter content and detect speakers", "Viết mỗi lời thoại theo mẫu": "Write each line in this format", "Nhận diện nhân vật": "Detect characters",
    "Nhận diện hoặc thêm nhân vật.": "Detect or add characters.", "Nhập văn bản và bấm Tự nhận diện nhân vật.": "Enter text and click Auto-detect characters.", "Hãy nhận diện nhân vật ở bước 1.": "Detect characters in step 1.",
    "Chọn giọng cho từng người": "Choose a voice for each speaker", "Kiểm tra lời thoại": "Review lines", "Kiểm tra từng đoạn thoại": "Review each line", "Phân vai và tạo audio": "Assign roles and create audio",
    "Chưa có nhân vật": "No characters yet", "Chưa có lời thoại. Hãy nhập văn bản và phân vai.": "No lines yet. Enter text and assign roles.", "Chưa phân vai. Không cần Internet.": "Roles not assigned yet. No Internet needed.",
    "Chưa kiểm tra văn bản": "Text not checked yet", "Nhân vật": "Character", "nhân vật": "characters", "Tên nhân vật": "Character name", "Người dẫn chuyện": "Narrator", "người dẫn chuyện": "narrator", "dẫn chuyện": "narration", "lời dẫn": "narration",
    "Thêm người đọc": "Add speaker", "Xóa cuối": "Remove last", "Xóa Speaker": "Remove speaker", "Gán đoạn đã chọn": "Assign selected lines", "Gán nhiều đoạn cùng lúc": "Assign several lines at once",
    "Gán người nói cho các đoạn đã chọn": "Assign a speaker to the selected lines", "Tự chọn người nói": "Pick speaker manually", "Đến đoạn thiếu giọng": "Go to line missing a voice",
    "Dùng giọng đã chọn cho đoạn còn thiếu": "Use the selected voice for missing lines", "Tiếp tục / tạo lại đoạn thiếu": "Continue / regenerate missing lines", "Gán giọng đang chọn": "Assign selected voice", "Đổi giọng": "Change voice",
    "Chọn đoạn · Shift+Click chọn nhiều · Ctrl+Z hoàn tác phân vai": "Select a line · Shift+Click for many · Ctrl+Z to undo", "Dùng văn bản mẫu": "Use sample text", "Kiểm tra": "Check", "Kiểm tra dòng": "Check lines",
    "Văn bản đã thay đổi. Hãy phân vai lại.": "Text changed. Assign roles again.", "Tên nhân vật phải khác nhau.": "Character names must be different.", "Tối đa 20 Speaker trong một phiên.": "Up to 20 speakers per session.",
    "Hãy chọn giọng cho người đọc trước.": "Choose a voice for the speaker first.", "Hãy chọn giọng cho tất cả ngôn ngữ.": "Choose a voice for every language.", "Giọng chưa sẵn sàng.": "Voice is not ready.",
    "Đã lưu audio nhiều nhân vật.": "Multi-character audio saved.", "Đã bắt đầu tạo Multi-Voice.": "Multi-voice generation started.", "Không phân vai được.": "Could not assign roles.", "Không phân tích được nhân vật.": "Could not analyze characters.",
    "LUNA đang nhận diện…": "LUNA is detecting…", "Đang tách Narrator, hội thoại và nhân vật...": "Separating narrator, dialogue and characters...", "ĐANG PHÂN TÍCH": "ANALYZING",
    "Studio đa ngôn ngữ": "Multilingual studio", "Đa ngôn ngữ theo dòng": "Multilingual by line", "TẠO AUDIO ĐA NGÔN NGỮ": "CREATE MULTILINGUAL AUDIO", "Số Speaker / ngôn ngữ": "Speakers / languages",
    "2, 3, 4… ngôn ngữ · mỗi dòng một giọng": "2, 3, 4… languages · one voice per line", "Dán/ chọn văn bản đã sắp đúng thứ tự các ngôn ngữ.": "Paste or choose text arranged in language order.",
    "Đã tạo audio đa ngôn ngữ bằng Studio Voice.": "Multilingual audio created with Studio Voice.", "Không tạo được audio đa ngôn ngữ.": "Could not create multilingual audio.", "DÒNG HỢP LỆ": "VALID LINES", "THIẾU DÒNG": "MISSING LINES",
    "Thêm": "Add", "Làm mới giọng": "Refresh voices", "Muốn thêm giọng, tải và kiểm định tại Kho giọng rồi bấm Làm mới.": "To add voices, download and verify them in the Voice Library, then click Refresh.",

    /* ---- Kho giọng ---- */
    "Tất cả giọng": "All voices", "Đã tải": "Downloaded", "Yêu thích": "Favorites", "Gần đây": "Recent", "GẦN ĐÂY": "RECENT", "Giọng clone": "Cloned voices", "Nữ dễ thương · gợi ý": "Cute female · suggested",
    "Ứng viên theo metadata, nghe thử để chọn": "Candidates from metadata; preview to choose", "Ứng viên theo metadata; nghe thử để chọn": "Candidates from metadata; preview to choose", "Ứng viên": "Candidate",
    "Sắp xếp": "Sort", "Đề xuất thông minh": "Smart recommendation", "Sẵn sàng trước": "Ready first", "Tên A–Z": "Name A–Z", "Dung lượng thấp trước": "Smallest first", "Dung lượng cao trước": "Largest first",
    "Dùng nhiều": "Most used", "Dùng gần đây": "Recently used", "Cập nhật MB": "Update sizes", "Cập nhật MB bộ mới": "Update sizes for new set", "Xóa bộ lọc": "Clear filters", "Lọc kho giọng": "Filter the library",
    "Tìm giọng": "Find a voice", "Chọn giọng phù hợp": "Choose the right voice", "Đồng bộ": "Sync", "Chọn giọng nổi bật": "Featured voices", "Nổi bật": "Featured", "Nghe thử": "Preview", "nghe thử": "preview",
    "Nghe thử giọng": "Preview voice", "Dùng giọng": "Use voice", "Bỏ khỏi Yêu thích": "Remove from Favorites", "Thêm vào Yêu thích": "Add to Favorites", "Đã yêu thích": "Favorited",
    "Tải & kiểm định": "Download & verify", "Tải hoặc kiểm định": "Download or verify", "Kiểm định giọng": "Verify voice", "Kiểm định lại": "Verify again", "Thử kiểm định lại": "Try verifying again", "KIỂM ĐỊNH LẠI": "VERIFY AGAIN",
    "CẦN KIỂM ĐỊNH": "NEEDS VERIFYING", "CÓ NGUỒN TẢI": "DOWNLOADABLE", "CHƯA KHẢ DỤNG": "UNAVAILABLE", "Chưa khả dụng": "Unavailable", "Chưa hỗ trợ": "Not supported", "GIỌNG CỦA TÔI": "MY VOICE", "Giọng của tôi": "My voices",
    "ĐỀ XUẤT": "RECOMMENDED", "Đề xuất": "Recommended", "Mới": "New", "Vừa cập nhật": "Just updated", "MODEL DÙNG CHUNG": "SHARED MODEL", "PRESET SDK THẬT": "REAL SDK PRESET", "ĐANG SỬ DỤNG": "IN USE", "Đang dùng": "In use",
    "Xóa giọng": "Delete voice", "Xóa giọng clone": "Delete cloned voice", "Chọn giọng để nghe thử hoặc tải về.": "Select a voice to preview or download.", "Nghe thử và chọn giọng phù hợp.": "Preview and choose the right voice.",
    "Đoạn văn để nghe thử": "Preview text", "Tên giọng": "Voice name", "Tên giọng mới": "New voice name", "Giới tính": "Gender", "Accent / quốc gia": "Accent / country", "Engine / nguồn giọng": "Engine / voice source",
    "Nguồn giọng (nâng cao)": "Voice source (advanced)", "Trạng thái": "Status", "Dung lượng model": "Model size", "Hạng chất lượng có sẵn": "Available quality grade", "Tất cả": "All", "Tất cả bộ giọng": "All voice sets",
    "Bộ giọng khả dụng": "Available voice sets", "Sẵn sàng hoặc có thể tải": "Ready or downloadable", "Đã đạt kiểm định": "Verified", "Dưới 50 MB": "Under 50 MB", "Từ 1 GB": "1 GB or more", "Kho chưa tải": "Not downloaded",
    "Mọi ngôn ngữ": "All languages", "Mọi locale": "All locales", "Mọi quốc gia": "All countries", "Mọi gender": "All genders", "Mọi style": "All styles", "Tất cả ngôn ngữ": "All languages",
    "Đạt kiểm định kỹ thuật": "Technically verified", "Đạt kiểm định WAV": "WAV verified", "Có nguồn tải": "Downloadable", "chưa kiểm định": "not verified", "Chưa kiểm định": "Not verified", "Cần kiểm định": "Needs verifying",
    "Đã có model": "Model present", "cần kiểm định": "needs verifying", "dùng chung": "shared", "chưa rõ tải thêm": "extra download unknown", "Dung lượng model chưa xác định": "Model size unknown", "Dung lượng chưa xác định": "Size unknown",
    "không rõ": "unknown", "Chưa xác định": "Unknown", "nữ": "female", "Nữ": "Female", "nam": "male", "Trẻ em": "Child", "Thiếu niên": "Teen", "Trưởng thành": "Adult", "Lão niên": "Senior",
    "Miền Bắc": "Northern", "Miền Trung": "Central", "Miền Nam": "Southern", "Việt Nam": "Vietnam", "Quốc tế": "International", "US Trầm ấm": "US warm & deep", "US · Trầm ấm": "US · Warm & deep",
    "Nữ dịu": "Gentle female", "Nữ hoạt bát": "Lively female", "Nữ kể chuyện": "Storytelling female", "Nữ mềm": "Soft female", "Nữ ngọt": "Sweet female", "Nữ nhẹ": "Light female", "Nữ nhẹ nhàng": "Gentle female",
    "Nữ sáng": "Bright female", "Nữ trẻ": "Young female", "Nữ trong": "Clear female", "Nữ tự nhiên": "Natural female", "Nam ấm": "Warm male", "Nam kể chuyện": "Storytelling male", "Nam rõ": "Clear male",
    "Nam trầm": "Deep male", "Nam trẻ": "Young male", "Nam trưởng thành": "Mature male", "Nam tự nhiên": "Natural male", "NỮ DỊU NGỌT · GỢI Ý": "SWEET FEMALE · SUGGESTED", "Nữ dễ thương · ứng viên nghe thử": "Cute female · preview candidates",
    "♥ là giọng bạn lưu để dùng lại nhanh. ★ là giọng LUNA đề xuất.": "♥ marks voices you saved for quick reuse. ★ marks voices LUNA recommends.",
    "Thử từ khóa khác hoặc bấm Xóa bộ lọc. Chỉ hiện giọng có đường cài đặt phù hợp.": "Try another keyword or click Clear filters. Only voices with a supported install path are shown.",
    "Ví dụ: Trung Quốc, nữ Việt Nam, trầm ấm…": "e.g. Chinese, Vietnamese female, warm & deep…", "Chưa gồm runtime, dữ liệu phụ và chi phí truyền lại; số liệu catalog có thể thay đổi.": "Excludes runtime, extra data and re-transfer; catalog figures may change.",
    "Chọn bộ giọng phù hợp. Model dùng chung, chỉ tải một lần.": "Choose a voice set. The shared model is downloaded only once.", "Bộ VieNeu cũ": "Legacy VieNeu set", "Thêm Nano nhẹ 24 kHz": "Add light Nano 24 kHz", "Thêm Turbo 48 kHz": "Add Turbo 48 kHz",
    "Đồng bộ giọng cũ": "Sync legacy voices", "Kiểm định giọng cũ": "Verify legacy voices", "Kiểm tra & xem giọng": "Check & view voices", "Kiểm tra dung lượng": "Check sizes", "Đang kiểm tra kho model dùng chung...": "Checking the shared model store...",
    "Giọng đã sẵn sàng.": "Voice is ready.", "Giọng đã đạt kiểm định kỹ thuật và vào Thư viện.": "Voice passed technical verification and was added to the library.", "Giọng chưa đạt kiểm định.": "Voice did not pass verification.",
    "Giọng này chưa tải xong. Hãy chọn trong mục Đã tải.": "This voice is not fully downloaded. Choose one from Downloaded.", "Giọng này cần tải trong Kho giọng trước khi nghe thử.": "Download this voice in the Voice Library before previewing.",
    "Giọng này hiện không có gói tải portable.": "This voice has no portable download package right now.", "Hãy chọn một giọng đã tải trước.": "Choose a downloaded voice first.", "Hãy chọn giọng trong Kho giọng.": "Choose a voice in the Voice Library.",
    "Hãy chờ tác vụ tải giọng hiện tại hoàn tất.": "Wait for the current voice download to finish.", "Không tải được giọng.": "Could not download the voice.", "Tải giọng thất bại.": "Voice download failed.", "Đang tải giọng…": "Downloading voice…",
    "Không xóa được giọng.": "Could not delete the voice.", "Đã xóa dữ liệu giọng khỏi máy.": "Voice data removed from this PC.", "Đã xóa giọng clone.": "Cloned voice deleted.", "Không lưu được Yêu thích.": "Could not save the favorite.",
    "Không đọc được danh mục giọng.": "Could not read the voice catalog.", "Không đọc được thư viện giọng.": "Could not read the voice library.", "Không đồng bộ được catalog.": "Could not sync the catalog.", "Nguồn giọng chưa khả dụng.": "Voice source is unavailable.",
    "Không tạo được bản nghe thử.": "Could not create the preview.", "Preview thất bại.": "Preview failed.", "Đang tạo đoạn nghe thử…": "Creating preview…", "Nhập một đoạn ngắn để nghe Preview.": "Enter a short text to preview.",
    "Tiếng Việt": "Vietnamese", "Tiếng Anh": "English", "Tiếng Trung": "Chinese", "Tiếng Trung phổ thông": "Mandarin Chinese", "Tiếng Nhật": "Japanese", "Tiếng Hàn": "Korean", "Tiếng Pháp": "French", "Tiếng Đức": "German",
    "Tiếng Nga": "Russian", "Tiếng Tây Ban Nha": "Spanish", "Tiếng Bồ Đào Nha": "Portuguese", "Tiếng Italy": "Italian", "Tiếng Ba Lan": "Polish", "Tiếng Catalan": "Catalan", "Tiếng Đan Mạch": "Danish",
    "Tiếng Georgia": "Georgian", "Tiếng Hà Lan": "Dutch", "Tiếng Hungary": "Hungarian", "Tiếng Hy Lạp": "Greek", "Tiếng Iceland": "Icelandic", "Tiếng Kazakh": "Kazakh", "Tiếng Luxembourg": "Luxembourgish",
    "Tiếng Na Uy": "Norwegian", "Tiếng Nepal": "Nepali", "Tiếng Phần Lan": "Finnish", "Tiếng Romania": "Romanian", "Tiếng Séc": "Czech", "Tiếng Serbia": "Serbian", "Tiếng Slovak": "Slovak", "Tiếng Swahili": "Swahili",
    "Tiếng Thổ Nhĩ Kỳ": "Turkish", "Tiếng Thụy Điển": "Swedish", "Tiếng Ukraina": "Ukrainian", "Tiếng Thái": "Thai", "Tiếng Indonesia": "Indonesian", "Tiếng Hindi": "Hindi", "Tiếng Ả Rập": "Arabic",

    /* ---- Kho giọng Online ---- */
    "Kho giọng từ Internet": "Voices from the Internet", "Tìm Online": "Search online", "Tất cả Internet": "All Internet", "Nguồn công khai": "Public source", "Nguồn giọng công khai.": "Public voice sources.",
    "Nguồn đã tìm": "Sources searched", "Xem thêm nguồn": "More sources", "Các giọng tìm thấy": "Voices found", "Mở Online Market để bắt đầu.": "Open the Online Market to start.", "Đang tìm nguồn giọng công khai…": "Searching public voice sources…",
    "Đang tìm thêm giọng…": "Finding more voices…", "Tìm Online thất bại.": "Online search failed.", "Không đọc được nguồn Online.": "Could not read online sources.", "Nguồn chưa có giọng tương thích.": "This source has no compatible voice.",
    "Nguồn chưa hợp lệ": "Invalid source", "Không kiểm tra được nguồn.": "Could not check the source.", "Chưa tìm thấy kết quả trong trang này. Hãy đổi danh mục hoặc từ khóa.": "No results on this page. Try another category or keyword.",
    "Tìm: nữ Việt Nam dịu ngọt, nam Mỹ trầm ấm… hoặc dán link GitHub/Hugging Face": "Search: sweet Vietnamese female, deep US male… or paste a GitHub/Hugging Face link",
    "Cài vào LUNA": "Install into LUNA", "Có thể cài": "Installable", "Đang tự cài": "Installing", "Đang tự cài…": "Installing…", "Đang cài cùng tác vụ": "Installing in the same task", "Đã cài": "Installed",
    "Đã cài & kiểm định": "Installed & verified", "Đã kiểm định": "Verified", "Đã có trong thư viện": "Already in library", "Đã cập nhật": "Updated", "Cập nhật": "Update", "Kiểm tra lại": "Check again", "Cần kiểm tra": "Needs checking",
    "Engine này chưa có adapter tự cài an toàn.": "This engine has no safe auto-install adapter yet.", "Không bắt đầu cài được.": "Could not start the install.", "Không cập nhật được.": "Could not update.",
    "Mới trên Hugging Face": "New on Hugging Face", "Model vừa đăng hoặc vừa được tác giả cập nhật mà LUNA có thể cài.": "Models just published or updated by their authors that LUNA can install.", "Quét ngay": "Scan now",
    "Đang quét model mới trên Hugging Face…": "Scanning Hugging Face for new models…", "Đang kiểm tra bản cập nhật cho giọng đã cài…": "Checking updates for installed voices…", "chưa quét": "not scanned", "Chưa quét": "Not scanned",
    "Tác giả đã sửa model. Cập nhật sẽ tải bản mới và kiểm tra lại bằng WAV thật.": "The author changed the model. Updating downloads the new version and re-checks it with a real WAV.",
    "LUNA sẽ tải lại model và kiểm tra bằng WAV thật.": "LUNA will re-download the model and check it with a real WAV.", "nguồn đang giới hạn, sẽ thử lại": "source is rate-limited, will retry",

    /* ---- Clone ---- */
    "Clone giọng · BETA": "Voice clone · BETA", "VOICE CLONE HQ · GIỌNG CỦA TÔI": "VOICE CLONE HQ · MY VOICES", "Mẫu giọng → nghe thử → đồng ý mới lưu": "Sample → preview → save only when you agree",
    "BETA · Có thể sử dụng": "BETA · Usable", "Thêm file giọng mẫu": "Add a voice sample", "Thêm giọng của bạn": "Add your voice", "Một người nói, ít tiếng ồn · WAV, MP3, M4A, FLAC": "One speaker, low noise · WAV, MP3, M4A, FLAC",
    "Mẫu WAV 3–8 giây, có quyền sử dụng.": "A 3–8 second WAV sample you have the right to use.", "Chọn file âm thanh": "Choose audio file", "Chọn file WAV": "Choose WAV file", "ĐANG KIỂM TRA": "CHECKING", "Chất lượng mẫu": "Sample quality",
    "CHƯA CÓ MẪU": "NO SAMPLE", "MẪU SẴN SÀNG": "SAMPLE READY", "MẪU GỐC": "ORIGINAL SAMPLE", "GIỌNG CLONE THỬ": "CLONE PREVIEW", "Đặt tên và xác nhận quyền sử dụng": "Name it and confirm usage rights",
    "Ví dụ: Giọng kể của tôi": "e.g. My storytelling voice", "Tiếng Việt · HQ": "Vietnamese · HQ", "Cách Clone": "Clone mode", "Tự động · LUNA tự chọn": "Auto · LUNA decides", "Clone nhanh · nhẹ máy": "Fast clone · light on your PC",
    "Chất lượng cao · ưu tiên độ giống": "High quality · best similarity", "Mạnh nhất · Qwen3-TTS 1.7B (tải riêng)": "Strongest · Qwen3-TTS 1.7B (separate download)", "Tự động": "Auto", "Clone nhanh": "Fast clone",
    "Chất lượng cao": "High quality", "Mạnh nhất": "Strongest", "Clone Mạnh nhất": "Strongest clone", "tinh chỉnh tiếng Việt": "fine-tuned for Vietnamese", "Rất phù hợp": "Great fit", "Chạy được": "Supported",
    "Chạy được nhưng chậm": "Works but slow", "Máy chưa đủ mạnh": "PC not powerful enough", "Tải model Mạnh nhất": "Download strongest model", "Đang bắt đầu tải…": "Starting download…", "Đang tải model Mạnh nhất": "Downloading strongest model",
    "Xóa model (giải phóng ổ đĩa)": "Delete model (free disk space)", "Cài bộ Clone trước, rồi tải model này.": "Install the Clone engine first, then download this model.",
    "Cần tải model trước khi Clone ở chế độ này.": "Download the model before cloning in this mode.", "Không bắt buộc · chỉ tải khi bạn muốn.": "Optional · download only if you want it.",
    "Đã tải xong. Chọn “💎 Mạnh nhất” ở Cách Clone để dùng. Dán đúng lời trong file mẫu sẽ cho độ giống cao nhất.": "Downloaded. Choose “💎 Strongest” in Clone mode to use it. Pasting the exact words of your sample gives the best similarity.",
    "Đã tải xong model Clone Mạnh nhất.": "Strongest clone model downloaded.", "Tải model chưa xong. Bấm Tải tiếp để tiếp tục từ phần đã tải.": "Download not finished. Click Resume download to continue.",
    "Đã xóa model, giải phóng ổ đĩa.": "Model deleted, disk space freed.", "Không tải được model.": "Could not download the model.", "Không xóa được model.": "Could not delete the model.",
    "Chỉ cần tải một lần; bị ngắt mạng thì lần sau tải tiếp phần còn lại.": "Downloaded only once; if the connection drops, the rest resumes next time.",
    "Các giọng đã clone bằng chế độ này sẽ cần tải lại model để dùng tiếp.": "Voices cloned in this mode will need the model downloaded again to keep working.",
    "Model Mạnh nhất đã sẵn sàng": "Strongest model is ready", "Đã dừng tải model.": "Model download stopped.",
    "Tăng độ chính xác với lời đang nói trong file mẫu (không bắt buộc)": "Improve accuracy with the words spoken in the sample (optional)", "Lời trong file mẫu": "Words in the sample",
    "Nếu biết, dán đúng lời đang được nói trong file mẫu vào đây...": "If you know them, paste the exact words spoken in the sample here...",
    "Tôi xác nhận tôi có quyền sử dụng giọng nói này và chịu trách nhiệm về việc sử dụng giọng được tạo. Tôi sẽ không sử dụng tính năng để mạo danh, lừa đảo, xâm phạm quyền của người khác hoặc thực hiện hành vi trái pháp luật.": "I confirm I have the right to use this voice and take responsibility for how the generated voice is used. I will not use this feature to impersonate, defraud, infringe others' rights or break the law.",
    "Nghe thử giọng clone": "Preview the cloned voice", "Bộ máy Clone": "Clone engine", "Bộ máy Clone chưa cài": "Clone engine not installed", "Chưa cài bộ máy Clone.": "Clone engine is not installed.", "Cài bộ Clone": "Install Clone engine",
    "Sửa / cài lại tự động": "Repair / reinstall automatically", "Bộ máy Clone đã sẵn sàng": "Clone engine is ready", "Bộ máy Clone đã sẵn sàng. Bạn có thể Clone ngay.": "Clone engine is ready. You can clone now.",
    "Bộ máy Clone đã sẵn sàng.": "Clone engine is ready.", "Clone runtime chưa có đủ thư viện AI cần thiết.": "The Clone runtime is missing required AI libraries.",
    "Cài bộ máy Clone thất bại.": "Clone engine install failed.", "Không cài được bộ máy Clone.": "Could not install the Clone engine.", "Cài bộ máy Clone chưa hoàn tất. Bấm Sửa / cài lại để tiếp tục.": "Clone engine install is incomplete. Click Repair / reinstall to continue.",
    "Không đọc được tiến trình cài Clone.": "Could not read the Clone install progress.", "Mất kết nối tiến trình": "Lost connection to the task", "Mất kết nối với tiến trình cài đặt. Bấm Thử lại để tiếp tục.": "Lost connection to the installer. Click Retry to continue.",
    "LUNA sẽ tự cài bản tương thích trong Voice Core, không cần quyền Admin.": "LUNA installs a compatible build inside Voice Core; no admin rights needed.", "LUNA tự chọn chế độ phù hợp để máy chạy ổn định.": "LUNA picks a mode that keeps your PC stable.",
    "Đang chuẩn bị bản tương thích cho thiết bị...": "Preparing a compatible build for this device...", "TẠO & NGHE THỬ": "CREATE & PREVIEW", "HỦY TẠO GIỌNG": "CANCEL", "ĐANG TẠO GIỌNG": "GENERATING VOICE",
    "Đang chuẩn bị tiến trình Clone...": "Preparing the clone task...", "Đang khởi động engine...": "Starting the engine...", "Đang dừng engine Clone an toàn...": "Stopping the clone engine safely...", "Đang gửi lệnh hủy...": "Sending cancel...",
    "Bạn có muốn giữ giọng này?": "Do you want to keep this voice?", "THÊM GIỌNG VÀO THƯ VIỆN": "ADD VOICE TO LIBRARY", "Hủy bản clone tạm": "Discard this clone",
    "Hủy bản clone tạm? File thử tạm sẽ được xóa và không thêm vào thư viện.": "Discard this clone? The temporary preview is deleted and nothing is added to the library.", "Đã xóa bản clone tạm.": "Temporary clone deleted.",
    "Bản clone thử đã xong. Hãy A/B với mẫu gốc rồi quyết định có lưu hay không.": "Clone preview is ready. Compare it with the original, then decide whether to save.",
    "Bản clone thử đã xong và profile giọng đã được cache. Lần sau dùng giọng này sẽ nhanh hơn.": "Clone preview is ready and the voice profile is cached. Next time this voice will be faster.",
    "Đã kiểm tra mẫu. Hãy nghe mẫu gốc và xác nhận quyền sử dụng.": "Sample checked. Listen to the original and confirm usage rights.", "Hãy tích xác nhận quyền sử dụng giọng nói trước khi Clone.": "Tick the usage-rights confirmation before cloning.",
    "Bạn xác nhận có quyền sử dụng mẫu giọng này để nhân bản?": "Do you confirm you have the right to clone this voice sample?", "Clone thử thất bại.": "Clone preview failed.", "Không tạo được bản clone thử.": "Could not create the clone preview.",
    "Không chọn được file mẫu.": "Could not choose the sample file.", "Không chuẩn bị được mẫu giọng.": "Could not prepare the voice sample.", "Không thêm được giọng vào thư viện.": "Could not add the voice to the library.",
    "Đã hủy tiến trình tạo giọng. Mẫu giọng vẫn được giữ để bạn thử lại.": "Generation cancelled. Your sample is kept so you can try again.", "Nhập tên giọng mới.": "Enter the new voice name.",
    "Giọng của tôi · Clone HQ": "My voices · Clone HQ", "Xin chào. Đây là đoạn thử tôi kiểm tra chất giọng, nhịp đọc và độ tự nhiên trước khi lưu giọng này vào thư viện.": "Hello. This is a test to check the tone, pacing and naturalness before saving this voice to the library.",

    /* ---- Cài đặt giao diện ---- */
    "Cài đặt giao diện": "Appearance settings", "GIAO DIỆN": "APPEARANCE", "Chủ đề LUNA": "LUNA theme", "Các chủ đề màu LUNA": "LUNA color themes", "Chọn màu yêu thích.": "Pick your favorite color.",
    "Phong cách giao diện": "Interface style", "Kiểu nút": "Button style", "Tối giản": "Minimal", "Hiệu ứng": "Effects", "Mức hiệu ứng": "Effects level", "Cao cấp": "Premium", "Cân bằng": "Balanced", "Tắt": "Off",
    "Đang dùng hiệu ứng cao cấp.": "Using premium effects.", "Đang dùng hiệu ứng tiết kiệm.": "Using reduced effects.", "Hình nền": "Background", "Nguồn hình nền": "Background source", "Ảnh của tôi": "My images",
    "Ảnh trực tuyến": "Online images", "Trực tuyến": "Online", "Nguồn ảnh": "Image credits", "Thêm ảnh / video": "Add images / videos", "Dùng ảnh của tôi trong giao diện": "Use my images across the interface",
    "Thời gian đổi nền": "Background change interval", "Đổi nền": "Change background", "Độ tối nền": "Background dim", "Làm mờ nền": "Background blur", "Độ đậm khung": "Panel opacity", "Xóa khỏi Bộ nền": "Remove from backgrounds",
    "Đưa lên trước": "Move earlier", "Đã bật ảnh trực tuyến.": "Online images turned on.", "Đã tắt ảnh trực tuyến.": "Online images turned off.", "Chưa có ảnh nào được tải.": "No images loaded yet.",
    "Không thể chọn nền.": "Could not choose a background.", "Đã áp dụng nền cá nhân.": "Personal background applied.", "Đã trở về nền LUNA mặc định.": "Back to the default LUNA background.", "Nền LUNA mặc định": "Default LUNA background",
    "Xanh thiên hà · Tím ánh kim": "Galaxy blue · Metallic violet", "LUNA Galaxy · Xanh thiên hà · Tím ánh kim": "LUNA Galaxy · Galaxy blue · Metallic violet", "Tím · Cyan": "Violet · Cyan",
    "Nhắc nhẹ sau khi hoàn thành tác vụ lớn": "Gentle reminder after big tasks", "Thỉnh thoảng nhắc sau khi tạo audio xong.": "Occasional reminder after audio is created.",

    /* ---- Dữ liệu / dọn dẹp ---- */
    "Dọn dữ liệu LUNA": "LUNA data cleanup", "Dọn an toàn": "Safe cleanup", "Dọn riêng": "Clean separately", "Dọn sạch": "Clean now", "Quét lại": "Rescan", "Quét dữ liệu": "Scan data", "Đang quét...": "Scanning...",
    "Dung lượng theo loại": "Storage by type", "Rác hệ thống an toàn": "Safe system junk", "Model giọng đã tải": "Downloaded voice models", "Model tải từ Voice Store": "Models from the Voice Store", "Voice đã tạo": "Generated audio",
    "WAV/MP3 Voice đã tạo": "Generated WAV/MP3", "Preview & Audio tạm": "Previews & temp audio", "Preview, output tạm và cache Voice": "Previews, temp output and voice cache", "Dữ liệu cũ": "Old data", "Dữ liệu dự án": "Project data",
    "Dữ liệu người dùng được bảo vệ": "User data is protected", "Code & runtime được bảo vệ": "Code & runtime protected", "APP CORE · GIỮ": "APP CORE · KEEP",
    "Chọn đúng loại cần dọn. Model giọng tách riêng khỏi Voice đã tạo.": "Pick exactly what to clean. Voice models are separate from generated audio.",
    "Code, config, Bridge và runtime luôn được bảo vệ. Mỗi loại dữ liệu có thể dọn riêng.": "Code, config, bridge and runtime are always protected. Each data type can be cleaned separately.",
    "Chỉ xóa dữ liệu có thể tạo lại và file dành cho test/phát triển.": "Only removes rebuildable data and test/development files.", "Cache, Temp, Logs, file test và Python cache; không xóa output người dùng.": "Cache, temp, logs, test files and Python cache; user output is never deleted.",
    "Không có Project.": "No projects.", "Xóa tất cả Project": "Delete all projects", "Xóa Project": "Delete project", "Không đọc được dung lượng.": "Could not read storage.",

    /* ---- Cộng đồng ---- */
    "Tham gia cộng đồng LUNA": "Join the LUNA community", "Mời LUNA một ổ bánh mì": "Buy LUNA a bánh mì", "Mời LUNA một ổ bánh mì?": "Buy LUNA a bánh mì?", "Phóng to QR": "Enlarge QR", "Bấm để phóng to QR": "Click to enlarge QR",
    "Bấm QR để phóng to": "Click the QR to enlarge", "Đóng QR": "Close QR", "LUNA VỪA HOÀN THÀNH CÔNG VIỆC": "LUNA JUST FINISHED A TASK", "Phần mềm được phát triển bởi NQP – FPT Student": "Developed by NQP – FPT Student",
    "Hoàn toàn tự nguyện · Bạn luôn có thể đóng lời nhắc này.": "Entirely optional · You can always close this reminder.", "Cảm ơn bạn đã tiếp thêm động lực để LUNA tiếp tục phát triển ❤️": "Thank you for helping LUNA keep growing ❤️",
    "Nhận thông tin cập nhật, hướng dẫn sử dụng, chia sẻ kinh nghiệm và khám phá thêm các phần mềm miễn phí từ LUNA.": "Get updates, guides, tips and more free software from LUNA.",
    "Nếu LUNA giúp bạn tiết kiệm thời gian hoặc làm việc hiệu quả hơn, một ổ bánh mì sẽ tiếp thêm động lực để phát triển tính năng mới và nhiều phần mềm miễn phí hơn. Hoàn toàn tự nguyện ❤️": "If LUNA saves you time or helps you work better, a bánh mì keeps new features and more free software coming. Entirely optional ❤️",
    "Nếu LUNA vừa giúp bạn tiết kiệm được thời gian, bạn có thể mời LUNA một ổ bánh mì để tiếp thêm động lực phát triển thêm tính năng và nhiều phần mềm miễn phí hơn ❤️": "If LUNA just saved you some time, you can buy LUNA a bánh mì to support new features and more free software ❤️",

    "Chưa có destructive action.": "No destructive actions yet.", "Những thao tác xóa có hỗ trợ Undo sẽ xuất hiện tại đây.": "Deletions that support Undo will appear here.",
    "Nhấn “Quét dữ liệu” để kiểm tra transcript, Voice và Production Assets bị Missing/Changed.": "Click “Scan data” to check for missing or changed transcripts, voices and production assets.",
    "Project đang chạy phải được Hủy trước khi xóa. File nguồn Reference bên ngoài Project luôn được giữ.": "Running projects must be cancelled before deleting. Reference source files outside the project are always kept.",
    "Ảnh & hình Story": "Story images", "Ảnh và tài nguyên Story": "Story images and assets", "Phụ đề & transcript tham khảo": "Reference subtitles & transcripts", "SRT/VTT/transcript tham khảo": "Reference SRT/VTT/transcripts",
    "TXT / kịch bản xuất": "TXT / exported scripts", "TXT Part / Story đã xuất": "Exported TXT parts / stories", "ĐÃ XÁC MINH NGUỒN": "SOURCE VERIFIED", "NỮ DỊU NGỌT": "SWEET FEMALE", "GỢI Ý": "SUGGESTED",
    "Không có Voice phù hợp": "No matching voice", "Chỉ xóa khỏi Library": "Remove from library only", "Xóa cả file nguồn": "Delete source file too", "Xóa Reference?": "Delete reference?", "Bỏ qua": "Skip",
    "Đã cập nhật": "Updated", "Tiếng Việt · nữ": "Vietnamese · female", "ứng viên nghe thử": "preview candidates", "Nữ dễ thương": "Cute female",
    /* ---- Chung ---- */
    "Chọn": "Choose", "Mở": "Open", "Lưu": "Save", "Khôi phục": "Restore", "Chuyển": "Switch", "Chờ": "Waiting", "Tên khác": "Other name", "Không thực hiện được thao tác.": "Could not complete the action.",
    "Không lưu được.": "Could not save.", "Không đọc được tiến trình.": "Could not read the progress.", "Không có mã tác vụ.": "No task ID.", "Không nhận được mã tác vụ.": "No task ID received.",
    "Không đọc được danh sách tác vụ.": "Could not read the task list.", "Không điều khiển được hàng đợi.": "Could not control the queue.", "Không mở được trình chọn thư mục.": "Could not open the folder picker.",
    "LUNA bridge chưa sẵn sàng.": "LUNA bridge is not ready.", "Native bridge chưa sẵn sàng.": "Native bridge is not ready.", "Provider chưa khả dụng.": "Provider is unavailable.",
    "Không có chi tiết lỗi từ tác vụ. Kiểm tra Hàng đợi hoặc Kho giọng rồi thử lại.": "The task returned no error details. Check the Queue or Voice Library and try again.",
  };

  const N = '([\\d.,]+)';
  const R = [
    [new RegExp(`^${N} ký tự$`), '$1 characters'], [new RegExp(`^${N} từ$`), '$1 words'], [new RegExp(`^${N} kết quả$`), '$1 results'],
    [new RegExp(`^${N} giọng trong nguồn này$`), '$1 voices in this source'], [new RegExp(`^${N} / ${N} giọng$`), '$1 / $2 voices'],
    [new RegExp(`^${N} đạt kiểm định$`), '$1 verified'], [new RegExp(`^${N} cần tải/kiểm định$`), '$1 to download/verify'],
    [new RegExp(`^${N} giọng đã tải$`), '$1 voices downloaded'], [new RegExp(`^${N} giọng sẵn sàng$`), '$1 voices ready'], [new RegExp(`^${N} lượt tải$`), '$1 downloads'],
    [/^(\d+) giọng mới$/, '$1 new voices'], [/^(\d+) bản cập nhật$/, '$1 updates'], [/^(\d+) giọng đã cài có bản mới$/, '$1 installed voices have updates'],
    [/^(\d+) audio đã lưu$/, '$1 saved audio files'], [/^Trang (\d+)$/, 'Page $1'], [/^Trang (\d+)\/(\d+)$/, 'Page $1/$2'],
    [/^(\d+) đoạn$/, '$1 segments'], [/^\((\d+) đoạn\)$/, '($1 segments)'], [/^(\d+)\/(\d+) đoạn$/, '$1/$2 segments'], [/^(\d+) nhân vật$/, '$1 characters'],
    [/^(\d+) đoạn cần chọn người nói\.$/, '$1 lines need a speaker.'], [/^Còn (\d+) đoạn chưa xác định người nói\.$/, '$1 lines still have no speaker.'],
    [/^Hãy chọn người nói ở bước 3\.$/, 'Choose speakers in step 3.'], [/^chưa gán giọng$/, 'no voice assigned'],
    [/^(~?)([\d.]+) giây$/, '$1$2 sec'], [/^(\d+) phút$/, '$1 min'], [/^~(\d+) phút (\d+) giây$/, '~$1 min $2 sec'],
    [/^Model: ([^·]+)$/, (m) => 'Model: ' + m[1].replace('(theo danh mục)', '(per catalog)')], [/^còn tải ([^·]+)$/, '$1 left to download'], [/^dung lượng (.+)$/, 'size $1'],
    [/^Hiệu ứng: (.+?)(?: \((.+)\))?$/, (m, T) => 'Effects: ' + T(m[1]) + (m[2] ? ` (${T(m[2])})` : '')], [/^Chọn giọng (.+)$/, 'Select voice $1'],
    [/^Đã chạy (\d+:\d+)$/, 'Elapsed $1'], [/^LUNA đang quản lý (.+)$/, 'LUNA is managing $1'], [/^Cập nhật lúc ([^·]+)$/, 'Updated at $1'], [/^tự quét lại lúc (.+)$/, 'next scan at $1'],
    [/^Engine: (.+)$/, (m, T) => 'Engine: ' + T(m[1])], [/^Ảnh: (.+)$/, 'Photo: $1'], [/^Ngôn ngữ (\d+)$/, 'Language $1'], [/^Nhân vật (\d+)$/, 'Character $1'],
    [/^Tải tiếp \((.+)\)$/, 'Resume download ($1)'], [/^Đang tải… (\d+)%$/, 'Downloading… $1%'], [/^Tìm: (.+)$/, 'Search: $1'], [/^Đề xuất: (.+?)\.?$/, (m, T) => 'Recommended: ' + T(m[1])],
    [/^Chất lượng mẫu: (.+)$/, 'Sample quality: $1'], [/^Lần cài trước chưa hoàn tất: (.+)$/, 'Previous install did not finish: $1'], [/^Đã nhập (.+)$/, 'Imported $1'],
    [/^Đã thêm (\d+) mục vào Bộ nền\.$/, 'Added $1 items to backgrounds.'], [/^Đã xếp (\d+) tệp vào hàng đợi\.$/, 'Queued $1 files.'], [/^Đã lưu chủ đề (.+)\.$/, 'Theme $1 saved.'],
    [/^ĐÃ NGHE THỬ$/, 'PREVIEWED'], [/^Chọn 1 trong (\d+) giọng$/, 'Choose 1 of $1 voices'], [/^Gợi ý từ văn bản: (.+)$/, (m, T) => 'Suggested from text: ' + T(m[1])],
    [/^Xóa vĩnh viễn giọng clone “(.+)” khỏi Giọng của tôi\?$/, 'Permanently delete cloned voice “$1” from My voices?'], [/^Xóa dữ liệu giọng “(.+)” khỏi máy\?$/, 'Remove the voice data for “$1” from this PC?'],
    [/^Tải model Clone Mạnh nhất \((.+) GB\) từ Hugging Face\?$/, 'Download the strongest clone model ($1 GB) from Hugging Face?'], [/^Xóa model Clone Mạnh nhất \((.+) GB\) khỏi máy\?$/, 'Delete the strongest clone model ($1 GB) from this PC?'],
    [/^Cập nhật "(.+)" lên bản mới\?$/, 'Update "$1" to the new version?'], [/^(.+) đã lưu vào kho giọng$/, '$1 saved to the voice library'], [/^dùng được ngay như mọi giọng khác\.$/, 'ready to use like any other voice.'],
    [/^GPU (\d+) GB VRAM chưa đủ cho model 1\.7B nên sẽ chạy bằng CPU \((\d+) luồng, (\d+) GB RAM\): .+$/, 'A $1 GB VRAM GPU is not enough for the 1.7B model, so it runs on CPU ($2 threads, $3 GB RAM): same quality but much slower, best for short texts.'],
    [/^GPU (.+) · (\d+) GB VRAM chạy mượt model 1\.7B\.$/, 'GPU $1 · $2 GB VRAM runs the 1.7B model smoothly.'], [/^GPU (\d+) GB VRAM: chạy được, đoạn dài sẽ chậm hơn một chút\.$/, '$1 GB VRAM GPU: supported; long texts are a bit slower.'],
    [/^Ổ đĩa chỉ còn (.+) GB trống\.$/, 'Only $1 GB of disk space left.'], [/^Workspace “(.+)” đã sẵn sàng\.$/, 'Workspace “$1” is ready.'], [/^Đã chuyển sang (.+)\.$/, 'Switched to $1.'],
    [/^Chưa chọn giọng cho (.+)\.$/, 'No voice chosen for $1.'], [/^Không thể tạo Voice cho (.+)\.$/, 'Could not create audio for $1.'],
  ];

  const cache = new Map();
  function core(s) {
    if (Object.prototype.hasOwnProperty.call(D, s)) return D[s];
    for (const [re, rep] of R) { const m = s.match(re); if (m) return typeof rep === 'function' ? rep(m, (x) => tr(x)) : s.replace(re, rep); }
    return null;
  }
  function piece(s) {
    let r = core(s); if (r != null) return r;
    const m = s.match(/^([^\p{L}\p{N}(“"]*)([\s\S]*?)([^\p{L}\p{N})%”"]*)$/u);
    if (m && (m[1] || m[3]) && m[2]) { r = core(m[2]); if (r != null) return m[1] + r + m[3]; }
    return null;
  }
  /* Dịch một chuỗi (đã trim). Trả về chính nó nếu không có bản dịch. */
  function tr(s) {
    if (!s) return s;
    if (cache.has(s)) return cache.get(s);
    let out = piece(s);
    if (out == null && s.includes(' · ')) { let hit = false; const parts = s.split(' · ').map((p) => { const t = piece(p.trim()); if (t != null) { hit = true; return t; } return p; }); if (hit) out = parts.join(' · '); }
    if (out == null && s.includes('\n')) { let hit = false; const parts = s.split('\n').map((p) => { const t = tr(p.trim()); if (t !== p.trim()) hit = true; return t; }); if (hit) out = parts.join('\n'); }
    if (out == null) out = s;
    if (cache.size > 6000) cache.clear();
    cache.set(s, out);
    return out;
  }
  const wrap = (v, fn) => { const lead = v.match(/^\s*/)[0], trail = v.match(/\s*$/)[0], c = v.trim(); if (!c) return v; const t = fn(c); return t === c ? v : lead + t + trail; };

  let lang = 'vi';
  try { lang = localStorage.getItem('luna.ui.lang') === 'en' ? 'en' : 'vi'; } catch (_) {}
  const textOrig = new WeakMap();          // text node → { vi, en }
  const attrOrig = new WeakMap();          // element → { attr: { vi, en } }
  const ATTRS = ['placeholder', 'title', 'aria-label', 'data-tip'];
  const SKIP = 'script,style,textarea,pre,code,[data-no-i18n]';
  let working = false;

  function applyNode(node, target) {
    const cur = node.nodeValue; const rec = textOrig.get(node);
    if (target === 'en') {
      if (rec && rec.en === cur) return;
      const next = wrap(cur, tr);
      if (next !== cur) { textOrig.set(node, { vi: cur, en: next }); node.nodeValue = next; } else if (rec) textOrig.delete(node);
    } else if (rec) { if (rec.en === cur) node.nodeValue = rec.vi; textOrig.delete(node); }
  }
  function applyAttrs(el, target) {
    let rec = attrOrig.get(el);
    for (const a of ATTRS) {
      if (!el.hasAttribute(a)) continue;
      const cur = el.getAttribute(a); const r = rec && rec[a];
      if (target === 'en') {
        if (r && r.en === cur) continue;
        const next = wrap(cur, tr);
        if (next !== cur) { if (!rec) { rec = {}; attrOrig.set(el, rec); } rec[a] = { vi: cur, en: next }; el.setAttribute(a, next); }
      } else if (r) { if (r.en === cur) el.setAttribute(a, r.vi); delete rec[a]; }
    }
  }
  function apply(root, target) {
    if (working || !root) return; working = true;
    try {
      target = target || lang;
      if (root.nodeType === 3) { if (!root.parentElement?.closest(SKIP)) applyNode(root, target); return; }
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let node;
      while ((node = walker.nextNode())) { if (node.parentElement?.closest(SKIP)) continue; applyNode(node, target); }
      if (root.nodeType === 1) { if (ATTRS.some((a) => root.hasAttribute(a))) applyAttrs(root, target); root.querySelectorAll('[placeholder],[title],[aria-label],[data-tip]').forEach((el) => applyAttrs(el, target)); }
    } finally { working = false; }
  }
  function setLang(next) { lang = next === 'en' ? 'en' : 'vi'; apply(document.body, lang); }

  /* Hộp thoại hệ thống (confirm/alert/prompt) cũng theo ngôn ngữ đang chọn. */
  for (const name of ['confirm', 'alert', 'prompt']) {
    const native = window[name];
    if (typeof native !== 'function') continue;
    window[name] = function (message, ...rest) { return native.call(window, lang === 'en' && typeof message === 'string' ? wrap(message, tr) : message, ...rest); };
  }

  L.i18n = {
    get lang() { return lang; }, get busy() { return working; },
    t: (s) => (lang === 'en' && typeof s === 'string' ? wrap(s, tr) : s),
    tr, apply, setLang, extend: (map) => { for (const k of Object.keys(map || {})) if (!Object.prototype.hasOwnProperty.call(D, k)) D[k] = map[k]; cache.clear(); },
  };
})();
