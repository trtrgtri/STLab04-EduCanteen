"""Bật / tắt API chạy nền bằng uvicorn để test gọi qua HTTP thật (dùng được trên Colab và trên máy)."""
import subprocess
import sys
import time
from pathlib import Path

import requests


def start_server(module, port=8000, log_file="server.log", quiet=False):
    """Chạy `uvicorn module:app` ở cổng port, chờ /health trả 200 rồi trả về tiến trình."""
    log = open(log_file, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", f"{module}:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=log, stderr=subprocess.STDOUT, cwd=Path.cwd())
    url = f"http://127.0.0.1:{port}/health"
    for _ in range(50):                      # chờ tối đa khoảng 10 giây
        time.sleep(0.2)
        if proc.poll() is not None:
            raise RuntimeError(Path(log_file).read_text(encoding="utf-8"))
        try:
            if requests.get(url, timeout=1).status_code == 200:
                if not quiet:
                    print(f"{module} đang chạy tại http://127.0.0.1:{port}")
                return proc
        except requests.ConnectionError:
            pass
    proc.kill()
    raise RuntimeError("Server không khởi động được, xem " + log_file)


def stop_server(proc):
    """Tắt server; dữ liệu trong bộ nhớ mất theo, lần sau bật lại là dữ liệu gốc."""
    if proc and proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)


def restart_server(proc, module, port=8000):
    """Tắt server cũ (nếu có) rồi bật lại: mỗi lượt chạy test bắt đầu từ dữ liệu gốc."""
    stop_server(proc)
    return start_server(module, port)
