"""Capture only the disposable QA browser window and the actual extension popup target."""
import base64
import ctypes
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import psutil
from PIL import Image, ImageDraw, ImageGrab


async def overlay_text(cdp):
    result=await cdp.send("Runtime.evaluate",{"expression":
        "document.querySelector('[data-selective-hush-feedback]:popover-open')"})
    oid=result["result"].get("objectId")
    if not oid:
        return ""
    try:
        tree=(await cdp.send("DOM.describeNode",{"objectId":oid,"depth":-1,"pierce":True}))["node"]
        stack=[tree]
        texts=[]
        while stack:
            node=stack.pop()
            if node["nodeType"]==3:
                texts.append(node["nodeValue"])
            stack.extend(node.get("children",[])+node.get("shadowRoots",[]))
        return " ".join(texts)
    finally:
        await cdp.send("Runtime.releaseObject",{"objectId":oid})


def pin_in_test_profile(profile, extension):
    # Chromium derives the unpacked ID from the canonical path's native bytes.
    encoding = "utf-16-le" if sys.platform == "win32" else "utf8"
    digest = hashlib.sha256(str(extension).encode(encoding)).hexdigest()[:32]
    ext_id = "".join(chr(ord("a") + int(ch, 16)) for ch in digest)
    folder = Path(profile)/"Default"
    folder.mkdir()
    (folder/"Preferences").write_text(json.dumps({"extensions":{"pinned_extensions":[ext_id]}}), encoding="utf8")
    return ext_id


def browser_window(profile):
    if sys.platform != "win32":
        return None
    from ctypes import wintypes
    # A test-owned HWND is essential. Never capture the whole desktop.
    profile_arg = "--user-data-dir=" + str(profile)
    pids = set()
    for proc in psutil.process_iter(["name", "cmdline"]):
        args = proc.info.get("cmdline") or []
        if profile_arg in args and not any(a.startswith("--type=") for a in args):
            pids.add(proc.pid)
    user32 = ctypes.windll.user32
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        title = ctypes.create_unicode_buffer(1024)
        user32.GetWindowTextW(hwnd, title, len(title))
        if "YouTube" in title.value:
            found.append(hwnd)
        return True
    user32.EnumWindows(visit, 0)
    return found[0] if len(found) == 1 else None


def native_toolbar(hwnd, badge_color):
    if not hwnd:
        return None, 0
    try:
        window = ImageGrab.grab(window=hwnd).convert("RGB")
    except (OSError, TypeError):
        return None, 0
    # The test browser uses deviceScaleFactor=1. Leave page contents to CDP.
    toolbar = window.crop((0,0,window.width,min(91,window.height)))
    if min(toolbar.size) < 50 or max(x[1]-x[0] for x in toolbar.getextrema()) < 30:
        return None, 0
    rgb = np.asarray(toolbar, dtype=np.int16)[:,toolbar.width//2:]
    n = int(np.all(np.abs(rgb - np.array(badge_color[:3])) <= 3, axis=2).sum())
    return toolbar, n


async def compose(frame, popup, hwnd, badge, tick, reason, amp):
    response=await popup.send("Page.captureScreenshot",{"format":"jpeg","quality":80})
    panel=Image.open(io.BytesIO(base64.b64decode(response["data"]))).convert("RGB")
    toolbar, hits=native_toolbar(hwnd,badge["color"])
    side=panel.width
    height=96+max(frame.height,panel.height)+44
    canvas=Image.new("RGB",(frame.width+side,height),"#16201d")
    draw=ImageDraw.Draw(canvas)
    if toolbar is not None:
        # Show the full native address bar with its pinned action at top right.
        toolbar.thumbnail((canvas.width,91))
        canvas.paste(toolbar,(0,0))
    else:
        draw.text((12,28),"Native toolbar capture unavailable. Badge API readback appears below.",fill="white")
    canvas.paste(frame,(0,96))
    canvas.paste(panel,(frame.width,96))
    y=height-37
    draw.text((12,y),f"{tick:.1f} s     {reason}     gain {amp['gain']:.3f}     post-gain RMS {amp['rms']:.4f}     "
              f"chrome.action badge RGB {badge['color'][:3]}",fill="#dcffe7")
    draw.text((frame.width+8,y),"Live extension popup",fill="#dcffe7")
    return canvas, toolbar is not None, hits
