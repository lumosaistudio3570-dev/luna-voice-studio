# LUNA Voice Studio

Biến văn bản thành giọng nói, chạy ngay trên máy bạn. Dùng cho **Windows** và **macOS**, miễn phí, mã nguồn mở.

*Turn text into speech on your own computer. Windows and macOS, free, open source. [English below](#english).*

![Màn hình LUNA Voice Studio](anh-man-hinh.webp)

- Một giọng, nhiều nhân vật, hoặc nhiều ngôn ngữ trong cùng một bài.
- Hơn 700 giọng thuộc 31 ngôn ngữ, trong đó có giọng Việt. Tải giọng nào dùng giọng đó.
- Văn bản không gửi đi đâu. Internet chỉ cần khi tải bộ xử lý và giọng.
- Không cần tài khoản để dùng phần mềm.

## Tải về

Bộ cài nằm ở [trang LUNA Voice Studio](https://luna-ai-market.luna-ai-market.workers.dev/product/luna-voice-studio): đăng nhập miễn phí rồi tải. Kho này chứa toàn bộ mã nguồn, bạn cũng có thể tự đóng gói.

| Máy | Tệp |
|---|---|
| Windows 10 (1809+), 11, 64 bit | `LUNA_Voice_Studio_…_Setup.exe` |
| Mac chip M (Apple silicon) | Chưa đăng vì chưa thử được. Bạn có thể tự đóng gói từ mã nguồn |
| Mac chip Intel, macOS 15 trở lên | `LUNA_Voice_Studio_…_macOS_Intel.dmg` |

**Hai bộ cài đều chưa có chữ ký số.** Windows sẽ hiện "Windows protected your PC". Trên Mac, mở lần đầu sẽ bị chặn: vào System Settings > Privacy & Security, bấm **Open Anyway**. Hãy so mã SHA-256 trước, và đừng tắt lớp bảo vệ của máy.

## Windows và Mac khác nhau chỗ nào

| | Windows | macOS |
|---|---|---|
| Một giọng, nhiều nhân vật, đa ngôn ngữ | Có | Có |
| Kho giọng | Có | Có |
| Giọng có sẵn của hệ điều hành | Có | Chưa |
| Clone HQ (nhân bản giọng) | Có | Chưa |

Bản Mac được thử tự động trên máy macOS của GitHub: cài từ `.dmg`, tải giọng, đọc và đo tệp âm thanh. Xem mục [Actions](../../actions).

## Chạy từ mã nguồn

Cần Python 3.10 tới 3.12.

```bash
git clone https://github.com/lumosaistudio3570-dev/luna-voice-studio
cd luna-voice-studio
python -m pip install -r requirements-runtime.txt
python voice_main.py
```

Đọc bằng dòng lệnh, không mở cửa sổ:

```bash
python voice_main.py --danh-sach "việt"
python voice_main.py --doc bai.txt --giong "An Nhiên" --ra bai.wav
```

Đóng gói: Windows chạy `release/windows/build_setup.ps1` (cần Inno Setup 6), Mac chạy `release/macos/build.sh`.

## Mã nằm ở đâu

| Thư mục | Việc |
|---|---|
| `app/ui` | Cửa sổ và giao diện (HTML, CSS, JavaScript trong pywebview) |
| `app/voice` | Tạo audio, nhiều nhân vật, đa ngôn ngữ, kiểm định giọng, Clone HQ |
| `app/voice_luna/providers` | Sáu bộ giọng, mỗi bộ chạy trong Python riêng |
| `app/voice_luna/core/private_python.py` | Chuẩn bị Python riêng cho Windows và Mac |
| `app/cli.py` | Dòng lệnh |
| `tests` | Thử thật từng bộ giọng và giao diện |

## Giấy phép

Mã của LUNA: [MIT](LICENSE). Phần này **không** bao gồm bộ xử lý giọng và giọng, chúng được tải riêng và giữ giấy phép riêng:

- Bộ xử lý: [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0), VieNeu, [Kokoro ONNX](https://github.com/thewh1teagle/kokoro-onnx), ZeroTTS, Supertonic, [VOICEVOX](https://github.com/VOICEVOX/voicevox_engine). Trên Mac còn có [python-build-standalone](https://github.com/astral-sh/python-build-standalone).
- Dùng giọng VOICEVOX thì phải ghi nguồn, ví dụ `VOICEVOX:ずんだもん`.
- Giọng: mỗi giọng một giấy phép. Có giọng cấm dùng thương mại, có giọng chưa xác minh được quyền của người có giọng nói gốc. Kiểm tra trước khi dùng cho video kiếm tiền hay quảng cáo.
- Chỉ nhân bản giọng của chính bạn, hoặc của người đã đồng ý.

## Góp ý

Báo lỗi ở mục [Issues](../../issues), nhớ ghi hệ điều hành và phiên bản. Đừng gửi văn bản riêng tư hay tệp giọng của người khác.

---

## English

LUNA Voice Studio reads text aloud on your own computer. Text never leaves the machine; the internet is only needed to download speech engines and voices.

- **Install:** get the Windows `.exe` or the macOS `.dmg` (Intel for now; the Apple silicon build is untested, so build it yourself) from the [LUNA page](https://luna-ai-market.luna-ai-market.workers.dev/product/luna-voice-studio) (free sign-in), or build it from this repository. Neither is code-signed. On macOS, allow the first launch in System Settings > Privacy & Security > Open Anyway. Compare the SHA-256 first.
- **From source:** `pip install -r requirements-runtime.txt`, then `python voice_main.py`.
- **Command line:** `python voice_main.py --doc text.txt --giong "Heart" --ra out.wav`
- **macOS limits:** voice cloning and built-in system voices are Windows only for now.
- **Licence:** LUNA's code is MIT. Engines (Piper is GPL-3.0) and voices are downloaded separately under their own licences; some voices forbid commercial use.
