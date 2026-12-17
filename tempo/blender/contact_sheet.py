"""Stitch blender/renders/*.png into one labelled sheet: python blender/contact_sheet.py"""
import json
import os

import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
meta = json.load(open(os.path.join(HERE, "..", "game3d", "public", "models", "models.json")))
names = list(meta)
cols, tile = 6, 240
rows = (len(names) + cols - 1) // cols
pygame.init()
font = pygame.font.SysFont("consolas", 15)
sheet = pygame.Surface((cols * tile, rows * (tile + 22)))
sheet.fill((14, 12, 20))
for i, n in enumerate(names):
    img = pygame.transform.smoothscale(pygame.image.load(os.path.join(HERE, "renders", n + ".png")), (tile, tile))
    x, y = (i % cols) * tile, (i // cols) * (tile + 22)
    sheet.blit(img, (x, y))
    sheet.blit(font.render(n.replace("_", " "), True, (200, 200, 210)), (x + 6, y + tile + 3))
pygame.image.save(sheet, os.path.join(HERE, "renders", "_contact_sheet.png"))
print("saved")
