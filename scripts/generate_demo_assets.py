"""Render the original, offline artwork used by the site and regression tests."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main():
    target = Path(__file__).resolve().parents[1]
    canvas = Image.new("RGB", (2048, 1152), "#171c31")
    draw = ImageDraw.Draw(canvas)
    for y in range(canvas.height):
        t = y / canvas.height
        draw.line((0, y, 2048, y), fill=(23+int(12*t), 28+int(8*t), 49+int(20*t)))
    for y in range(32, 1152, 64):
        draw.line((0, y, 2048, y), fill="#2a3048", width=1)
    for x in range(32, 2048, 64):
        draw.line((x, 0, x, 1152), fill="#2a3048", width=1)
    draw.rounded_rectangle((480, 195, 1568, 969), radius=38, fill="#222943", outline="#9b91ed", width=4)
    draw.rounded_rectangle((526, 236, 1522, 324), radius=18, fill="#292e52")
    draw.text((562, 255), "INVENTORY", font=ImageFont.load_default(38), fill="#eeeaff")
    draw.text((562, 300), "GAME UI STUDIO  /  DEMO SCREEN", font=ImageFont.load_default(13), fill="#a4b0d9")
    draw.rounded_rectangle((540, 365, 820, 816), radius=22, fill="#171c31", outline="#485474", width=3)
    draw.ellipse((596, 467, 764, 635), outline="#555e91", width=3)
    draw.polygon([(680,489),(735,519),(735,583),(680,614),(625,583),(625,519)], fill="#8074d4", outline="#a99aed", width=3)
    draw.text((604, 670), "PLAYER", font=ImageFont.load_default(21), fill="#e9eaff")
    colors = [("#f6bf70","#b87751"),("#75d6ff","#5c82e6"),("#b99cff","#866bde")]
    for n in range(12):
        x = 888 + n % 4 * 143
        y = 388 + n // 4 * 150
        draw.rounded_rectangle((x, y, x+104, y+104), radius=13, fill="#18203a", outline="#4a5987", width=3)
        if n < len(colors):
            light, dark = colors[n]
            cx, cy = x+52, y+52
            draw.polygon([(cx,cy-33),(cx+30,cy-9),(cx+24,cy+18),(cx,cy+34),(cx-24,cy+18),(cx-30,cy-9)], fill=dark, outline=light, width=3)
            draw.polygon([(cx,cy-32),(cx+15,cy-7),(cx,cy+27),(cx-15,cy-7)], fill=light)
    draw.rounded_rectangle((540, 864, 1520, 908), radius=20, fill="#171c31")
    draw.rounded_rectangle((544, 868, 1116, 904), radius=18, fill="#7d75df")
    fixture = target / "backend/tests/fixtures/demo-inventory.png"
    fixture.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(fixture, optimize=True)
    art = target / "frontend/src/assets"
    canvas.resize((1160, 653), Image.Resampling.LANCZOS).save(art / "case-backpack.webp", quality=92)
    canvas.crop((360, 150, 1688, 1002)).resize((996, 639), Image.Resampling.LANCZOS).save(art / "auth-backpack.webp", quality=92)
    for name, color in zip(("case-icon_item_peach.webp", "case-icon_item_crystal.webp"), colors):
        image = Image.new("RGBA", (180,180), (0,0,0,0))
        icon = ImageDraw.Draw(image)
        light, dark = color
        icon.polygon([(90,20),(151,62),(140,120),(90,155),(40,120),(29,62)], fill=dark, outline=light, width=5)
        icon.polygon([(90,22),(118,65),(90,143),(62,65)], fill=light)
        image.save(art / name, lossless=True)


if __name__ == "__main__":
    main()
