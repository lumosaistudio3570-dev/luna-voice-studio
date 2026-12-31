LUNA VOICE STUDIO - BAN GIAO KHACH (chi chuyen van ban thanh giong noi)

CHAY TU MA NGUON
  Bam dup LUNA_VOICE_STUDIO.bat (can Python 3.10-3.13 64-bit va Microsoft Edge WebView2).
  Lan dau LUNA tu cai pywebview vao moi truong rieng (can Internet).

BUILD BO CAI SETUP.EXE (phat hanh cho khach)
  Mo PowerShell va chay:
    powershell -ExecutionPolicy Bypass -File "release\windows\build_setup.ps1"
  Ket qua: dist\LUNA_Voice_Studio_<phien ban>_Setup.exe (+ file .sha256.txt), khoang 14 MB.
  Can tren may build: Python 3.10-3.12 x64, Inno Setup 6, file MicrosoftEdgeWebview2Setup.exe
  (da ky boi Microsoft; script tu tim trong %LOCALAPPDATA%\LUNA\BuildCenter\downloads\evergreen).
  Doi phien ban: sua config\voice_build_version.json roi build lai.

  Bo cai chay duoc tren may sach Windows 10 (1809+) / 11 x64:
  - Khong can Python: Python + pywebview da dong bang trong bo cai.
  - Cai cho nguoi dung hien tai, khong can quyen Admin; co go cai dat trong Settings > Apps.
  - WebView2: dung ban co san cua Windows; neu thieu, Setup tu cai (can Internet).
  - Model giong KHONG dong goi: khach tai giong nao dung giong do (can Internet lan dau).
    Lan tai giong dau tien, LUNA tu chuan bi Python rieng cho engine (vai phut).
  - Du lieu khach (audio, workspace, giong da tai) nam ngoai thu muc cai, go cai dat khong xoa.

BAN NAY GOM
  - Tao audio mot giong, nhieu nhan vat (nhan dien bang luat cuc bo, nguoi dung duyet),
    da ngon ngu, Clone HQ, Kho giong (tai/nghe thu/yeu thich), thu muc thanh pham.
  - Module giu lai: core, workspace, story (chi de luu du an Voice), voice, voice_luna,
    safety, security, performance, release, ui.

DA GO BO (so voi D:\LUNA VOICE V3)
  - Thu thap YouTube (collector), Reference Library, Prompt Studio, AI/dich (OpenAI, ChatGPT),
    Story Engine (phan tich/viet truyen), Batch Story, Scene Planner, Production/Export,
    Master Automation, tien ich trinh duyet ChatGPT, yt-dlp, youtube-transcript-api,
    giao dien/JS/CSS cua cac phan tren, file build Story Studio.

GIAO DIEN & ANH TRUC TUYEN
  - Lop chuyen dong: js/luna-motion.js, css/luna-motion.css (tu tat khi bat Giam hieu ung,
    che do do hoa Tiet kiem hoac Windows giam chuyen dong).
  - Anh minh hoa: app/media/online_images.py tai anh Wikimedia Commons qua Openverse (khong can key,
    chi giay phep dung thuong mai), cache 14 ngay trong USER DATA\cache\online_images.
    HTML khong tu goi mang (CSP connect-src 'none'). Tat trong Cai dat > Anh truc tuyen;
    nut "Nguon anh" liet ke tac gia/giay phep de ghi nguon.

BO NEN & HIEU UNG
  - Cai dat > Hinh nen: them nhieu anh/video (sao chep vao USER DATA\appearance\gallery), tu doi nen
    10s/30s/1 phut, nguon: Anh cua toi / Truc tuyen / Mac dinh. Tuy chon dung anh cua toi trong giao dien.
  - Hieu ung: Cao cap (video chay, kinh mo) / Can bang (co chuyen dong, khong kinh mo, video dung)
    / Tat (nhe may nhat). Nut nhanh tren thanh tieu de.
  - Trang chu: bang chuyen 3D "Giong cua ban" (js/luna-coverflow.js).

LUU Y
  Ten thu muc du lieu noi bo (LUNA Story Studio, luna_story_studio.db) duoc giu nguyen
  de khach dang dung khong mat du lieu cu.
