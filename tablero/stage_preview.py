"""Pillow lighting preview and the Tk stage surface that displays it."""

import tkinter as tk
from tkinter import ttk
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageTk


@dataclass(frozen=True)
class Fixture:
    name: str
    ip: str
    position: tuple[int, int] | None


def uses_rgb(pilot):
    return all(channel in pilot for channel in "rgb")


def emitted_light(pilot):
    """Return the virtual bulb's display color and dimmer (0..1)."""
    level = float(pilot.get("dimming", 100)) / 100 if pilot.get("state") else 0
    level = max(0.0, min(1.0, level))
    if uses_rgb(pilot):
        rgb = tuple(max(0, min(255, int(pilot[channel]))) for channel in "rgb")
    else:
        # Display-space references for the warm, neutral, and cool white LEDs.
        stops = ((2200, (255, 176, 101)), (4000, (255, 226, 194)), (6500, (241, 248, 255)))
        kelvin = max(stops[0][0], min(stops[-1][0], int(pilot.get("temp", 4000))))
        for (low, start), (high, end) in zip(stops, stops[1:]):
            if kelvin <= high:
                rgb = tuple(round(a + (b - a) * (kelvin - low) / (high - low)) for a, b in zip(start, end))
                break
    return rgb, level


def _linear(channel):
    value = channel / 255
    return value / 12.92 if value < 0.04045 else ((value + 0.055) / 1.055) ** 2.4


_DISPLAY_CURVE = [
    round(255 * (12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055))
    for value in (i / 255 for i in range(256))
]


class StageRenderer:
    def __init__(self, width, height, rows, cols, fixtures):
        self.floor = Image.new("RGB", (width, height), (2, 3, 4))
        self.centers = {}
        self.beams = {}
        draw = ImageDraw.Draw(self.floor)
        step_x, step_y = width / (cols + 0.4), height / (rows + 0.4)
        origin_x, origin_y = step_x * 0.2, step_y * 0.2
        left, top = round(origin_x), round(origin_y)
        right, bottom = width - 1 - left, height - 1 - top
        draw.rectangle((left, top, right, bottom), fill=(3, 4, 5), outline=(9, 12, 14))
        for col in range(1, cols):
            x = round(origin_x + col * step_x)
            draw.line((x, top, x, bottom), fill=(6, 8, 10))
        for row in range(1, rows):
            y = round(origin_y + row * step_y)
            draw.line((left, y, right, y), fill=(6, 8, 10))

        radius = max(12, round(min(step_x, step_y) * 1.35))
        falloff = Image.radial_gradient("L").resize((radius * 2 + 1,) * 2, Image.Resampling.BILINEAR)
        # Pillow's radial gradient reaches 255 at a corner, not at the circle's edge.
        falloff = falloff.point([round(255 * max(0, 1 - value / 178) ** 2.1) for value in range(256)])
        for fixture in fixtures:
            if fixture.position is None:
                continue
            row, col = fixture.position
            x = round(origin_x + (col + 0.5) * step_x)
            y = round(origin_y + (row + 0.5) * step_y)
            self.centers[fixture.ip] = (x, y)
            start_x, start_y = x - radius, y - radius
            box = (max(0, start_x), max(0, start_y), min(width, x + radius + 1), min(height, y + radius + 1))
            mask = falloff.crop(tuple(value - origin for value, origin in zip(box, (start_x, start_y) * 2)))
            self.beams[fixture.ip] = box, mask

    def render(self, lights):
        frame = self.floor.copy()
        for ip, (box, mask) in self.beams.items():
            rgb, level = lights.get(ip, ((0, 0, 0), 0))
            if not level:
                continue
            # Add energy before display gamma so overlapping beams mix rather than cover one another.
            scales = [_linear(channel) * level for channel in rgb]
            channels = [mask.point([round(i * scale) for i in range(256)]) for scale in scales]
            beam = Image.merge("RGB", channels)
            frame.paste(ImageChops.add(frame.crop(box), beam), box)
        return frame.point(_DISPLAY_CURVE * 3)


