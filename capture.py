import base64
import io
import math
import os
import time
import traceback
import requests
from PIL import Image
from playwright.sync_api import sync_playwright

try:
    BLUEMAP_URL = os.environ["BLUEMAP_URL"].strip()
    DISCORD_WEBHOOK = os.environ["DISCORD_WEBHOOK"].strip().split("?")[0]
    MSG_FILE = "last_message_id.txt"

    if "#" not in BLUEMAP_URL:
        raise ValueError(f"BLUEMAP_URL is missing the '#' coordinates part: {BLUEMAP_URL}")

    base_url, hash_part = BLUEMAP_URL.split("#", 1)
    parts = hash_part.split(":")

    start_yaw = float(parts[5])
    num_frames = 60
    frames = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=[
                "--no-sandbox",
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-webgl",
                "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist"
            ]
        )
        context = browser.new_context(viewport={"width": 640, "height": 360})

        context.add_init_script("""
            const origGetContext = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(type, attrs) {
                if (type === 'webgl' || type === 'webgl2' || type === 'experimental-webgl') {
                    attrs = Object.assign({}, attrs, { preserveDrawingBuffer: true });
                }
                return origGetContext.call(this, type, attrs);
            };
        """)

        page = context.new_page()

        initial_hash = ":".join(parts)
        page.goto(f"{base_url}#{initial_hash}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector("canvas", timeout=30000)

        page.add_style_tag(content="""
            #app > div:not(#map-container), .control-bar, .compass, .zoom-buttons, .side-menu, .info-box {
                display: none !important;
            }
        """)
        time.sleep(10)

        page.evaluate(f"window.location.hash = '{initial_hash}'")
        time.sleep(1.5)

        for i in range(num_frames):
            yaw = (start_yaw + (i * (2 * math.pi / num_frames))) % (2 * math.pi)
            parts[5] = f"{yaw:.4f}"
            new_hash = ":".join(parts)

            page.evaluate(f"""() => new Promise(resolve => {{
                window.location.hash = '{new_hash}';
                requestAnimationFrame(() => requestAnimationFrame(resolve));
            }})""")
            time.sleep(0.35)

            data_url = page.evaluate("""() => {
                const canvas = document.querySelector('canvas');
                return canvas ? canvas.toDataURL('image/png') : null;
            }""")

            if data_url:
                img_bytes = base64.b64decode(data_url.split(",")[1])
                img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                frames.append(img.quantize(colors=128, method=Image.Quantize.MEDIANCUT))

        browser.close()

    if not frames:
        raise RuntimeError("No frames were captured from the BlueMap canvas.")

    gif_path = "bluemap_area.gif"
    frames[0].save(
        gif_path,
        save_all=True,
        append_images=frames[1:],
        duration=80,
        loop=0,
        disposal=2,
        optimize=True
    )

    # 1. Delete the previous Discord message if last_message_id.txt was restored
    if os.path.exists(MSG_FILE):
        with open(MSG_FILE, "r") as mf:
            last_id = mf.read().strip()
        if last_id:
            del_res = requests.delete(f"{DISCORD_WEBHOOK}/messages/{last_id}")
            print("Delete previous message status:", del_res.status_code)

    # 2. Post the new GIF and save its message ID to last_message_id.txt
    with open(gif_path, "rb") as f:
        response = requests.post(
            f"{DISCORD_WEBHOOK}?wait=true",
            data={"content": "🗺️ **Latest Base Update**"},
            files={"file": ("bluemap_area.gif", f, "image/gif")}
        )

    print("Discord post status:", response.status_code)
    response.raise_for_status()

    new_message_id = response.json().get("id")
    if new_message_id:
        with open(MSG_FILE, "w") as mf:
            mf.write(str(new_message_id))
        print("Saved new message ID:", new_message_id)

except Exception:
    traceback.print_exc()
    raise
