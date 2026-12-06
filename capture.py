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
    LAST_MESSAGE_ID = os.environ.get("LAST_MESSAGE_ID", "none").strip()
    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
    GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "").strip()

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

    # 1. Delete the previous Discord message if one exists
    if LAST_MESSAGE_ID and LAST_MESSAGE_ID != "none":
        del_res = requests.delete(f"{DISCORD_WEBHOOK}/messages/{LAST_MESSAGE_ID}")
        print("Delete previous message status:", del_res.status_code)

    # 2. Post the new GIF with ?wait=true so Discord returns the new message JSON
    with open(gif_path, "rb") as f:
        response = requests.post(
            f"{DISCORD_WEBHOOK}?wait=true",
            data={"content": "🗺️ **Latest Base Update**"},
            files={"file": ("bluemap_area.gif", f, "image/gif")}
        )

    print("Discord post status:", response.status_code)
    response.raise_for_status()

    # 3. Save the new message ID back to GitHub Actions Variable LAST_MESSAGE_ID
    new_message_id = response.json().get("id")
    if new_message_id and GITHUB_TOKEN and GITHUB_REPOSITORY:
        var_url = f"https://github.com{GITHUB_REPOSITORY}/actions/variables/LAST_MESSAGE_ID"
        var_res = requests.patch(
            var_url,
            headers={
                "Authorization": f"Bearer {GITHUB_TOKEN}",
                "Accept": "application/vnd.github+json"
            },
            json={"name": "LAST_MESSAGE_ID", "value": str(new_message_id)}
        )
        print("Saved new LAST_MESSAGE_ID status:", var_res.status_code)

except Exception:
    traceback.print_exc()
    raise