class LampMeters(tk.Frame):
    WIDTH = 212
    ROW_HEIGHT = 27

    def __init__(self, parent, selection):
        super().__init__(parent, bg="#181d21")
        self.selection = selection
        self._fixtures = ()
        self._rows = {}
        self._shown = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        tk.Label(self, text="Brillo por l\u00e1mpara", bg="#181d21", fg="#d6e4eb",
                 font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w", padx=9, pady=(5, 4))
        self.canvas = tk.Canvas(self, bg="#181d21", width=self.WIDTH, height=128, highlightthickness=0, takefocus=False)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scroll.grid(row=1, column=1, sticky="ns")
        self.columnconfigure(1, minsize=self.scroll.winfo_reqwidth())
        self.canvas.configure(yscrollcommand=self._show_scroll)
        self.canvas.bind("<Configure>", lambda _event: self._rebuild())
        self.canvas.bind("<MouseWheel>", self._scroll_wheel)

    def _show_scroll(self, start, end):
        self.scroll.set(start, end)
        if float(start) == 0 and float(end) == 1:
            self.scroll.grid_remove()
        else:
            self.scroll.grid()

    def _scroll_wheel(self, event):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

    def set_fixtures(self, fixtures):
        self._fixtures = fixtures
        self._rebuild()

    def _rebuild(self):
        width = self.canvas.winfo_width()
        if width <= 1:
            width = self.WIDTH
        self._bar_left = 102
        self._bar_width = max(1, width - self._bar_left - 49)
        self.canvas.delete("all")
        self._rows.clear()
        self._shown.clear()
        for index, fixture in enumerate(self._fixtures):
            y = index * self.ROW_HEIGHT
            tag = f"meter:{index}"
            background = self.canvas.create_rectangle(0, y, width, y + self.ROW_HEIGHT, width=0, tags=(tag,))
            name = fixture.name if len(fixture.name) <= 5 else fixture.name[:4] + "\u2026"
            self.canvas.create_text(9, y + 13, anchor="w", text=name, fill="#e3edf2",
                                    font=("Consolas", 10, "bold"), tags=(tag,))
            mode_text = self.canvas.create_text(53, y + 13, anchor="w", font=("Segoe UI", 9), tags=(tag,))
            self.canvas.create_rectangle(self._bar_left, y + 9, self._bar_left + self._bar_width, y + 18,
                                         width=0, fill="#333d42", tags=(tag,))
            bar = self.canvas.create_rectangle(0, 0, 0, 0, width=0, tags=(tag,))
            percent_text = self.canvas.create_text(width - 8, y + 13, anchor="e",
                                                   font=("Consolas", 10, "bold"), tags=(tag,))
            self._rows[fixture.ip] = (y, background, mode_text, bar, percent_text)
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event, value=fixture.name: self.selection.set(value))
        self.canvas.configure(scrollregion=(0, 0, width, len(self._fixtures) * self.ROW_HEIGHT),
                              yscrollincrement=self.ROW_HEIGHT)

    def update_fixture(self, fixture, level, colour, selected):
        percent = round(level * 100)
        reading = (percent, colour, selected)
        if self._shown.get(fixture.ip) == reading:
            return
        self._shown[fixture.ip] = reading
        y, background, mode_text, bar, percent_text = self._rows[fixture.ip]
        accent = "#77d8df" if colour else "#efca8b"
        self.canvas.itemconfigure(background, fill="#30434b" if selected else "#1b2226")
        self.canvas.itemconfigure(mode_text, text="Color" if colour else "Blanco",
                                  fill=accent if percent else "#a1aeb3")
        self.canvas.coords(bar, self._bar_left, y + 9, self._bar_left + self._bar_width * percent / 100, y + 18)
        self.canvas.itemconfigure(bar, state="normal" if percent else "hidden", fill=accent)
        self.canvas.itemconfigure(percent_text, text=f"{percent} %", fill="#ecf3f6" if percent else "#a1aeb3")


