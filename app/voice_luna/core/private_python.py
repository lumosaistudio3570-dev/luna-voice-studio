from __future__ import annotations
import hashlib, os, platform, subprocess, sys, tarfile, urllib.request, shutil, threading, zipfile
from pathlib import Path
from .paths import RUNTIMES

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
PY_VERSION = "3.12.10"
PY312_EMBED_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
# macOS: relocatable CPython builds from github.com/astral-sh/python-build-standalone.
MAC_PY_TAG = "20261215"
MAC_PY_VERSION = "3.12.16"
MAC_PY_SHA256 = {
    "aarch64": "8f49cf65aeaf5f9e412ba809c8fd298bdd062e51995dcbe68fc566d70495ead4",
    "x86_64": "b97d29d167d50b9e266b853edfcf8a2ff7923fb063cdf72c7e8f62e4ea9fc2f6",
}
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
# onnxruntime/torch need the C++ runtime, which a clean Windows may not have.
VC_RUNTIME_REQUIREMENT = "msvc-runtime==14.51.36231"
VC_RUNTIME_DLLS = ("msvcp140.dll", "msvcp140_1.dll")
_INSTALL_LOCK = threading.RLock()


def _run(args, timeout=1800):
    return subprocess.run(
        [str(x) for x in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0, shell=False,
    )


def runtime_python(root: Path) -> Path:
    """Interpreter path inside a LUNA-owned runtime folder, per operating system.

    On macOS bin/python and bin/python3 are links; the real file keeps
    Path.resolve() comparisons stable.
    """
    return Path(root) / ("python.exe" if os.name == "nt" else "bin/python3.12")


def mac_arch() -> str:
    return "aarch64" if platform.machine().lower() in {"arm64", "aarch64"} else "x86_64"


def python_ok(exe: Path) -> bool:
    try:
        cp = _run([exe, "-c", "import sys;assert sys.version_info[:2]==(3,12);print('LUNA_PY312')"], 20)
        return cp.returncode == 0 and "LUNA_PY312" in cp.stdout
    except Exception:
        return False


def pip_ok(exe: Path) -> bool:
    try:
        cp = _run([exe, "-m", "pip", "--version"], 30)
        return cp.returncode == 0 and "pip" in (cp.stdout or "").lower()
    except Exception:
        return False


def build_backend_ok(exe: Path) -> bool:
    """Verify the pieces pip needs when a dependency ever falls back to PEP-517."""
    try:
        code = (
            "import pip, setuptools, setuptools.build_meta, wheel, packaging;"
            "print('LUNA_BUILD_BACKEND_OK')"
        )
        cp = _run([exe, "-c", code], 45)
        return cp.returncode == 0 and "LUNA_BUILD_BACKEND_OK" in (cp.stdout or "")
    except Exception:
        return False


def _bootstrap_build_toolchain(exe: Path, installers: Path, progress=None) -> Path:
    """Make an existing LUNA-owned Python safe for pip/PEP-517 installs.

    Python 3.12 no longer bundles setuptools in the same way older Python did.
    get-pip can therefore leave an embeddable runtime with pip but without
    setuptools.build_meta. That exact state caused VieNeu installation to fail.
    """
    installers.mkdir(parents=True, exist_ok=True)
    get_pip = installers / "get-pip.py"

    if not pip_ok(exe):
        if progress:
            progress(3, 6, "Khôi phục pip cho runtime Voice")
        _download(GET_PIP_URL, get_pip, 500_000, 180)
        cp = _run(
            [exe, get_pip, "--disable-pip-version-check", "--no-warn-script-location"],
            1200,
        )
        if cp.returncode != 0 or not pip_ok(exe):
            raise RuntimeError(
                "Không khôi phục được pip cho runtime Voice. " + (cp.stdout or "")[-2400:]
            )

    if build_backend_ok(exe):
        return exe

    if progress:
        progress(4, 6, "Sửa setuptools / wheel cho runtime Voice")

    common = [
        "-m", "pip", "install",
        "--disable-pip-version-check",
        "--no-warn-script-location",
        "--upgrade",
        "--prefer-binary",
        "--retries", "4",
        "--timeout", "60",
        "pip>=25.1",
        "setuptools>=75",
        "wheel>=0.45",
        "packaging>=24",
        "build>=1.2",
    ]
    errors = []
    for args in (
        [exe, *common],
        [exe, *common[:3], "--index-url", "https://pypi.org/simple", *common[3:]],
    ):
        try:
            cp = _run(args, 1800)
            if cp.returncode == 0 and build_backend_ok(exe):
                if progress:
                    progress(5, 6, "Build backend của runtime Voice đã sẵn sàng")
                return exe
            errors.append((cp.stdout or f"exit={cp.returncode}")[-2600:])
        except Exception as exc:
            errors.append(str(exc))

    raise RuntimeError(
        "Runtime Voice có Python/pip nhưng thiếu setuptools.build_meta và tự sửa không thành công. "
        + " | ".join(errors[-2:])
    )


def ensure_build_toolchain(exe: Path, progress=None) -> Path:
    """Public repair hook for a LUNA-owned runtime already stored on disk."""
    installers = RUNTIMES / "installers"
    return _bootstrap_build_toolchain(Path(exe), installers, progress)


def vc_runtime_ready(exe: Path) -> bool:
    """True when every needed C++ DLL is beside this Python or in System32."""
    system32 = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32"
    return all((Path(exe).parent / name).is_file() or (system32 / name).is_file() for name in VC_RUNTIME_DLLS)


def ensure_vc_runtime(exe: Path, progress=None) -> None:
    """Place Microsoft's C++ runtime DLLs beside a LUNA-owned Python (no Admin).

    Installed to a temporary folder first: pip cannot overwrite DLLs that the
    Python running pip has loaded itself.
    """
    exe = Path(exe)
    if os.name != "nt" or vc_runtime_ready(exe):
        return
    if progress:
        progress(4, 5, "Cài thư viện Visual C++ cho engine giọng")
    staging = exe.parent / ".vc_runtime_staging"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        cp = _run([
            exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-deps",
            "--only-binary=:all:", "--retries", "4", "--timeout", "60",
            "--target", staging, VC_RUNTIME_REQUIREMENT,
        ], 600)
        for dll in staging.rglob("*.dll"):
            target = exe.parent / dll.name
            if not target.exists():
                shutil.copy2(dll, target)
        if not vc_runtime_ready(exe):
            raise RuntimeError("Không cài được thư viện Visual C++ cho engine giọng. " + (cp.stdout or "")[-2000:])
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _download(url: str, target: Path, min_bytes: int, timeout=180) -> Path:
    """Download with a .part file; retry once through PowerShell on Windows."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size >= min_bytes:
        return target
    part = target.with_suffix(target.suffix + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LUNA-Story-Studio-Voice/28.3"})
        with urllib.request.urlopen(req, timeout=timeout) as src, part.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if part.stat().st_size < min_bytes:
            raise RuntimeError(f"File tải về quá nhỏ ({part.stat().st_size} bytes).")
        part.replace(target)
        return target
    except Exception as first:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        if os.name != "nt":
            raise RuntimeError(str(first)) from first
        ps = shutil.which("powershell.exe") or shutil.which("powershell")
        if not ps:
            raise RuntimeError(str(first)) from first
        escaped_url = url.replace("'", "''")
        escaped_dst = str(part).replace("'", "''")
        script = (
            "$ProgressPreference='SilentlyContinue';"
            "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;"
            f"Invoke-WebRequest -UseBasicParsing -Uri '{escaped_url}' -OutFile '{escaped_dst}'"
        )
        cp = _run([ps, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], 900)
        if cp.returncode != 0 or not part.is_file() or part.stat().st_size < min_bytes:
            raise RuntimeError(
                "Không tải được runtime Voice. urllib=" + str(first) + " | PowerShell=" + (cp.stdout or "")[-1800:]
            )
        part.replace(target)
        return target


def _enable_embed_site(root: Path) -> None:
    pths = list(root.glob("python*._pth"))
    if not pths:
        raise RuntimeError("Python portable thiếu file ._pth.")
    pth = pths[0]
    lines = pth.read_text(encoding="utf-8", errors="replace").splitlines()
    out=[]; has_site=False
    for line in lines:
        if line.strip().lstrip("#").strip() == "import site":
            out.append("import site"); has_site=True
        else:
            out.append(line)
    if not has_site:
        out.append("import site")
    pth.write_text("\n".join(out)+"\n", encoding="utf-8")


def _install_embed_runtime(root: Path, installers: Path, progress=None) -> Path:
    archive = installers / f"python-{PY_VERSION}-embed-amd64.zip"
    get_pip = installers / "get-pip.py"
    if progress: progress(2, 5, "Dùng runtime Voice portable (không cài vào Windows)")
    _download(PY312_EMBED_URL, archive, 5_000_000, 180)
    staging = root.with_name(root.name + ".staging")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as z:
        z.extractall(staging)
    _enable_embed_site(staging)
    exe = staging / "python.exe"
    if not python_ok(exe):
        raise RuntimeError("Python portable tải xong nhưng không chạy được.")
    if progress: progress(3, 5, "Cài pip cho runtime Voice portable")
    _download(GET_PIP_URL, get_pip, 500_000, 180)
    cp = _run([exe, get_pip, "--disable-pip-version-check", "--no-warn-script-location"], 1200)
    if cp.returncode != 0 or not pip_ok(exe):
        raise RuntimeError("Không bootstrap được pip cho runtime Voice portable. " + (cp.stdout or "")[-2500:])
    _bootstrap_build_toolchain(exe, installers, progress)
    if not build_backend_ok(exe):
        raise RuntimeError("Runtime Voice portable vẫn thiếu setuptools.build_meta sau khi tự sửa.")
    shutil.rmtree(root, ignore_errors=True)
    staging.replace(root)
    exe = root / "python.exe"
    if not python_ok(exe) or not pip_ok(exe) or not build_backend_ok(exe):
        raise RuntimeError("Runtime Voice portable chưa READY sau khi di chuyển.")
    if progress: progress(5, 5, "Runtime Voice portable sẵn sàng")
    return exe


def _install_mac_runtime(root: Path, installers: Path, progress=None) -> Path:
    arch = mac_arch()
    name = f"cpython-{MAC_PY_VERSION}+{MAC_PY_TAG}-{arch}-apple-darwin-install_only.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{MAC_PY_TAG}/" + name.replace("+", "%2B")
    archive = installers / name
    if progress: progress(2, 5, "Dùng runtime Voice riêng (không cài vào macOS)")
    for attempt in range(2):
        _download(url, archive, 10_000_000, 180)
        if hashlib.sha256(archive.read_bytes()).hexdigest() == MAC_PY_SHA256[arch]:
            break
        archive.unlink(missing_ok=True)
        if attempt:
            raise RuntimeError("Gói Python tải về sai mã kiểm tra SHA-256.")
    staging = root.with_name(root.name + ".staging")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(staging, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(staging)
    unpacked = staging / "python"
    if not python_ok(runtime_python(unpacked)):
        raise RuntimeError("Python riêng tải xong nhưng không chạy được.")
    shutil.rmtree(root, ignore_errors=True)
    root.parent.mkdir(parents=True, exist_ok=True)
    unpacked.replace(root)
    shutil.rmtree(staging, ignore_errors=True)
    exe = runtime_python(root)
    _bootstrap_build_toolchain(exe, installers, progress)
    if not python_ok(exe) or not pip_ok(exe) or not build_backend_ok(exe):
        raise RuntimeError("Runtime Voice riêng chưa READY.")
    if progress: progress(5, 5, "Runtime Voice riêng sẵn sàng")
    return exe


def ensure_private_python312(namespace: str = "shared", progress=None) -> Path:
    """Return a LUNA-owned Python 3.12 runtime with pip.

    Windows uses only the official embeddable ZIP; macOS uses a relocatable build
    checked against a pinned SHA-256. The per-user Python installer must
    never run here: if the customer already has Python 3.12, it would modify that
    installation (its features, launcher and registration) instead of LUNA's own.
    """
    if os.name != "nt" and sys.platform != "darwin":
        raise RuntimeError("Voice runtime tự động hiện hỗ trợ Windows x64 và macOS.")
    with _INSTALL_LOCK:
        root = RUNTIMES / namespace / "python312"
        exe = runtime_python(root)
        if exe.is_file() and python_ok(exe) and pip_ok(exe):
            usable = False
            try:
                _bootstrap_build_toolchain(exe, RUNTIMES / "installers", progress)
                usable = build_backend_ok(exe)
            except Exception:
                # Existing runtime is incomplete/corrupt. Rebuild it below.
                pass
            if usable:
                # Outside the try: a failed DLL download must not rebuild a good runtime.
                ensure_vc_runtime(exe, progress)
                return exe

        installers = RUNTIMES / "installers"
        installers.mkdir(parents=True, exist_ok=True)
        try:
            exe = (_install_embed_runtime if os.name == "nt" else _install_mac_runtime)(root, installers, progress)
        except Exception as exc:
            shutil.rmtree(root, ignore_errors=True)
            raise RuntimeError("Không tạo được runtime Voice riêng. Kiểm tra Internet rồi thử lại. " + str(exc)[-2200:]) from exc
        ensure_vc_runtime(exe, progress)
        return exe
