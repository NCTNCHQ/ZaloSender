"""v1.10: Cập nhật phiên bản mới qua GitHub Releases.

- Ứng dụng đọc file phien_ban.json ở bản phát hành MỚI NHẤT:
  https://github.com/NCTNCHQ/ZaloSender/releases/latest/download/phien_ban.json
- File có CHỮ KÝ SỐ (Ed25519, cùng cặp khóa với Key PRO): chỉ bản do tác giả phát hành mới được cài.
- File zip tải về phải đúng mã SHA-256 ghi trong phien_ban.json.
- Việc thay file do cap_nhat.py làm SAU KHI ứng dụng đã đóng (sao lưu, thay, cài thư viện, mở lại, lỗi thì quay về).
- v1.13.2: lỗi chứng chỉ SSL (Windows thiếu chứng chỉ gốc, mạng / phần mềm kiểm soát HTTPS) -> tự thử lần lượt:
  mặc định -> xác minh bằng Windows (truststore) -> bộ chứng chỉ certifi -> không xác minh HTTPS.
  Cách cuối vẫn AN TOÀN vì nội dung luôn phải có chữ ký số của tác giả và đúng mã SHA-256.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request

import datadir
import license as lic
from version import APP_VERSION

REPO = "NCTNCHQ/ZaloSender"
MANIFEST_URL = f"https://github.com/{REPO}/releases/latest/download/phien_ban.json"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "ZaloSender-Updater"}
LAST_MODE = ""  # cách kết nối đã dùng được lần gần nhất (để ghi nhật ký / báo lỗi)


def _ssl_contexts():
    """Các cách xác minh HTTPS, thử lần lượt. (tên, context) — context None = mặc định của Python."""
    yield "mặc định", None
    try:  # Windows tự xác minh (và tự tải chứng chỉ gốc còn thiếu), giống trình duyệt
        import truststore
        yield "Windows (truststore)", truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    cafile = None
    try:
        import certifi
        cafile = certifi.where()
    except Exception:
        try:
            from pip._vendor import certifi as pip_certifi  # pip luôn mang sẵn certifi
            cafile = pip_certifi.where()
        except Exception:
            pass
    if cafile and os.path.isfile(cafile):
        try:
            yield "certifi", ssl.create_default_context(cafile=cafile)
        except Exception:
            pass
    # cuối cùng: không xác minh HTTPS — vẫn an toàn nhờ chữ ký số Ed25519 + SHA-256 (kiểm ở verify_manifest/download)
    yield "không xác minh HTTPS (vẫn kiểm chữ ký + SHA-256)", ssl._create_unverified_context()


def _is_ssl_error(e):
    r = getattr(e, "reason", e)
    return isinstance(e, ssl.SSLError) or isinstance(r, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def open_url(url, timeout):
    """urlopen có thử lại khi lỗi chứng chỉ SSL. Lỗi mạng khác (mất mạng, 404...) -> ném ngay."""
    global LAST_MODE
    first_err = None
    modes = list(_ssl_contexts())
    if LAST_MODE:  # cách đã dùng được lần trước lên đầu
        modes.sort(key=lambda m: m[0] != LAST_MODE)
    for name, ctx in modes:
        try:
            req = urllib.request.Request(url, headers=UA)
            r = urllib.request.urlopen(req, timeout=timeout, context=ctx)
            LAST_MODE = name
            return r
        except Exception as e:
            if not _is_ssl_error(e):
                raise
            first_err = first_err or e
    raise first_err


def vtuple(v):
    """'1.10' -> (1, 10); '1.9.1' -> (1, 9, 1). So sánh đúng: 1.10 > 1.9.1."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "0")))


def is_newer(remote, local=APP_VERSION):
    return vtuple(remote) > vtuple(local)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_manifest(manifest):
    """Trả về dữ liệu phiên bản nếu chữ ký hợp lệ, nếu không -> ValueError."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature
    data, sig = manifest.get("data"), manifest.get("sig", "")
    if not isinstance(data, dict) or not sig:
        raise ValueError("File phiên bản không đúng định dạng")
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(lic.PUBLIC_KEY_B64)).verify(
            base64.b64decode(sig), canonical(data))
    except (InvalidSignature, ValueError):
        raise ValueError("Chữ ký số của bản cập nhật KHÔNG hợp lệ — đã từ chối (có thể bị giả mạo)")
    for k in ("version", "url", "sha256"):
        if not data.get(k):
            raise ValueError(f"File phiên bản thiếu '{k}'")
    if not str(data["url"]).startswith("https://"):
        raise ValueError("Đường dẫn tải không an toàn")
    return data


def fetch_json(url=None, timeout=8):
    with open_url(url or MANIFEST_URL, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check(timeout=8):
    """Trả về dict thông tin bản mới (đã kiểm chữ ký) hoặc None nếu đang dùng bản mới nhất.
    Lỗi mạng / chưa có bản phát hành -> ném lỗi (người gọi tự xử lý im lặng hoặc báo)."""
    data = verify_manifest(fetch_json(timeout=timeout))
    return data if is_newer(data["version"]) else None


def download(data, progress=lambda done, total: None, should_stop=lambda: False):
    """Tải file zip về thư mục tạm, kiểm SHA-256. Trả về đường dẫn file zip."""
    folder = datadir.path("tai_ve")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, os.path.basename(data["url"].split("?")[0]) or "cap_nhat.zip")
    h = hashlib.sha256()
    with open_url(data["url"], 30) as r, open(dest + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if should_stop():
                raise RuntimeError("Đã hủy tải")
            chunk = r.read(64 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            progress(done, total)
    if h.hexdigest().lower() != str(data["sha256"]).lower():
        os.remove(dest + ".part")
        raise ValueError("File tải về bị sai (mã SHA-256 không khớp) — đã hủy cập nhật")
    os.replace(dest + ".part", dest)
    return dest


def launch_installer(zip_path, new_version):
    """Chép cap_nhat.py ra thư mục tạm (để nó tự thay được chính nó) rồi chạy; ứng dụng phải thoát ngay sau đó."""
    tmp = os.path.join(tempfile.gettempdir(), "zalosender_cap_nhat.py")
    shutil.copy2(os.path.join(APP_DIR, "cap_nhat.py"), tmp)
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if sys.platform.startswith("win") and os.path.isfile(pyw):
        py = pyw
    args = [py, tmp, "--zip", zip_path, "--app", APP_DIR, "--pid", str(os.getpid()),
            "--old", APP_VERSION, "--new", str(new_version), "--data", datadir.DATA_DIR, "--python", sys.executable]
    flags = 0x00000008 if sys.platform.startswith("win") else 0  # DETACHED_PROCESS
    return subprocess.Popen(args, cwd=tempfile.gettempdir(), creationflags=flags, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
