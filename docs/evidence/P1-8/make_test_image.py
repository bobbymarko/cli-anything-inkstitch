from PIL import Image, ImageDraw, ImageFont
img = Image.new("L", (400, 300), 255); d = ImageDraw.Draw(img)
d.rectangle((40, 40, 160, 160), outline=0, width=6); d.line((40, 40, 160, 160), fill=0, width=6)
d.line((70, 100, 90, 120), fill=0, width=2)
d.ellipse((200, 40, 360, 160), outline=0, width=4); d.ellipse((250, 70, 310, 130), fill=0)
d.ellipse((265, 85, 295, 115), fill=255)                         # hole in a blob
d.arc((40, 180, 200, 280), 180, 360, fill=0, width=3)
d.polygon([(230, 200), (380, 220), (300, 290)], outline=0, width=5)
d.text((240, 240), "Ruky", fill=0, font=ImageFont.load_default(size=28))
img.save("rich.png")
