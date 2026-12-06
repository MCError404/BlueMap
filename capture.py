import math
import os
import time
import requests
from PIL import Image
from playwright.sync_api import sync_playwright

BLUEMAP_URL = os.environ["BLUEMAP_URL"]
DISCORD_WEBHOOK = os.environ["DISCORD_WEBHOOK"]

# Parse base URL and hash parameters
base_url, hash_part = BLUEMAP_URL.split("#")
parts = hash_part.split(":")
# parts: [world, x, y, z, distance, rotation_y, rotation_x, roll, fov, view_mode]

# Switch from 'free' cam to 'perspective' orbit around your build
if parts[9] == "free" or float(parts[4]) == 0:
    parts[4] = "55"            # Orbit distance in blocks (increase to zoom out, decrease to zoom in)
    parts[9] = "perspective"   # Locks camera target onto (-18, 94, 28)

start_angle = float(parts[5])  # Starts at your exact 0.86 rad angle
frames = []
num_frames = 24                # 24 frames for a smooth 360° orbit

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 800, "height": 450})

    # Load initial view and hide BlueMap UI & touch joysticks
    initial_url = f"{base_url}#{':'.join(parts)}"
    page.goto(initial_url, wait_until="networkidle")
    page.add_style_tag(content="""
        .control-bar, .compass, .zoom-buttons, .side-menu, .info-box, .mobile-controls, .joystick {
            display: none !important;
        }
    """)
    time.sleep(8)  # Wait for BaoHost 3D chunks to finish loading

    for i in range(num_frames):
        # Increment horizontal orbit angle in radians (full circle = 2 * pi)
        angle = (start_angle + (i * (2 * math.pi / num_frames))) % (2 * math.pi)
        parts[5] = f"{angle:.3f}"
        new_url = f"{base_url}#{':'.join(parts)}"

        page.goto(new_url)
        time.sleep(1.5)

        screenshot_path = f"frame_{i:02d}.png"
        page.screenshot(path=screenshot_path)
        frames.append(Image.open(screenshot_path))

    browser.close()

# Stitch frames into a looping GIF
gif_path = "bluemap_area.gif"
frames[0].save(
    gif_path,
    save_all=True,
    append_images=frames[1:],
    duration=120,
    loop=0,
    optimize=True
)

# Post to Discord via Webhook
with open(gif_path, "rb") as f:
    response = requests.post(
        DISCORD_WEBHOOK,
        data={"content": "🗺️ **Latest Base Update**"},
        files={"file": ("bluemap_area.gif", f, "image/gif")}
    )

print("Discord status:", response.status_code)
