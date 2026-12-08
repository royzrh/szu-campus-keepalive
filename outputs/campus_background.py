"""Bounded image loading and a Tk-clock crossfade, independent of networking."""
from __future__ import annotations

from collections import OrderedDict
import math
from pathlib import Path
import time

from PIL import Image, ImageOps


ASSET_DIR = Path(__file__).resolve().parent / 'assets' / 'backgrounds'


class BackgroundSlideshow:
    def __init__(self, root, asset_dir, on_frame, interval_seconds=15.0,
                 transition_seconds=2.0, *, clock=time.monotonic):
        self.root, self.on_frame, self.clock = root, on_frame, clock
        self.paths = sorted(path for path in Path(asset_dir).glob('*')
                            if path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'))
        self.interval = self.valid_interval(interval_seconds)
        self.duration = max(0.1, min(float(transition_seconds), self.interval / 2))
        self.size, self.index, self.target = (1, 1), 0, None
        self.started = None
        self.deadline = clock() + self.interval
        self.paused_at = None
        self.closed, self.token = False, None
        self.cache, self.sources, self.invalid = OrderedDict(), OrderedDict(), set()
        self.blend_from = None
        self.frame = Image.new('RGB', self.size, '#f6f7fa')

    @staticmethod
    def valid_interval(value):
        try:
            seconds = float(value)
        except (ValueError, TypeError):
            raise ValueError('换图间隔请输入 5～3600 秒。') from None
        if not math.isfinite(seconds) or not 5 <= seconds <= 3600:
            raise ValueError('换图间隔请输入 5～3600 秒。')
        return seconds

    @property
    def title(self):
        if not self.paths:
            return '未找到背景图片'
        index = self.target if self.target is not None else self.index
        return f'{index + 1} / {len(self.paths)}  {self.paths[index].stem}'

    def _image(self, index):
        if not self.paths or index in self.invalid:
            return None
        key = (index, self.size)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        try:
            if index not in self.sources:
                with Image.open(self.paths[index]) as opened:
                    image = ImageOps.exif_transpose(opened).convert('RGB')
                    image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
                self.sources[index] = image
            self.sources.move_to_end(index)
            while len(self.sources) > 2:
                self.sources.popitem(last=False)
            image = self.sources[index]
            center = (0.5, 0.25 if image.height > image.width * 1.1 else 0.4)
            image = ImageOps.fit(image, self.size, Image.Resampling.BILINEAR, centering=center)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            self.invalid.add(index)
            return None
        self.cache[key] = image
        while len(self.cache) > 2:
            self.cache.popitem(last=False)
        return image

    def _valid_index(self, start, direction=1):
        for offset in range(len(self.paths)):
            index = (start + direction * offset) % len(self.paths)
            if self._image(index) is not None:
                return index
        return None

    def _cancel(self):
        if self.token is not None:
            self.root.after_cancel(self.token)
            self.token = None

    def resize(self, width, height):
        if self.closed:
            return
        size = (max(1, int(width)), max(1, int(height)))
        if self.size != size:
            self.size = size
            self.cache.clear()
        self._draw()
        self._schedule()

    def _draw(self):
        if self.closed:
            return
        valid = self._valid_index(self.index)
        if valid is None:
            self.frame = Image.new('RGB', self.size, '#f6f7fa')
        else:
            self.index = valid
            first = self.blend_from if self.blend_from is not None else self._image(self.index)
            if first.size != self.size:
                # Keep the captured source intact so a narrow window does not
                # permanently crop a reversed transition when enlarged again.
                first = ImageOps.fit(first, self.size, Image.Resampling.BILINEAR)
            if self.target is None:
                self.frame = first
            else:
                now = self.paused_at if self.paused_at is not None else self.clock()
                progress = min(1.0, max(0.0, (now - self.started) / self.duration))
                second = self._image(self.target)
                if second is None:
                    self.target, self.started, self.frame = None, None, first
                    self.blend_from = None
                elif progress >= 1:
                    self.index, self.target, self.started = self.target, None, None
                    self.frame = second
                    self.blend_from = None
                else:
                    alpha = (1 - math.cos(math.pi * progress)) / 2
                    self.frame = Image.blend(first, second, alpha)
        self.on_frame(self.frame)

    def _schedule(self):
        self._cancel()
        if self.closed or self.paused_at is not None or len(self.paths) - len(self.invalid) < 2:
            return
        delay = 50 if self.target is not None else max(1, math.ceil((self.deadline - self.clock()) * 1000))
        self.token = self.root.after(delay, self._tick)

    def _tick(self):
        self.token = None
        if self.closed or self.paused_at is not None:
            return
        now = self.clock()
        if self.target is None and now >= self.deadline:
            target = self._valid_index(self.index + 1)
            if target is not None and target != self.index:
                self.target, self.started = target, now
            self.deadline = now + self.interval
        self._draw()
        self._schedule()

    def _step(self, direction):
        if self.closed:
            return
        base = self.target if self.target is not None else self.index
        target = self._valid_index(base + direction, direction)
        if target is None:
            return
        if self.target is not None:
            # Continue from what is visible, even during rapid previous/next clicks.
            self.blend_from = self.frame.copy()
            self.index = self.target
        if self.paused_at is not None:
            self.index, self.target, self.started = target, None, None
            self.blend_from = None
            self.deadline = self.paused_at + self.interval
        else:
            self.target, self.started = target, self.clock()
            self.deadline = self.started + self.interval
        self._draw()
        self._schedule()

    def next(self):
        self._step(1)

    def previous(self):
        self._step(-1)

    def pause(self):
        if not self.closed and self.paused_at is None:
            self.paused_at = self.clock()
            self._cancel()

    def resume(self):
        if self.closed or self.paused_at is None:
            return
        elapsed = self.clock() - self.paused_at
        self.deadline += elapsed
        if self.started is not None:
            self.started += elapsed
        self.paused_at = None
        self._schedule()

    def set_interval(self, seconds):
        self.interval = self.valid_interval(seconds)
        self.deadline = (self.clock() if self.paused_at is None else self.paused_at) + self.interval
        self._schedule()

    def close(self):
        self._cancel()
        self.closed = True
        self.cache.clear()
        self.sources.clear()
        self.blend_from = None
