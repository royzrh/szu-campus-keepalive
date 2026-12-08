"""Check the actual Tk textures after upload; native screenshots cover final painting."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs'))
from campus_theme import GlassSurface


class GlassTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry('400x300')
        ttk.Style(self.root).theme_use('clam')
        self.outer = ttk.Frame(self.root)
        self.outer.pack(fill='both', expand=True)
        self.panel = ttk.Frame(self.outer)
        self.panel.place(x=20, y=30, width=340, height=200)
        self.entry = ttk.Entry(self.panel)
        self.entry.place(x=20, y=30, width=240, height=40)
        self.entry.insert(0, 'Readable input')
        self.clicked = tk.IntVar(value=0)
        self.button = ttk.Button(self.panel, text='Apply', command=lambda: self.clicked.set(self.clicked.get() + 1))
        self.button.place(x=20, y=100, width=100, height=40)
        self.enabled = tk.BooleanVar(value=False)
        self.check = ttk.Checkbutton(self.panel, text='Start', variable=self.enabled)
        self.check.place(x=150, y=100, width=160, height=40)
        self.glass = GlassSurface(self.root, self.outer, ((self.panel, .70),))
        self.addCleanup(self.glass.close)
        self.root.update()

    def texture(self, widget):
        photos = [photo for candidate, photo, *_ in self.glass.surfaces if candidate == widget]
        self.assertTrue(photos, 'The widget must receive its background texture')
        return photos[0]

    def background_pixel(self, x, y):
        for _, tiles, _ in self.glass.backdrops:
            for _, photo, region in tiles:
                if region and region[0] <= x < region[2] and region[1] <= y < region[3]:
                    return self.root.tk.call(str(photo), 'get', x - region[0], y - region[1])
        self.fail('Visible background has no texture at this position')

    def test_resize_uploads_full_texture_instead_of_repeating_a_small_tile(self):
        picture = Image.new('RGB', (400, 300), 'red')
        picture.paste('blue', (200, 0, 400, 300))
        self.glass.paint(picture)
        self.root.update_idletasks()
        self.assertEqual(self.background_pixel(390, 270), (22, 22, 255))
        self.assertEqual(self.background_pixel(10, 270), (255, 22, 22))

    def test_entry_has_translucent_background_and_retains_editable_text(self):
        self.glass.paint(Image.new('RGB', (400, 300), (0, 0, 240)))
        photo = self.texture(self.entry)
        r, g, b = self.root.tk.call(str(photo), 'get', 80, 20)
        self.assertTrue(175 <= r <= 182 and 175 <= g <= 182 and b >= 248,
                        'Input backing should contain 70% white and 30% picture')
        self.entry.delete(0, 'end')
        self.entry.insert(0, 'Still editable')
        self.assertEqual(self.entry.get(), 'Still editable')

    def test_buttons_and_checkbox_share_panel_opacity_without_losing_actions(self):
        self.glass.paint(Image.new('RGB', (400, 300), (0, 0, 240)))
        for widget in (self.button, self.check):
            photo = self.texture(widget)
            r, g, b = self.root.tk.call(str(photo), 'get', 45, 20)
            self.assertTrue(175 <= r <= 182 and 175 <= g <= 182 and b >= 248,
                            'Controls should show the same background as their 70% white panel')
        self.button.invoke()
        self.assertEqual(self.clicked.get(), 1)
        self.button.state(['disabled'])
        self.button.invoke()
        self.assertEqual(self.clicked.get(), 1)
        self.check.invoke()
        self.assertTrue(self.enabled.get())


if __name__ == '__main__':
    unittest.main()
