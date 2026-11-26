"""Package assembled applications as source archives (.zip) and runnable executables (.exe/.sh)."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from reforge_observability import get_logger

log = get_logger(__name__)

_WIN_CSC_CANDIDATES = (
    Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
    Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
)

_CSHARP_LAUNCHER_TEMPLATE = r"""using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

class ReforgeStandaloneApp
{
    static int GetFreePort()
    {
        var l = new TcpListener(IPAddress.Loopback, 0);
        l.Start();
        int port = ((IPEndPoint)l.LocalEndpoint).Port;
        l.Stop();
        return port;
    }

    static byte[] LoadEmbeddedHtml()
    {
        var asm = Assembly.GetExecutingAssembly();
        using (var stream = asm.GetManifestResourceStream("app.html"))
        {
            if (stream == null)
            {
                return Encoding.UTF8.GetBytes("<h1>Reforge App</h1><p>Missing embedded resource.</p>");
            }
            using (var ms = new MemoryStream())
            {
                stream.CopyTo(ms);
                return ms.ToArray();
            }
        }
    }

    [STAThread]
    static void Main()
    {
        int port = GetFreePort();
        string url = "http://127.0.0.1:" + port + "/";
        byte[] htmlBytes = LoadEmbeddedHtml();

        var listener = new HttpListener();
        listener.Prefixes.Add(url);
        listener.Start();

        var serverThread = new Thread(() =>
        {
            while (listener.IsListening)
            {
                try
                {
                    var ctx = listener.GetContext();
                    ctx.Response.ContentType = "text/html; charset=utf-8";
                    ctx.Response.ContentLength64 = htmlBytes.Length;
                    ctx.Response.OutputStream.Write(htmlBytes, 0, htmlBytes.Length);
                    ctx.Response.OutputStream.Close();
                }
                catch
                {
                    break;
                }
            }
        });
        serverThread.IsBackground = true;
        serverThread.Start();

        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { }

        MessageBox.Show(
            "__APP_TITLE__ is running at:\n" + url + "\n\nKeep this window open while using the app.\nClick OK to stop the local app server.",
            "__APP_TITLE__",
            MessageBoxButtons.OK,
            MessageBoxIcon.Information
        );

        try { listener.Stop(); } catch { }
    }
}
"""


def slugify_filename(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "reforge-app").strip()).strip("-").lower()
    return slug[:48] or "reforge-app"


def zip_workspace(root: Path) -> bytes:
    """Build a fresh source archive from the workspace (excluding .git and node_modules)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if ".git" in relative.parts or "node_modules" in relative.parts:
                continue
            archive.write(path, relative.as_posix())
    return buffer.getvalue()


def _find_csc() -> Path | None:
    if os.name != "nt":
        return None
    for candidate in _WIN_CSC_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _compile_windows_exe_sync(app_title: str, app_html: str) -> bytes | None:
    csc = _find_csc()
    if csc is None:
        return None
    safe_title = re.sub(r'["\\\r\n]', " ", app_title or "Reforge App").strip() or "Reforge App"
    source = _CSHARP_LAUNCHER_TEMPLATE.replace("__APP_TITLE__", safe_title)

    with tempfile.TemporaryDirectory(prefix="reforge-exe-") as tmp:
        tmp_dir = Path(tmp)
        cs_path = tmp_dir / "Launcher.cs"
        html_path = tmp_dir / "app.html"
        exe_path = tmp_dir / "app.exe"

        cs_path.write_text(source, encoding="utf-8")
        html_path.write_text(app_html, encoding="utf-8")

        completed = subprocess.run(
            [
                str(csc),
                "/nologo",
                "/optimize+",
                "/target:winexe",
                "/reference:System.Windows.Forms.dll",
                f"/resource:{html_path},app.html",
                f"/out:{exe_path}",
                str(cs_path),
            ],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if completed.returncode != 0 or not exe_path.is_file():
            log.warning(
                "windows_exe_compile_failed",
                code=completed.returncode,
                stderr=(completed.stderr or b"").decode("utf-8", errors="replace")[:400],
            )
            return None
        return exe_path.read_bytes()


def _build_shell_launcher(app_title: str, app_html: str) -> bytes:
    encoded = base64.b64encode(app_html.encode("utf-8")).decode("ascii")
    script = f"""#!/usr/bin/env bash
# Self-contained runnable launcher for {app_title}
set -euo pipefail
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
printf '%s' '{encoded}' | base64 -d > "$TMP_DIR/index.html"
PORT="${{PORT:-4321}}"
echo "Starting {app_title} at http://127.0.0.1:$PORT"
if command -v open >/dev/null 2>&1; then
  (sleep 1 && open "http://127.0.0.1:$PORT") &
elif command -v xdg-open >/dev/null 2>&1; then
  (sleep 1 && xdg-open "http://127.0.0.1:$PORT") &
fi
exec python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$TMP_DIR"
"""
    return script.encode("utf-8")


async def build_executable_bundle(
    *, app_title: str, app_html: str
) -> tuple[bytes, str, str, str]:
    """Return ``(payload_bytes, filename, media_type, format_tag)``."""
    slug = slugify_filename(app_title)
    exe_bytes = await asyncio.to_thread(_compile_windows_exe_sync, app_title, app_html)
    if exe_bytes is not None:
        return (
            exe_bytes,
            f"{slug}.exe",
            "application/vnd.microsoft.portable-executable",
            "windows-exe",
        )
    return (
        _build_shell_launcher(app_title, app_html),
        f"{slug}.sh",
        "application/x-sh",
        "shell-launcher",
    )
