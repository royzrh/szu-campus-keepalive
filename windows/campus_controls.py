"""Shared Tk controls for both Windows versions."""
import math
from tkinter import ttk


class NumberStepper(ttk.Frame):
    """Editable number with full-size minus and plus buttons."""
    def __init__(self, parent, variable, minimum, maximum, step):
        super().__init__(parent, style='Page.TFrame')
        self.variable, self.minimum, self.maximum, self.step = variable, minimum, maximum, step
        self.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(self, textvariable=variable, width=8)
        self.entry.grid(row=0, column=0, sticky='nsew')
        self.minus = ttk.Button(self, text='−', width=3, style='Stepper.TButton', command=lambda: self.adjust(-1))
        self.minus.grid(row=0, column=1, sticky='ns', padx=(6, 3))
        self.plus = ttk.Button(self, text='+', width=3, style='Stepper.TButton', command=lambda: self.adjust(1))
        self.plus.grid(row=0, column=2, sticky='ns')

    def adjust(self, direction):
        try:
            value = float(self.variable.get())
            if not math.isfinite(value):
                raise ValueError
        except ValueError:
            self.entry.focus_set()
            self.entry.selection_range(0, 'end')
            return
        self.variable.set(f'{max(self.minimum, min(self.maximum, value + direction * self.step)):g}')
