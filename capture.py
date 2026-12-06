import base64
import io
import math
import os
import time
import requests
from PIL import Image
from playwright.sync_api import sync_playwright

BLUEMAP_URL = os.environ["BLUEMAP_URL"]
DISCORD_WEBHOOK = os.environ["DISCORD_WEBHOOK"]

base_url, hash_part = BLUEMAP_URL.split("#")
parts = hash_part.split(":")

# Switch from 'free' cam to 'perspective' orbit around your build
if parts[9] == "free" or float(parts[4]) == 0:
    parts[4] = "55"
    parts[9] = "perspective"

start_angle = float(parts[5])
frames = []
num_frames = 48  # 48 frames (7.5° per step) for fluid rotation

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
    # 640x360 keeps file size lightweight so Discord loads & plays the GIF immediately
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
    page.goto(f"{base_url}#{initial_hash}", wait_until="networkidle")
    page.wait_for_selector("canvas", timeout=20000)

    page.add_style_tag(content="""
        #app > div:not(#map-container), .control-bar, .compass, .zoom-buttons, .side-menu, .info-box {
            display: none !important;
        }
    """)
    time.sleep(10)  # Let all chunks finish streaming before capturing

    for i in range(num_frames):
        angle = (start_angle + (i * (2 * math.pi / num_frames))) % (2 * math.pi)
        parts[5] = f"{angle:.4f}"
        new_hash = ":".join(parts)

        # Update hash and wait for 2 browser animation frames so Three.js finishes rendering the new angle
        page.evaluate(f"""() => new Promise(resolve => {{
            window.location.hash = '{new_hash}';
            requestAnimationFrame(() => requestAnimationFrame(resolve));
        }})""")
        time.sleep(0.35)  # Brief settle time (chunks are already cached from the initial load)

        data_url = page.evaluate("""() => {
            const canvas = document.querySelector('canvas');
            return canvas ? canvas.toDataURL('image/png') : null;
        }""")

        if data_url:
            img_bytes = base64.b64decode(data_url.split(",")[1])
            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            # Quantize to 256 colors for faster encoding, smaller size, and zero Discord buffer lag
            frames.append(img.quantize(colors=256, method=Image.Quantize.MEDIANCUT))

    browser.close()

gif_path = "bluemap_area.gif"
frames[0].save(
    gif_path,
    save_all=True,
    append_images=frames[1:],
    duration=50,       # 50ms per frame = smooth 20 FPS (2.4s full rotation)
    loop=0,
    disposal=2,        # Clears previous frame cleanly to avoid ghosting/stutter
    optimize=True
)

with open(gif_path, "rb") as f:
    response = requests.post(
        DISCORD_WEBHOOK,
        data={"content": "🗺️ **Latest Base Update**"},
        files={"file": ("bluemap_area.gif", f, "image/gif")}
    )

print("Discord status:", response.status_code)
