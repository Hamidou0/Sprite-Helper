import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import cleanup_spritesheet as cleanup


LIGHT_CHECKER = (220, 220, 220, 255)
DARK_CHECKER = (180, 180, 180, 255)


def checkerboard(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size)
    pixels = background.load()
    block = 8
    for y in range(background.height):
        for x in range(background.width):
            pixels[x, y] = (
                LIGHT_CHECKER
                if ((x // block) + (y // block)) % 2 == 0
                else DARK_CHECKER
            )
    background.alpha_composite(rgba)
    return background


class SpriteCleanupGui:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Sprite Sheet Cleanup")
        self.input_path: Path | None = None
        self.raw_image: Image.Image | None = None
        self.preview_image: Image.Image | None = None
        self.preview_path: Path | None = None
        self.temp_dir = tempfile.TemporaryDirectory(prefix="sprite_cleanup_gui_")
        self.temp_root = Path(self.temp_dir.name)
        self.raw_zoom = 1
        self.preview_zoom = 1
        self.raw_scale = 1.0
        self.preview_scale = 1.0

        self.columns = tk.StringVar(value="8")
        self.rows = tk.StringVar(value="8")
        self.mode = tk.StringVar(value="diamonds")
        self.target = tk.StringVar(value="32x16")
        self.prop_width = tk.StringVar(value="128")
        self.prop_height = tk.StringVar(value="128")
        self.alpha_threshold = tk.StringVar(value="128")
        self.empty_threshold = tk.StringVar(value="0.01")
        self.apply_mask = tk.BooleanVar(value=False)
        self.edge_cleanup = tk.BooleanVar(value=False)
        self.mask_only = tk.BooleanVar(value=False)
        self.mask_approved = tk.BooleanVar(value=False)
        self.edge_touchup = tk.BooleanVar(value=False)
        self.edge_sprites = tk.StringVar(value="all")
        self.covered_red = tk.DoubleVar(value=0)
        self.covered_green = tk.DoubleVar(value=0)
        self.covered_blue = tk.DoubleVar(value=0)
        self.covered_grayscale = tk.DoubleVar(value=0)
        self.covered_contrast = tk.DoubleVar(value=0)

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        controls = ttk.Frame(self.root, padding=8)
        controls.grid(row=0, column=0, rowspan=2, sticky="ns")

        ttk.Button(controls, text="Load Sprite Sheet", command=self.load_input).grid(
            row=0, column=0, columnspan=2, sticky="ew"
        )
        self.input_label = ttk.Label(controls, text="No file loaded", wraplength=220)
        self.input_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 8))

        def numeric_row(label: str, variable: tk.StringVar, row: int) -> None:
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w")
            ttk.Entry(controls, textvariable=variable, width=10).grid(row=row, column=1)

        numeric_row("Columns", self.columns, 2)
        numeric_row("Rows", self.rows, 3)
        numeric_row("Prop width", self.prop_width, 6)
        numeric_row("Prop height", self.prop_height, 7)
        numeric_row("Alpha threshold", self.alpha_threshold, 8)
        numeric_row("Empty threshold", self.empty_threshold, 9)

        ttk.Label(
            controls,
            text="Alpha: keep alpha >= threshold (0-255).\nEmpty: source coverage warning fraction (0-1).",
            wraplength=220,
            justify="left",
        ).grid(row=10, column=0, columnspan=2, sticky="w", pady=(2, 6))

        ttk.Label(controls, text="Mode").grid(row=11, column=0, sticky="w")
        ttk.Radiobutton(controls, text="Diamonds", variable=self.mode, value="diamonds").grid(
            row=11, column=1, sticky="w"
        )
        ttk.Radiobutton(controls, text="Props", variable=self.mode, value="props").grid(
            row=12, column=1, sticky="w"
        )
        ttk.Label(controls, text="Preview target").grid(row=13, column=0, sticky="w")
        ttk.Combobox(
            controls, textvariable=self.target, values=("32x16", "64x32", "128x64"),
            state="readonly", width=9
        ).grid(row=13, column=1)

        ttk.Checkbutton(controls, text="Apply diamond mask", variable=self.apply_mask).grid(
            row=14, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(controls, text="Diamond edge cleanup", variable=self.edge_cleanup).grid(
            row=15, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(controls, text="Diamond mask only", variable=self.mask_only).grid(
            row=16, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(controls, text="Diamond mask approved", variable=self.mask_approved).grid(
            row=17, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(
            controls,
            text="Diamond edge touch-up",
            variable=self.edge_touchup,
        ).grid(row=18, column=0, columnspan=2, sticky="w")
        ttk.Label(controls, text="Sprites (all or 0,2-4)").grid(row=19, column=0, columnspan=2, sticky="w")
        ttk.Entry(controls, textvariable=self.edge_sprites, width=22).grid(
            row=20, column=0, columnspan=2, sticky="ew"
        )
        ttk.Label(controls, text="Edge R offset").grid(row=21, column=0, sticky="w")
        ttk.Scale(controls, variable=self.covered_red, from_=255, to=-255, orient="horizontal").grid(row=21, column=1)
        ttk.Label(controls, text="Edge G offset").grid(row=22, column=0, sticky="w")
        ttk.Scale(controls, variable=self.covered_green, from_=255, to=-255, orient="horizontal").grid(row=22, column=1)
        ttk.Label(controls, text="Edge B offset").grid(row=23, column=0, sticky="w")
        ttk.Scale(controls, variable=self.covered_blue, from_=255, to=-255, orient="horizontal").grid(row=23, column=1)
        ttk.Label(controls, text="Edge grayscale").grid(row=24, column=0, sticky="w")
        ttk.Scale(controls, variable=self.covered_grayscale, from_=0, to=255, orient="horizontal").grid(row=24, column=1)
        ttk.Label(controls, text="Edge contrast").grid(row=25, column=0, sticky="w")
        ttk.Scale(controls, variable=self.covered_contrast, from_=0, to=255, orient="horizontal").grid(row=25, column=1)
        ttk.Label(controls, text="0 = no modification").grid(row=26, column=0, columnspan=2, sticky="w")

        ttk.Button(controls, text="Generate Preview", command=self.generate_preview).grid(
            row=27, column=0, columnspan=2, sticky="ew", pady=(8, 2)
        )
        ttk.Button(controls, text="Approve and Save", command=self.approve_and_save).grid(
            row=28, column=0, columnspan=2, sticky="ew"
        )

        viewers = ttk.Frame(self.root, padding=8)
        viewers.grid(row=0, column=1, sticky="nsew")
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        raw_zoom_controls = ttk.Frame(viewers)
        raw_zoom_controls.grid(row=0, column=0, sticky="w")
        ttk.Button(raw_zoom_controls, text="-", width=3, command=lambda: self.set_zoom("raw", -1)).grid(row=0, column=0)
        ttk.Button(raw_zoom_controls, text="+", width=3, command=lambda: self.set_zoom("raw", 1)).grid(row=0, column=1)
        self.raw_zoom_label = ttk.Label(raw_zoom_controls, text="Raw: Fit")
        self.raw_zoom_label.grid(row=0, column=2, padx=8)

        preview_zoom_controls = ttk.Frame(viewers)
        preview_zoom_controls.grid(row=0, column=1, sticky="w")
        ttk.Button(preview_zoom_controls, text="-", width=3, command=lambda: self.set_zoom("preview", -1)).grid(row=0, column=0)
        ttk.Button(preview_zoom_controls, text="+", width=3, command=lambda: self.set_zoom("preview", 1)).grid(row=0, column=1)
        self.preview_zoom_label = ttk.Label(preview_zoom_controls, text="Expected: Fit")
        self.preview_zoom_label.grid(row=0, column=2, padx=8)
        ttk.Label(viewers, text="Raw sprite sheet").grid(row=1, column=0)
        ttk.Label(viewers, text="Expected modified sprite sheet").grid(row=1, column=1)

        self.raw_canvas = tk.Canvas(viewers, width=520, height=520, background="#666")
        self.expected_canvas = tk.Canvas(viewers, width=520, height=520, background="#666")
        raw_scroll_y = ttk.Scrollbar(viewers, orient="vertical", command=self.raw_canvas.yview)
        raw_scroll_x = ttk.Scrollbar(viewers, orient="horizontal", command=self.raw_canvas.xview)
        preview_scroll_y = ttk.Scrollbar(viewers, orient="vertical", command=self.expected_canvas.yview)
        preview_scroll_x = ttk.Scrollbar(viewers, orient="horizontal", command=self.expected_canvas.xview)
        self.raw_canvas.configure(xscrollcommand=raw_scroll_x.set, yscrollcommand=raw_scroll_y.set)
        self.expected_canvas.configure(xscrollcommand=preview_scroll_x.set, yscrollcommand=preview_scroll_y.set)

        self.raw_canvas.grid(row=2, column=0, sticky="nsew")
        raw_scroll_y.grid(row=2, column=0, sticky="nse")
        raw_scroll_x.grid(row=3, column=0, sticky="ew")
        self.expected_canvas.grid(row=2, column=1, sticky="nsew")
        preview_scroll_y.grid(row=2, column=1, sticky="nse")
        preview_scroll_x.grid(row=3, column=1, sticky="ew")
        viewers.columnconfigure(0, weight=1)
        viewers.columnconfigure(1, weight=1)

        self.raw_coordinate_label = ttk.Label(viewers, text="Raw cursor pixel: -, -")
        self.raw_coordinate_label.grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.preview_coordinate_label = ttk.Label(viewers, text="Expected cursor pixel: -, -")
        self.preview_coordinate_label.grid(row=4, column=1, sticky="w", pady=(8, 0))
        self.status = ttk.Label(viewers, text="Load a sprite sheet to begin.")
        self.status.grid(row=5, column=0, columnspan=2, sticky="w")

        self.raw_canvas.bind("<Motion>", lambda event: self.cursor_position(event, "raw"))
        self.expected_canvas.bind("<Motion>", lambda event: self.cursor_position(event, "preview"))
        self.raw_canvas.bind("<MouseWheel>", lambda event: self.wheel_zoom(event, "raw"))
        self.expected_canvas.bind("<MouseWheel>", lambda event: self.wheel_zoom(event, "preview"))

    def load_input(self) -> None:
        filename = filedialog.askopenfilename(
            title="Select sprite sheet",
            filetypes=(("PNG images", "*.png"), ("All images", "*.*")),
        )
        if not filename:
            return
        try:
            image = Image.open(filename).convert("RGBA")
        except Exception as exc:
            messagebox.showerror("Load failed", str(exc))
            return
        self.input_path = Path(filename)
        self.raw_image = image
        self.input_label.config(text=str(self.input_path))
        self.render_canvases()
        self.status.config(text=f"Loaded {image.width}x{image.height}")

    def set_zoom(self, viewer: str, delta: int) -> None:
        if viewer == "raw":
            self.raw_zoom = min(16, max(1, self.raw_zoom + delta))
            self.raw_zoom_label.config(
                text="Raw: Fit" if self.raw_zoom == 1 else f"Raw: {self.raw_zoom}x fit"
            )
        else:
            self.preview_zoom = min(16, max(1, self.preview_zoom + delta))
            self.preview_zoom_label.config(
                text="Expected: Fit" if self.preview_zoom == 1 else f"Expected: {self.preview_zoom}x fit"
            )
        self.render_canvases()

    def wheel_zoom(self, event: tk.Event, viewer: str) -> None:
        self.set_zoom(viewer, 1 if event.delta > 0 else -1)

    def fit_scale(self, image: Image.Image) -> float:
        return min(520 / image.width, 520 / image.height)

    def render_canvases(self) -> None:
        if self.raw_image is not None:
            self.raw_scale = self.fit_scale(self.raw_image) * self.raw_zoom
            self._show_image(self.raw_canvas, self.raw_image, self.raw_scale)
        if self.preview_image is not None:
            self.preview_scale = self.fit_scale(self.preview_image) * self.preview_zoom
            self._show_image(self.expected_canvas, self.preview_image, self.preview_scale)

    def _show_image(self, canvas: tk.Canvas, image: Image.Image, scale: float) -> None:
        displayed_size = (
            max(1, round(image.width * scale)),
            max(1, round(image.height * scale)),
        )
        displayed = checkerboard(image).resize(displayed_size, Image.Resampling.NEAREST)
        photo = ImageTk.PhotoImage(displayed)
        canvas.delete("all")
        canvas.create_image(0, 0, anchor="nw", image=photo)
        canvas.image = photo
        canvas.configure(scrollregion=(0, 0, displayed.width, displayed.height))

    def cursor_position(self, event: tk.Event, viewer: str) -> None:
        canvas = self.raw_canvas if viewer == "raw" else self.expected_canvas
        image = self.raw_image if viewer == "raw" else self.preview_image
        scale = self.raw_scale if viewer == "raw" else self.preview_scale
        if image is None or scale <= 0:
            return
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)
        x = int(canvas_x / scale)
        y = int(canvas_y / scale)
        if 0 <= x < image.width and 0 <= y < image.height:
            if viewer == "raw":
                self.raw_coordinate_label.config(text=f"Raw cursor pixel: {x},{y}")
            else:
                self.preview_coordinate_label.config(text=f"Expected cursor pixel: {x},{y}")

    def parse_sprite_indices(self, text: str, count: int) -> set[int]:
        text = text.strip().lower()
        if text in ("", "all", "*"):
            return set(range(count))
        indices: set[int] = set()
        for part in text.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                start_text, end_text = (value.strip() for value in part.split("-", 1))
                start = int(start_text)
                end = int(end_text)
                if start > end:
                    raise ValueError(f"Invalid range: {part}")
                indices.update(range(start, end + 1))
            else:
                indices.add(int(part))
        invalid = sorted(index for index in indices if index < 0 or index >= count)
        if invalid:
            raise ValueError(f"Sprite index out of range: {invalid[0]}")
        return indices

    def generate_preview(self) -> None:
        if self.input_path is None or self.raw_image is None:
            messagebox.showwarning("Missing input", "Load a sprite sheet first.")
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            alpha_threshold = int(self.alpha_threshold.get())
            prop_width = int(self.prop_width.get())
            prop_height = int(self.prop_height.get())
            target_width, target_height = map(int, self.target.get().split("x"))
        except ValueError as exc:
            messagebox.showerror("Invalid option", str(exc))
            return
        if columns < 1 or rows < 1:
            messagebox.showerror("Invalid option", "Columns and rows must be positive.")
            return

        cells = cleanup.extract_grid(self.raw_image, columns, rows)
        if self.mask_only.get():
            preview = cleanup.mask_sheet(columns, rows, target_width, target_height)
        elif self.mode.get() == "diamonds":
            processed = [
                cleanup.normalize_diamond(
                    cell, target_width, target_height, alpha_threshold,
                    self.apply_mask.get(), self.edge_cleanup.get()
                )
                for cell in cells
            ]
            preview = Image.new("RGBA", (columns * target_width, rows * target_height), (0, 0, 0, 0))
            for index, sprite in enumerate(processed):
                row, column = divmod(index, columns)
                preview.paste(sprite, (column * target_width, row * target_height))
            if self.edge_touchup.get():
                try:
                    sprite_indices = self.parse_sprite_indices(
                        self.edge_sprites.get(),
                        columns * rows,
                    )
                except ValueError as exc:
                    messagebox.showerror("Invalid sprite selection", str(exc))
                    return
                preview = cleanup.tone_diamond_edges(
                    preview,
                    columns,
                    rows,
                    target_width,
                    target_height,
                    int(self.covered_red.get()),
                    int(self.covered_green.get()),
                    int(self.covered_blue.get()),
                    int(self.covered_grayscale.get()),
                    int(self.covered_contrast.get()),
                    sprite_indices,
                )
        else:
            processed = [
                cleanup.normalize_prop(cell, prop_width, prop_height, alpha_threshold)
                for cell in cells
            ]
            preview = Image.new("RGBA", (columns * prop_width, rows * prop_height), (0, 0, 0, 0))
            for index, sprite in enumerate(processed):
                row, column = divmod(index, columns)
                preview.paste(sprite, (column * prop_width, row * prop_height))

        preview_path = self.temp_root / f"{self.input_path.stem}_preview.png"
        preview.save(preview_path)
        self.preview_image = preview
        self.preview_path = preview_path
        self.render_canvases()
        self.status.config(text=f"Temporary preview: {preview_path}")

    def approve_and_save(self) -> None:
        if self.preview_path is None or self.preview_image is None or self.input_path is None:
            messagebox.showwarning("Nothing to approve", "Generate a preview first.")
            return
        if self.edge_cleanup.get() and not self.mask_approved.get():
            messagebox.showwarning("Mask approval required", "Approve the diamond mask before saving.")
            return

        base = self.input_path.parent
        if self.mask_only.get():
            destination_dir = base / "gui_masks"
            destination = destination_dir / f"{self.input_path.stem}_mask_{self.target.get()}.png"
        else:
            destination_dir = base / "gui_output"
            suffix = "_edgeclean" if self.edge_cleanup.get() else ""
            if self.mode.get() == "props":
                size = f"{int(self.prop_width.get())}x{int(self.prop_height.get())}"
            else:
                size = self.target.get()
            destination = destination_dir / f"{self.input_path.stem}{suffix}_{size}.png"

        destination_dir.mkdir(parents=True, exist_ok=True)
        self.preview_image.save(destination)

        if not self.mask_only.get():
            qa_dir = base / "gui_QA"
            qa_dir.mkdir(parents=True, exist_ok=True)
            qa_path = qa_dir / f"{destination.stem}.csv"
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            cells = cleanup.extract_grid(self.raw_image, columns, rows)
            qa_rows = []
            for index, source in enumerate(cells):
                row, column = divmod(index, columns)
                qa_rows.append({
                    "index": index,
                    "row": row,
                    "column": column,
                    "source_coverage": round(cleanup.alpha_coverage(source), 4),
                })
            cleanup.write_qa(qa_path, qa_rows)

        self.status.config(text=f"Approved and saved: {destination}")
        messagebox.showinfo("Saved", f"Approved output saved:\n{destination}")

    def _close(self) -> None:
        self.temp_dir.cleanup()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    SpriteCleanupGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
