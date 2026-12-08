"""White translucent Tk surfaces; text remains fully opaque."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk


class GlassTabs(ttk.Frame):
    """Translucent tab buttons with the notebook's existing keyboard traversal."""
    def __init__(self, parent, notebook):
        super().__init__(parent)
        self.notebook = notebook
        style = ttk.Style(self)
        style.layout('Glass.TNotebook.Tab', [])
        style.configure('Glass.TNotebook', borderwidth=0, tabmargins=0)
        style.configure('Tab.TButton', padding=(18, 9))
        style.map('Tab.TButton', foreground=[('selected', '#71354b')])
        notebook.configure(style='Glass.TNotebook')
        self.buttons = {}
        for page in notebook.tabs():
            button = ttk.Button(self, text=notebook.tab(page, 'text'), style='Tab.TButton',
                                command=lambda page=page: notebook.select(page))
            button.pack(side='left', padx=(0, 4))
            self.buttons[page] = button
        notebook.bind('<<NotebookTabChanged>>', self._selected, add='+')
        self._selected()

    def _selected(self, event=None):
        for page, button in self.buttons.items():
            button.state(['selected' if page == self.notebook.select() else '!selected'])


class GlassSurface:
    def __init__(self, root, outer, panels):
        self.root, self.outer, self.panels = root, outer, panels
        self.style = ttk.Style(root)
        self.surfaces = []
        self.backdrops = []
        self.decorations = set()
        self.inputs = []
        self.button_states = {}
        self.icons = []
        self.background_photo = None
        self.mask, self.mask_key = None, None
        self._register(outer)

    def _register(self, widget):
        children = widget.winfo_children()
        kind = widget.winfo_class()
        if kind == 'TFrame':
            self.backdrops.append([widget, [], None])
        elif kind in ('TLabel', 'TEntry', 'TSpinbox', 'TCombobox', 'TButton', 'TCheckbutton', 'TNotebook'):
            base = widget.cget('style') or kind
            name = f'Glass{len(self.surfaces)}.{base}'
            element = name + '.surface'
            # ttk tiles its image element before the first frame is ready.
            # A 1px tile creates millions of native paint calls at high DPI.
            photo = tk.PhotoImage(master=self.root, width=32, height=32)
            photo.put('#ffffff', to=(0, 0, 32, 32))
            states = {}
            if kind == 'TButton':
                for state in ('disabled', 'pressed', 'active', 'focus', 'selected'):
                    variant = tk.PhotoImage(master=self.root, width=32, height=32)
                    variant.put('#ffffff', to=(0, 0, 32, 32))
                    states[state] = variant
                self.button_states[widget] = states
            self.style.element_create(element, 'image', str(photo),
                                      *((state, str(texture)) for state, texture in states.items()),
                                      width=1, height=1, sticky='nsew')
            if kind in ('TEntry', 'TSpinbox', 'TCombobox'):
                # Preserve native editing, arrow controls, selection and keyboard navigation.
                layout = self.style.layout(base)
                field = next(i for i, (part, _) in enumerate(layout) if part.endswith('.field'))
                layout[field] = (element, dict(layout[field][1], border=1))
                self.inputs.append(widget)
                if kind == 'TCombobox':
                    arrow = tk.PhotoImage(master=self.root, width=16, height=16)
                    for row in range(5):
                        arrow.put('#243047', to=(3 + row, 6 + row, 13 - row, 7 + row))
                    self.icons.append(arrow)
                    arrow_name = name + '.downarrow'
                    self.style.element_create(arrow_name, 'image', str(arrow), sticky='')
                    def replace_arrow(parts):
                        return [(arrow_name if part.endswith('.downarrow') else part,
                                 dict(options, **({'children': replace_arrow(options['children'])}
                                                  if 'children' in options else {}))) for part, options in parts]
                    layout = replace_arrow(layout)
                    # The image covers the arrow area too. Native clam keeps
                    # the arrow outside the entry field, leaving a white block.
                    arrow_parts = [part for i, part in enumerate(layout) if i != field]
                    arrow_parts.extend(layout[field][1].get('children', []))
                    layout = [(element, {'sticky': 'nswe', 'children': arrow_parts})]
            elif kind == 'TButton':
                layout = self.style.layout(base)
                # Border elements draw after their children. A full image in
                # that role covers the button's text, unlike a native outline.
                layout[0] = (element, {key: value for key, value in layout[0][1].items()
                                      if key != 'border'})
            elif kind == 'TCheckbutton':
                layout = [(element, {'sticky': 'nswe', 'children': self.style.layout(base)})]
            elif kind == 'TLabel':
                layout = [(element, {'sticky': 'nswe', 'children': [
                    ('Label.padding', {'sticky': 'nswe', 'children': [
                        ('Label.label', {'sticky': 'nswe'})]})]})]
            else:
                layout = [(element, {'sticky': 'nswe'})]
            self.style.layout(name, layout)
            widget.configure(style=name)
            self.surfaces.append([widget, photo, None])
        for child in children:
            self._register(child)

    def _rect(self, widget):
        x = widget.winfo_rootx() - self.root.winfo_rootx()
        y = widget.winfo_rooty() - self.root.winfo_rooty()
        return (x, y, x + max(1, widget.winfo_width()), y + max(1, widget.winfo_height()))

    def layout_signature(self):
        widgets = [widget for widget, _, _ in self.backdrops + self.surfaces]
        # A combobox popup is owned by Tcl and has no Python widget object.
        return (str(self.root.tk.call('focus')), tuple((str(widget), self._rect(widget))
                for widget in widgets if widget.winfo_ismapped()))

    def paint(self, frame):
        rectangles = [(self._rect(widget), opacity) for widget, opacity in self.panels]
        rectangles.extend((self._rect(widget), .70) for widget in self.inputs if widget.winfo_ismapped())
        key = (frame.size, tuple(rectangles))
        if key != self.mask_key:
            self.mask_key = key
            self.mask = Image.new('L', frame.size, 22)
            draw = ImageDraw.Draw(self.mask)
            for rect, opacity in rectangles:
                draw.rounded_rectangle(rect, radius=10, fill=round(255 * opacity))
        picture = Image.composite(Image.new('RGB', frame.size, 'white'), frame, self.mask)
        draw = ImageDraw.Draw(picture)
        focus = str(self.root.tk.call('focus'))
        for widget in self.inputs:
            if widget.winfo_ismapped():
                x, y, right, bottom = self._rect(widget)
                draw.rectangle((x, y, right - 1, bottom - 1),
                               outline='#994b65' if focus == str(widget) else '#9ba7b9')
        for widget in self.button_states:
            if widget.winfo_ismapped():
                x, y, right, bottom = self._rect(widget)
                draw.rectangle((x, y, right - 1, bottom - 1), outline='#a8afbb')
        for surface in self.backdrops:
            widget, tiles, old_key = surface
            if not widget.winfo_ismapped():
                continue
            bounds = self._rect(widget)
            children = tuple(self._rect(child) for child in widget.winfo_children()
                             if child not in self.decorations and child.winfo_ismapped())
            key = (bounds, children)
            if key != old_key:
                regions = [bounds]
                for cover in children:
                    regions = self._subtract(regions, cover)
                while len(tiles) < len(regions):
                    label = tk.Label(widget, borderwidth=0, highlightthickness=0, bg='white')
                    label.bindtags((str(label), 'Label', 'all'))
                    self.decorations.add(label)
                    tiles.append([label, None, None])
                for i, (label, _, _) in enumerate(tiles):
                    if i < len(regions):
                        x, y, r, b = regions[i]
                        label.place(x=x - bounds[0], y=y - bounds[1], width=r - x, height=b - y,
                                    bordermode='outside')
                        label.lower()
                        tiles[i][2] = (x, y, r, b)
                    else:
                        label.place_forget()
                        tiles[i][1:] = [None, None]
                surface[2] = key
            for tile in tiles:
                label, _, region = tile
                if region is not None:
                    # Paint only the exposed area, never the pixels hidden under
                    # another panel. Upload before attaching to a window.
                    photo = ImageTk.PhotoImage(picture.crop(region), master=self.root)
                    label.configure(image=photo)
                    tile[1] = photo
        self.background_photo = ImageTk.PhotoImage(picture, master=self.root)
        for surface in self.surfaces:
            widget, photo, _ = surface
            if not widget.winfo_ismapped():
                continue
            rect = self._rect(widget)
            x, y, right, bottom = rect
            width, height = right - x, bottom - y
            if (photo.width(), photo.height()) != (width, height):
                photo.configure(width=width, height=height)
            left, top = max(0, x), max(0, y)
            right, bottom = min(picture.width, right), min(picture.height, bottom)
            if right > left and bottom > top:
                self.root.tk.call(str(photo), 'copy', str(self.background_photo),
                                  '-from', left, top, right, bottom, '-to', left - x, top - y,
                                  '-compositingrule', 'set')
            if widget in self.button_states:
                crop = picture.crop(rect)
                for state, variant in self.button_states[widget].items():
                    overlay = crop.copy()
                    if state in ('pressed', 'active', 'selected'):
                        overlay = Image.blend(overlay, Image.new('RGB', overlay.size, '#ead5df'),
                                              .18 if state == 'pressed' else .08)
                    if state in ('focus', 'selected'):
                        ImageDraw.Draw(overlay).rectangle((1, 1, width - 2, height - 2), outline='#994b65', width=2)
                    buffer = ImageTk.PhotoImage(overlay, master=self.root)
                    variant.configure(width=width, height=height)
                    self.root.tk.call(str(variant), 'copy', str(buffer), '-compositingrule', 'set')
            # ttk image elements do not subscribe to PhotoImage updates.
            widget.event_generate('<Expose>')

    @staticmethod
    def _subtract(rectangles, cover):
        result = []
        for x, y, r, b in rectangles:
            left, top, right, bottom = max(x, cover[0]), max(y, cover[1]), min(r, cover[2]), min(b, cover[3])
            if left >= right or top >= bottom:
                result.append((x, y, r, b))
            else:
                result.extend(rect for rect in ((x, y, r, top), (x, bottom, r, b),
                                               (x, top, left, bottom), (right, top, r, bottom))
                              if rect[0] < rect[2] and rect[1] < rect[3])
        return result

    def close(self):
        self.surfaces.clear()
        self.backdrops.clear()
        self.decorations.clear()
        self.button_states.clear()
        self.icons.clear()
        self.background_photo = None
        self.mask = None
