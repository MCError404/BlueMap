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
num_frames = 24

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
    context = browser.new_context(viewport={"width": 800, "height": 450})

    # Keep WebGL drawing buffer intact so canvas.toDataURL() returns the rendered 3D frame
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

    # Hide all UI elements including the + and - zoom buttons
    page.add_style_tag(content="""
        #app > div:not(#map-container), .control-bar, .compass, .zoom-buttons, .side-menu, .info-box {
            display: none !important;
        }
    """)
    time.sleep(10)  # Wait for 3D chunks to finish loading

    for i in range(num_frames):
        angle = (start_angle + (i * (2 * math.pi / num_frames))) % (2 * math.pi)
        parts[5] = f"{angle:.3f}"
        new_hash = ":".join(parts)

        page.evaluate(f"window.location.hash = '{new_hash}'")
        time.sleep(1.0)

        # Extract the exact WebGL canvas pixels directly
        data_url = page.evaluate("""() => {
            const canvas = document.querySelector('canvas');
            return canvas ? canvas.toDataURL('image/png') : null;
        }""")

        if data_url:
            img_bytes = base64.b64decode(data_url.split(",")[1])
            frames.append(Image.open(io.BytesIO(img_bytes)))

    browser.close()

gif_path = "bluemap_area.gif"
frames[0].save(
    gif_path,
    save_all=True,
    append_images=frames[1:],
    duration=120,
    loop=0,
    optimize=True
)

with open(gif_path, "rb") as f:
    response = requests.post(
        DISCORD_WEBHOOK,
        data={"content": "🗺️ **Latest Base Update**"},
        files={"file": ("bluemap_area.gif", f, "image/gif")}
    )

print("Discord status:", response.status_code)