class StagePreview(tk.Frame):
    def __init__(self, parent, get_layout, get_pilots, open_controls):
        super().__init__(parent, bg="#202428")
        self.get_layout = get_layout
        self.get_pilots = get_pilots
        self._after_id = None
        self._layout = None
        self._render_key = None
        self._previous_frame = None
        self._levels = {}
        self._markers = {}
        self._photo = None
        self._selection = tk.StringVar(self)
        self._details = tk.StringVar(self)
        self._count = tk.StringVar(self)
        self._smooth = tk.BooleanVar(self, value=True)

        header = tk.Frame(self, bg="#202428")
        header.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(header, text="Simulaci\u00f3n", fg="#e3edf2", bg="#202428", font=("Segoe UI", 15, "bold")).pack(side="left")
        ttk.Button(header, text="Controles", command=open_controls).pack(side="right")
        ttk.Checkbutton(header, text="Suavizar brillo", variable=self._smooth).pack(side="right", padx=10)

        self.body = tk.Frame(self, bg="#202428")
        self.body.pack(fill="both", expand=True, padx=12)
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self.body, bg="#111517", highlightthickness=0, width=300, height=260)
        self.meters = LampMeters(self.body, self._selection)
        self._compact = None
        self.body.bind("<Configure>", self._arrange_body)

        footer = tk.Frame(self, bg="#202428")
        footer.pack(fill="x", padx=12, pady=(7, 10))
        self._combo = ttk.Combobox(footer, width=8, state="readonly", textvariable=self._selection)
        self._combo.pack(side="left")
        tk.Label(footer, textvariable=self._details, bg="#202428", fg="#d6e4eb", font=("Consolas", 10)).pack(side="left", padx=8)
        tk.Label(footer, textvariable=self._count, bg="#202428", fg="#95a9b3").pack(side="right")

    def _arrange_body(self, event):
        compact = event.width < 505
        if compact == self._compact:
            return
        self._compact = compact
        if compact:
            self.canvas.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self.meters.grid(row=1, column=0, columnspan=2, sticky="ew", padx=0, pady=(6, 0))
        else:
            self.canvas.grid(row=0, column=0, columnspan=1, sticky="nsew")
            self.meters.grid(row=0, column=1, columnspan=1, sticky="ns", padx=(8, 0), pady=0)

    def start(self):
        if self._after_id is None:
            self._after_id = self.after(0, self._tick)

    def stop(self):
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None

    def _build_stage(self, rows, cols, fixtures, width, height):
        aspect = min(2.15, max(1.0, cols / rows))
        frame_width = min(width, round(height * aspect))
        frame_height = min(height, round(frame_width / aspect))
        scale = min(1, 720 / frame_width, 480 / frame_height)
        render_width = max(1, round(frame_width * scale))
        render_height = max(1, round(frame_height * scale))
        self._renderer = StageRenderer(render_width, render_height, rows, cols, fixtures)
        self._display_size = (frame_width, frame_height)

        self.canvas.delete("all")
        self._markers.clear()
        self._photo = None
        x0, y0 = (width - frame_width) // 2, (height - frame_height) // 2
        self._image_item = self.canvas.create_image(x0, y0, anchor="nw")
        if not self._renderer.centers:
            self.canvas.create_text(width // 2, height // 2, text="No hay l\u00e1mparas ubicadas", fill="#afc0c9", font=("Segoe UI", 12))
        for fixture in fixtures:
            if fixture.ip not in self._renderer.centers:
                continue
            x, y = self._renderer.centers[fixture.ip]
            x, y = x0 + x / scale, y0 + y / scale
            tag = f"fixture:{fixture.name}"
            marker = self.canvas.create_oval(x - 10, y - 10, x + 10, y + 10, width=2, tags=(tag,))
            self.canvas.create_rectangle(x - 17, y + 13, x + 17, y + 31, fill="#111517", width=0, tags=(tag,))
            self.canvas.create_text(x, y + 22, text=fixture.name, fill="#e1edf2", font=("Segoe UI", 9, "bold"), tags=(tag,))
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event, name=fixture.name: self._selection.set(name))
            self._markers[fixture.ip] = marker

    def _tick(self):
        self._after_id = self.after(33, self._tick)
        rows, cols, fixtures = self.get_layout()
        layout = rows, cols, fixtures
        if layout != self._layout:
            self._layout = layout
            names = tuple(fixture.name for fixture in fixtures)
            self._combo.configure(values=names)
            self.meters.set_fixtures(fixtures)
            if self._selection.get() not in names:
                self._selection.set(names[0] if names else "")

        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width >= 64 and height >= 64:
            key = layout, width, height
            if key != self._render_key:
                self._build_stage(rows, cols, fixtures, width, height)
                self._render_key = key
                self._previous_frame = None
        self._refresh(fixtures, render_stage=width >= 64 and height >= 64)

    def _refresh(self, fixtures, render_stage):
        pilots = self.get_pilots()
        frame = {}
        selected = self._selection.get()
        lit = 0
        unplaced = 0
        for fixture in fixtures:
            pilot = pilots.get(fixture.ip, {})
            rgb, level = emitted_light(pilot)
            colour = uses_rgb(pilot)
            lit += bool(level)
            unplaced += fixture.position is None
            is_selected = fixture.name == selected
            self.meters.update_fixture(fixture, level, colour, is_selected)
            if is_selected:
                color = "#%02X%02X%02X" % rgb if colour else f'{pilot.get("temp", 4000)} K'
                location = " | Sin ubicar" if fixture.position is None else ""
                self._details.set(f"{round(level * 100):3d}%  {color}{location}" if level else f"Apagada{location}")
            previous = self._levels.get(fixture.ip, level)
            visible_level = previous + 0.28 * (level - previous) if self._smooth.get() else level
            if abs(level - visible_level) < 0.008:
                visible_level = level
            self._levels[fixture.ip] = visible_level
            if not render_stage or fixture.ip not in self._markers:
                continue
            frame[fixture.ip] = rgb, round(visible_level, 2)
            die_color = tuple(round(channel * visible_level ** 0.42) for channel in rgb)
            self.canvas.itemconfigure(
                self._markers[fixture.ip],
                fill="#%02x%02x%02x" % die_color if visible_level else "#20282c",
                outline="#f1c570" if is_selected else "#5e737c",
            )
        self._count.set(f"{lit}/{len(fixtures)} encendidas" + (f"  |  {unplaced} sin ubicar" if unplaced else ""))
        if render_stage and frame != self._previous_frame:
            image = self._renderer.render(frame)
            if image.size != self._display_size:
                image = image.resize(self._display_size, Image.Resampling.BILINEAR)
            if self._photo is None:
                self._photo = ImageTk.PhotoImage(image, master=self.canvas)
                self.canvas.itemconfigure(self._image_item, image=self._photo)
            else:
                self._photo.paste(image)
            self._previous_frame = frame
