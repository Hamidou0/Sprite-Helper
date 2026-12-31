import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

import cleanup_spritesheet as cleanup


LIGHT_CHECKER = (220, 220, 220, 255)
DARK_CHECKER = (180, 180, 180, 255)


def parse_preview_target(text: str) -> tuple[int, int]:
    normalized = text.strip().lower().replace(" ", "")
    parts = normalized.split("x")
    if len(parts) != 2:
        raise ValueError("Preview target must use WxH, for example 100x50.")
    width = int(parts[0])
    height = int(parts[1])
    if width < 1 or height < 1:
        raise ValueError("Preview target dimensions must be positive.")
    return width, height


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
        self.base_preview_image: Image.Image | None = None
        self.preview_path: Path | None = None
        self.temp_dir = tempfile.TemporaryDirectory(prefix="sprite_cleanup_gui_")
        self.temp_root = Path(self.temp_dir.name)
        self.raw_zoom = 1
        self.preview_zoom = 1
        self.raw_scale = 1.0
        self.preview_scale = 1.0
        self.touchup_entry_vars: dict[str, tk.StringVar] = {}

        self.columns = tk.StringVar(value="8")
        self.rows = tk.StringVar(value="8")
        self.mode = tk.StringVar(value="diamonds")
        self.target = tk.StringVar(value="32x16")
        self.output_format = tk.StringVar(value="PNG")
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
        self.show_diamond_mask_overlay = tk.BooleanVar(value=False)
        self.show_sprite_box_overlay = tk.BooleanVar(value=False)
        self.shift_x = tk.IntVar(value=0)
        self.shift_y = tk.IntVar(value=0)
        self.shift_x_field = tk.StringVar(value="0")
        self.shift_y_field = tk.StringVar(value="0")
        self.shift_sprites = tk.StringVar(value="all")
        self.trim_enabled = tk.BooleanVar(value=False)
        self.trim_axis = tk.StringVar(value="vertical")
        self.trim_side = tk.StringVar(value="left")
        self.trim_point = tk.StringVar(value="bottom")
        self.trim_sprites = tk.StringVar(value="all")
        self.trim_stretch = tk.BooleanVar(value=True)
        self.trim_copy_width_delta = tk.StringVar(value="0")
        self.trim_copy_offset_x = tk.StringVar(value="0")
        self.trim_copy_offset_y = tk.StringVar(value="0")
        self.raw_enlarge_percent = tk.StringVar(value="10")
        self.raw_enlarge_sprites = tk.StringVar(value="all")
        self.covered_red = tk.DoubleVar(value=0)
        self.covered_green = tk.DoubleVar(value=0)
        self.covered_blue = tk.DoubleVar(value=0)
        self.covered_grayscale = tk.DoubleVar(value=0)
        self.covered_contrast = tk.DoubleVar(value=0)
        self.map_sprite_index = tk.StringVar(value="0")
        self.map_sprite_width = tk.StringVar(value="")
        self.map_sprite_height = tk.StringVar(value="")
        self.target_edges = tk.BooleanVar(value=True)
        self.target_interior = tk.BooleanVar(value=False)
        self.quadrant_ul = tk.BooleanVar(value=True)
        self.quadrant_ur = tk.BooleanVar(value=True)
        self.quadrant_ll = tk.BooleanVar(value=True)
        self.quadrant_lr = tk.BooleanVar(value=True)

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self) -> None:
        main_pane = tk.PanedWindow(
            self.root,
            orient="horizontal",
            sashwidth=8,
            sashrelief="raised",
        )
        main_pane.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.root.rowconfigure(0, weight=1)
        self.root.columnconfigure(0, weight=1)

        controls_container = ttk.Frame(self.root)
        options_group = tk.StringVar(value="All")
        ttk.Label(controls_container, text="Show options").grid(row=0, column=0, sticky="w")
        ttk.Combobox(
            controls_container,
            textvariable=options_group,
            values=("All", "General", "Diamonds", "Touch-up", "Overlays", "Shift", "Trim", "Raw enlarge", "Map"),
            state="readonly",
            width=14,
        ).grid(row=0, column=1, sticky="w")
        controls_canvas = tk.Canvas(
            controls_container,
            width=260,
            highlightthickness=0,
        )
        controls_scroll = ttk.Scrollbar(
            controls_container,
            orient="vertical",
            command=controls_canvas.yview,
        )
        controls_canvas.configure(yscrollcommand=controls_scroll.set)
        controls_canvas.grid(row=1, column=0, sticky="ns")
        controls_scroll.grid(row=1, column=1, sticky="ns")
        controls_container.rowconfigure(1, weight=1)

        controls = ttk.Frame(controls_canvas, padding=8)
        controls_window = controls_canvas.create_window(
            (0, 0),
            window=controls,
            anchor="nw",
        )

        def update_controls_scrollregion(_event: tk.Event | None = None) -> None:
            controls_canvas.configure(scrollregion=controls_canvas.bbox("all"))

        def scroll_controls(event: tk.Event) -> None:
            controls_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        controls.bind("<Configure>", update_controls_scrollregion)
        controls_canvas.bind("<MouseWheel>", scroll_controls)
        controls.bind("<MouseWheel>", scroll_controls)

        def resize_controls_container(event: tk.Event) -> None:
            scrollbar_width = controls_scroll.winfo_reqwidth()
            canvas_width = max(1, event.width - scrollbar_width)
            controls_canvas.configure(width=canvas_width)
            controls_canvas.itemconfig(controls_window, width=canvas_width)
            update_controls_scrollregion()

        controls_container.bind("<Configure>", resize_controls_container)
        main_pane.add(controls_container, minsize=220)

        ttk.Button(controls, text="Load Sprite Sheet", command=self.load_input).grid(
            row=0, column=0, columnspan=2, sticky="ew"
        )
        self.input_label = ttk.Label(controls, text="No file loaded", wraplength=220)
        self.input_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 8))
        ttk.Label(controls, text="Save format").grid(row=4, column=0, sticky="w")
        ttk.Combobox(
            controls,
            textvariable=self.output_format,
            values=("PNG", "JPEG"),
            state="readonly",
            width=9,
        ).grid(row=4, column=1, sticky="w")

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
            controls,
            textvariable=self.target,
            values=("16x32", "32x16", "32x64", "64x32", "64x128", "128x64"),
            width=9,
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
        def slider_field(label: str, scale_var: tk.DoubleVar, row: int, low: int, high: int) -> None:
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w")
            entry_var = tk.StringVar(value=str(int(scale_var.get())))
            scale = ttk.Scale(
                controls,
                variable=scale_var,
                from_=low,
                to=high,
                orient="horizontal",
            )
            scale.grid(row=row, column=1, sticky="ew")
            entry = ttk.Entry(controls, textvariable=entry_var, width=6)
            entry.grid(row=row, column=2)
            self.touchup_entry_vars[label] = entry_var
            def scale_command(value: str) -> None:
                entry_var.set(str(int(round(float(value)))))
            scale.configure(command=scale_command)
            def entry_changed(*_args: object) -> None:
                try:
                    value = int(entry_var.get())
                    scale_var.set(max(low, min(high, value)))
                except (TypeError, ValueError):
                    pass
            entry_var.trace_add("write", entry_changed)

        controls.columnconfigure(1, weight=1)
        slider_field("R offset", self.covered_red, 21, -255, 255)
        slider_field("G offset", self.covered_green, 22, -255, 255)
        slider_field("B offset", self.covered_blue, 23, -255, 255)
        slider_field("Grayscale", self.covered_grayscale, 24, 0, 255)
        slider_field("Contrast", self.covered_contrast, 25, 0, 255)
        ttk.Label(controls, text="0 = no modification").grid(row=26, column=0, columnspan=3, sticky="w")

        ttk.Label(controls, text="Touch-up target").grid(row=27, column=0, sticky="w")
        ttk.Checkbutton(controls, text="Edges", variable=self.target_edges).grid(row=27, column=1, sticky="w")
        ttk.Checkbutton(controls, text="Inside", variable=self.target_interior).grid(row=27, column=2, sticky="w")
        ttk.Label(controls, text="Quadrants").grid(row=28, column=0, sticky="w")
        ttk.Checkbutton(controls, text="UL", variable=self.quadrant_ul).grid(row=28, column=1, sticky="w")
        ttk.Checkbutton(controls, text="UR", variable=self.quadrant_ur).grid(row=28, column=2, sticky="w")
        ttk.Checkbutton(controls, text="LL", variable=self.quadrant_ll).grid(row=29, column=1, sticky="w")
        ttk.Checkbutton(controls, text="LR", variable=self.quadrant_lr).grid(row=29, column=2, sticky="w")
        ttk.Button(
            controls,
            text="Normalize edges",
            command=self.normalize_edges_preview,
        ).grid(row=30, column=0, columnspan=3, sticky="ew", pady=(4, 2))

        ttk.Button(controls, text="Generate Preview", command=self.generate_preview).grid(
            row=31, column=0, columnspan=3, sticky="ew", pady=(8, 2)
        )
        ttk.Button(controls, text="Save changes", command=self.save_changes).grid(
            row=32, column=0, columnspan=3, sticky="ew"
        )
        ttk.Button(controls, text="Apply to preview", command=self.apply_to_preview).grid(
            row=33, column=0, columnspan=3, sticky="ew"
        )
        ttk.Button(controls, text="Approve and Save", command=self.approve_and_save).grid(
            row=34, column=0, columnspan=3, sticky="ew"
        )
        ttk.Separator(controls, orient="horizontal").grid(
            row=35, column=0, columnspan=3, sticky="ew", pady=(8, 8)
        )
        ttk.Label(controls, text="Map sprite index").grid(row=36, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.map_sprite_index, width=8).grid(
            row=36, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(controls, text="Map sprite size W x H").grid(
            row=37, column=0, columnspan=3, sticky="w"
        )
        ttk.Entry(controls, textvariable=self.map_sprite_width, width=7).grid(
            row=38, column=0, sticky="w"
        )
        ttk.Label(controls, text="x").grid(row=38, column=1)
        ttk.Entry(controls, textvariable=self.map_sprite_height, width=7).grid(
            row=38, column=2, sticky="w"
        )
        ttk.Button(controls, text="Open 8x8 Sprite Map", command=self.open_sprite_map).grid(
            row=39, column=0, columnspan=3, sticky="ew"
        )

        ttk.Checkbutton(
            controls,
            text="Show diamond masks (purple)",
            variable=self.show_diamond_mask_overlay,
            command=self.render_canvases,
        ).grid(row=40, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(
            controls,
            text="Show sprite boxes (purple)",
            variable=self.show_sprite_box_overlay,
            command=self.render_canvases,
        ).grid(row=41, column=0, columnspan=3, sticky="w")

        ttk.Label(controls, text="Shift X").grid(row=42, column=0, sticky="w")
        ttk.Scale(
            controls,
            variable=self.shift_x,
            from_=-128,
            to=128,
            orient="horizontal",
        ).grid(row=42, column=1, sticky="ew")
        ttk.Entry(controls, textvariable=self.shift_x_field, width=7).grid(
            row=42, column=2, sticky="w"
        )
        ttk.Label(controls, text="Shift Y").grid(row=43, column=0, sticky="w")
        ttk.Scale(
            controls,
            variable=self.shift_y,
            from_=-128,
            to=128,
            orient="horizontal",
        ).grid(row=43, column=1, sticky="ew")
        ttk.Entry(controls, textvariable=self.shift_y_field, width=7).grid(
            row=43, column=2, sticky="w"
        )
        ttk.Label(controls, text="Shift sprites").grid(row=44, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.shift_sprites, width=22).grid(
            row=44, column=1, columnspan=2, sticky="ew"
        )
        ttk.Label(
            controls,
            text="all or 0,2-4",
            wraplength=220,
        ).grid(row=45, column=0, columnspan=3, sticky="w")
        ttk.Button(
            controls,
            text="Apply pixel shift",
            command=self.apply_pixel_shift,
        ).grid(row=46, column=0, columnspan=3, sticky="ew")

        ttk.Checkbutton(controls, text="Enable trim/stretch", variable=self.trim_enabled).grid(
            row=47, column=0, columnspan=3, sticky="w"
        )
        ttk.Label(controls, text="Trim axis").grid(row=48, column=0, sticky="w")
        ttk.Combobox(
            controls,
            textvariable=self.trim_axis,
            values=("vertical", "horizontal"),
            state="readonly",
            width=12,
        ).grid(row=48, column=1, columnspan=2, sticky="w")
        ttk.Label(controls, text="Trim side").grid(row=49, column=0, sticky="w")
        ttk.Combobox(
            controls,
            textvariable=self.trim_side,
            values=("left", "right", "top", "bottom"),
            state="readonly",
            width=12,
        ).grid(row=49, column=1, columnspan=2, sticky="w")
        ttk.Label(controls, text="Trim point").grid(row=50, column=0, sticky="w")
        ttk.Combobox(
            controls,
            textvariable=self.trim_point,
            values=("left", "right", "top", "bottom"),
            state="readonly",
            width=12,
        ).grid(row=50, column=1, columnspan=2, sticky="w")
        ttk.Label(controls, text="Trim sprites").grid(row=51, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.trim_sprites, width=22).grid(
            row=51, column=1, columnspan=2, sticky="ew"
        )
        ttk.Checkbutton(
            controls,
            text="Stretch rebuilt tile to preview target",
            variable=self.trim_stretch,
        ).grid(row=52, column=0, columnspan=3, sticky="w")
        ttk.Button(
            controls,
            text="Apply trim/stretch",
            command=self.apply_trim_stretch,
        ).grid(row=53, column=0, columnspan=3, sticky="ew")
        ttk.Label(
            controls,
            text="Trim sprites: all or 0,2-4",
            wraplength=220,
        ).grid(row=54, column=0, columnspan=3, sticky="w")
        ttk.Label(controls, text="Copy width/height offset").grid(row=55, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.trim_copy_width_delta, width=8).grid(
            row=55, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(controls, text="Copy location offset X").grid(row=56, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.trim_copy_offset_x, width=8).grid(
            row=56, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(controls, text="Copy location offset Y").grid(row=57, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.trim_copy_offset_y, width=8).grid(
            row=57, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(controls, text="Raw enlarge percent").grid(row=58, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.raw_enlarge_percent, width=8).grid(
            row=58, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(controls, text="Raw enlarge sprites").grid(row=59, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.raw_enlarge_sprites, width=22).grid(
            row=59, column=1, columnspan=2, sticky="ew"
        )
        ttk.Label(controls, text="all or 0,2-4").grid(
            row=60, column=0, columnspan=3, sticky="w"
        )
        ttk.Button(
            controls,
            text="Apply raw enlarge/crop",
            command=self.apply_raw_enlarge,
        ).grid(row=61, column=0, columnspan=3, sticky="ew")

        def sync_shift_field(field_var: tk.StringVar, shift_var: tk.IntVar) -> None:
            try:
                shift_var.set(max(-128, min(128, int(field_var.get()))))
            except (TypeError, ValueError):
                pass

        def sync_shift_var(shift_var: tk.IntVar, field_var: tk.StringVar, *_args: object) -> None:
            field_var.set(str(shift_var.get()))

        self.shift_x_field.trace_add(
            "write",
            lambda *_args: sync_shift_field(self.shift_x_field, self.shift_x),
        )
        self.shift_y_field.trace_add(
            "write",
            lambda *_args: sync_shift_field(self.shift_y_field, self.shift_y),
        )
        self.shift_x.trace_add(
            "write",
            lambda *_args: sync_shift_var(self.shift_x, self.shift_x_field),
        )
        self.shift_y.trace_add(
            "write",
            lambda *_args: sync_shift_var(self.shift_y, self.shift_y_field),
        )

        all_controls: list[tk.Widget] = []
        controls_by_row: dict[int, list[tk.Widget]] = {}
        grid_options: dict[tk.Widget, dict[str, object]] = {}
        for row in range(62):
            row_widgets = controls.grid_slaves(row=row)
            controls_by_row[row] = row_widgets
            for widget in row_widgets:
                all_controls.append(widget)
                info = widget.grid_info()
                grid_options[widget] = {
                    key: info[key]
                    for key in (
                        "row", "column", "rowspan", "columnspan",
                        "sticky", "padx", "pady", "ipadx", "ipady",
                    )
                    if key in info
                }

        group_rows = {
            "General": range(0, 14),
            "Diamonds": range(14, 21),
            "Touch-up": range(21, 35),
            "Map": range(35, 40),
            "Overlays": range(40, 42),
            "Shift": range(42, 47),
            "Trim": range(47, 58),
            "Raw enlarge": range(58, 62),
        }

        def apply_options_group(*_args: object) -> None:
            for widget in all_controls:
                widget.grid_remove()
            selected = options_group.get()
            if selected == "All":
                rows = range(55)
            else:
                rows = set(range(0, 14))
                if selected in group_rows:
                    rows.update(group_rows[selected])
            for row in rows:
                for widget in controls_by_row.get(row, []):
                    widget.grid(**grid_options[widget])
            update_controls_scrollregion()

        options_group.trace_add("write", apply_options_group)
        update_controls_scrollregion()

        viewers = ttk.Frame(self.root, padding=8)
        main_pane.add(viewers)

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
            filetypes=(
                ("Image files", "*.png *.jpg *.jpeg"),
                ("PNG images", "*.png"),
                ("JPEG images", "*.jpg *.jpeg"),
                ("All images", "*.*"),
            ),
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
            display_preview = self.preview_image
            if self.show_diamond_mask_overlay.get() or self.show_sprite_box_overlay.get():
                display_preview = self.preview_image.copy()
                try:
                    columns = int(self.columns.get())
                    rows = int(self.rows.get())
                    sprite_width, sprite_height = parse_preview_target(self.target.get())
                except (TypeError, ValueError):
                    columns = rows = 0
                    sprite_width = sprite_height = 0
                if columns > 0 and rows > 0 and sprite_width > 0 and sprite_height > 0:
                    draw = ImageDraw.Draw(display_preview)
                    for row in range(rows):
                        for column in range(columns):
                            left = column * sprite_width
                            top = row * sprite_height
                            if self.show_sprite_box_overlay.get():
                                draw.rectangle(
                                    (left, top, left + sprite_width - 1, top + sprite_height - 1),
                                    outline=(160, 32, 240, 255),
                                    width=1,
                                )
                            if self.show_diamond_mask_overlay.get():
                                mask = cleanup.diamond_mask(sprite_width, sprite_height)
                                mask_pixels = mask.load()
                                output_pixels = display_preview.load()
                                for y in range(sprite_height):
                                    for x in range(sprite_width):
                                        if mask_pixels[x, y] > 127:
                                            output_pixels[left + x, top + y] = (160, 32, 240, 255)
            self._show_image(self.expected_canvas, display_preview, self.preview_scale)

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

    def open_sprite_map(self) -> None:
        if self.preview_image is None:
            messagebox.showwarning("No expected sheet", "Generate an expected modified sheet first.")
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            sprite_index = int(self.map_sprite_index.get())
            if self.mode.get() == "props":
                target_width, target_height = parse_preview_target(self.target.get())
                self.target.set(f"{target_width}x{target_height}")
            else:
                target_width, target_height = parse_preview_target(self.target.get())
            candidate_columns = self.preview_image.width // target_width
            candidate_rows = self.preview_image.height // target_height
            candidate_count = candidate_columns * candidate_rows
            if sprite_index < 0 or sprite_index >= candidate_count:
                raise ValueError(
                    f"Sprite index must be between 0 and {candidate_count - 1}."
                )
            map_width = int(self.map_sprite_width.get()) if self.map_sprite_width.get().strip() else target_width
            map_height = int(self.map_sprite_height.get()) if self.map_sprite_height.get().strip() else target_height
            if map_width < 1 or map_height < 1:
                raise ValueError("Map sprite dimensions must be positive.")
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid sprite map settings", str(exc))
            return

        tile_row, tile_column = divmod(sprite_index, candidate_columns)
        left = tile_column * target_width
        top = tile_row * target_height
        right = left + target_width
        bottom = top + target_height
        if right > self.preview_image.width or bottom > self.preview_image.height:
            messagebox.showerror(
                "Invalid sprite tile",
                "The selected index does not fit the expected sheet dimensions.",
            )
            return
        selected = self.preview_image.crop((left, top, right, bottom))
        if self.mode.get() != "props":
            selected = selected.resize((map_width, map_height), Image.Resampling.NEAREST)

        popup = tk.Toplevel(self.root)
        popup.title("8x8 Sprite Map")
        popup.transient(self.root)

        controls = ttk.Frame(popup, padding=6)
        controls.grid(row=0, column=0, sticky="w")
        zoom_state = {"level": 1, "scale": 1.0}
        layout = tk.StringVar(value="Isometric")
        ttk.Label(controls, text="Layout").grid(row=0, column=3, padx=(12, 2))
        ttk.Radiobutton(controls, text="Flat", variable=layout, value="Flat").grid(
            row=0, column=4
        )
        ttk.Radiobutton(
            controls, text="2:1 isometric", variable=layout, value="Isometric"
        ).grid(row=0, column=5)
        ttk.Radiobutton(
            controls, text="Props", variable=layout, value="Props"
        ).grid(row=0, column=6)

        palette_canvas = tk.Canvas(popup, width=220, height=600, background="#555")
        palette_scroll_y = ttk.Scrollbar(popup, orient="vertical", command=palette_canvas.yview)
        palette_scroll_x = ttk.Scrollbar(popup, orient="horizontal", command=palette_canvas.xview)
        palette_canvas.configure(
            xscrollcommand=palette_scroll_x.set,
            yscrollcommand=palette_scroll_y.set,
        )

        canvas = tk.Canvas(popup, width=600, height=600, background="#666")
        scroll_y = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview)
        scroll_x = ttk.Scrollbar(popup, orient="horizontal", command=canvas.xview)
        canvas.configure(xscrollcommand=scroll_x.set, yscrollcommand=scroll_y.set)
        cursor_label = ttk.Label(popup, text="Cursor pixel: -, -")
        cursor_label.grid(row=3, column=0, sticky="w", padx=6, pady=(6, 6))
        zoom_label = ttk.Label(controls, text="Fit")
        zoom_label.grid(row=0, column=2, padx=8)

        prop_state = {
            "selected": 0,
            "positions": [],
            "photos": [],
            "palette_photos": [],
        }
        prop_sources: list[Image.Image] = []
        prop_width = target_width
        prop_height = target_height
        for grid_y in range(candidate_rows):
            for grid_x in range(candidate_columns):
                prop_sources.append(
                    self.preview_image.crop(
                        (
                            grid_x * prop_width,
                            grid_y * prop_height,
                            (grid_x + 1) * prop_width,
                            (grid_y + 1) * prop_height,
                        )
                    )
                )

        def props_iso_geometry(
            tile_width: int,
            tile_height: int,
            prop_height: int,
        ) -> tuple[int, int, int, int]:
            origin_x = tile_width * 7 // 2
            map_width = tile_width * 8
            map_height = tile_height * 8 + prop_height + tile_height * 2
            return tile_height, origin_x, map_width, map_height

        def position_map_layout() -> None:
            if layout.get() == "Props":
                palette_canvas.grid(row=1, column=0, rowspan=2, sticky="nsew")
                palette_scroll_y.grid(row=1, column=1, rowspan=2, sticky="ns")
                palette_scroll_x.grid(row=3, column=0, sticky="ew")
                canvas.grid(row=1, column=2, rowspan=2, sticky="nsew")
                scroll_y.grid(row=1, column=3, rowspan=2, sticky="ns")
                scroll_x.grid(row=3, column=2, sticky="ew")
            else:
                palette_canvas.grid_remove()
                palette_scroll_y.grid_remove()
                palette_scroll_x.grid_remove()
                canvas.grid(row=1, column=0, rowspan=2, sticky="nsew")
                scroll_y.grid(row=1, column=1, rowspan=2, sticky="ns")
                scroll_x.grid(row=3, column=0, sticky="ew")

        def render_palette() -> None:
            if not prop_sources:
                return
            palette_canvas.delete("all")
            prop_state["palette_photos"] = []
            prop_state["positions"] = []
            y = 8
            max_width = 0
            for index, prop in enumerate(prop_sources):
                prop_state["positions"].append((y, y + prop.height))
                photo = ImageTk.PhotoImage(checkerboard(prop))
                prop_state["palette_photos"].append(photo)
                palette_canvas.create_rectangle(
                    4,
                    y - 4,
                    prop.width + 12,
                    y + prop.height + 4,
                    outline="#66a3ff" if index == prop_state["selected"] else "#777",
                    width=2,
                )
                palette_canvas.create_image(8, y, anchor="nw", image=photo)
                palette_canvas.create_text(
                    8,
                    y + prop.height + 4,
                    anchor="nw",
                    text=f"Prop {index}",
                    fill="white",
                )
                y += prop.height + 24
                max_width = max(max_width, prop.width)
            palette_canvas.configure(scrollregion=(0, 0, max_width + 16, y))

        def choose_palette_prop(event: tk.Event) -> None:
            canvas_y = palette_canvas.canvasy(event.y)
            for index, (top, bottom) in enumerate(prop_state["positions"]):
                if top - 4 <= canvas_y <= bottom + 8:
                    prop_state["selected"] = index
                    render_palette()
                    return

        palette_canvas.bind("<Button-1>", choose_palette_prop)

        def render_map() -> None:
            position_map_layout()
            if layout.get() == "Props":
                prop_height = target_height
                tile_height, origin_x, iso_map_width, iso_map_height = props_iso_geometry(
                    map_width,
                    map_height,
                    prop_height,
                )
                map_image = Image.new(
                    "RGBA",
                    (iso_map_width, iso_map_height),
                    (0, 0, 0, 0),
                )
                for (grid_x, grid_y), prop_index in zoom_state.get("props", {}).items():
                    prop = prop_sources[prop_index]
                    x = (grid_x - grid_y) * map_width // 2 + origin_x
                    y = (grid_x + grid_y) * tile_height // 2
                    map_image.paste(prop, (x, y))

                draw = ImageDraw.Draw(map_image)
                for grid_y in range(8):
                    for grid_x in range(8):
                        center_x = (
                            (grid_x - grid_y) * map_width // 2
                            + origin_x
                            + map_width // 2
                        )
                        center_y = (
                            (grid_x + grid_y) * tile_height // 2
                            + tile_height // 2
                        )
                        diamond = [
                            (center_x, center_y - tile_height // 2),
                            (center_x + map_width // 2, center_y),
                            (center_x, center_y + tile_height // 2),
                            (center_x - map_width // 2, center_y),
                        ]
                        draw.polygon(diamond, outline=(255, 255, 255, 220))
                        label = f"{grid_x},{grid_y}"
                        bbox = draw.textbbox((0, 0), label)
                        draw.text(
                            (center_x - (bbox[2] - bbox[0]) // 2, center_y - (bbox[3] - bbox[1]) // 2),
                            label,
                            fill=(255, 255, 255, 255),
                        )
                zoom_state["image"] = map_image
                zoom_state["scale"] = zoom_state["level"]
                zoom_label.config(
                    text="Native" if zoom_state["level"] == 1 else f"{zoom_state['level']:.1f}x"
                )
                displayed_size = (
                    max(1, round(map_image.width * zoom_state["scale"])),
                    max(1, round(map_image.height * zoom_state["scale"])),
                )
                displayed = checkerboard(map_image).resize(
                    displayed_size,
                    Image.Resampling.NEAREST,
                )
                photo = ImageTk.PhotoImage(displayed)
                canvas.delete("all")
                canvas.create_image(0, 0, anchor="nw", image=photo)
                canvas.image = photo
                canvas.configure(scrollregion=(0, 0, displayed.width, displayed.height))
                return

            if layout.get() == "Isometric":
                effective_height = max(1, round(map_width / 2))
                iso_selected = selected.resize(
                    (map_width, effective_height),
                    Image.Resampling.NEAREST,
                )
                map_image = Image.new(
                    "RGBA",
                    (map_width * 8, effective_height * 8),
                    (0, 0, 0, 0),
                )
                origin_x = map_width * 7 // 2
                for grid_y in range(8):
                    for grid_x in range(8):
                        x = (grid_x - grid_y) * map_width // 2 + origin_x
                        y = (grid_x + grid_y) * effective_height // 2
                        map_image.paste(
                            iso_selected,
                            (x, y),
                            iso_selected,
                        )
            else:
                map_image = Image.new(
                    "RGBA",
                    (map_width * 8, map_height * 8),
                    (0, 0, 0, 0),
                )
                for grid_y in range(8):
                    for grid_x in range(8):
                        map_image.paste(
                            selected,
                            (grid_x * map_width, grid_y * map_height),
                            selected,
                        )

            zoom_state["image"] = map_image
            fit_scale = min(600 / map_image.width, 600 / map_image.height)
            zoom_state["scale"] = fit_scale * zoom_state["level"]
            displayed_size = (
                max(1, round(map_image.width * zoom_state["scale"])),
                max(1, round(map_image.height * zoom_state["scale"])),
            )
            displayed = checkerboard(map_image).resize(
                displayed_size,
                Image.Resampling.NEAREST,
            )
            photo = ImageTk.PhotoImage(displayed)
            canvas.delete("all")
            canvas.create_image(0, 0, anchor="nw", image=photo)
            canvas.image = photo
            canvas.configure(scrollregion=(0, 0, displayed.width, displayed.height))

        def set_map_zoom(delta: int) -> None:
            if layout.get() == "Props":
                zoom_state["level"] = min(
                    16,
                    max(0.5, zoom_state["level"] + (0.5 if delta > 0 else -0.5)),
                )
                render_map()
                return
            zoom_state["level"] = min(16, max(1, zoom_state["level"] + delta))
            zoom_label.config(
                text="Fit" if zoom_state["level"] == 1 else f"{zoom_state['level']}x fit"
            )
            render_map()

        ttk.Button(controls, text="-", width=3, command=lambda: set_map_zoom(-1)).grid(
            row=0, column=0
        )
        ttk.Button(controls, text="+", width=3, command=lambda: set_map_zoom(1)).grid(
            row=0, column=1
        )

        def cursor_position(event: tk.Event) -> None:
            canvas_x = canvas.canvasx(event.x)
            canvas_y = canvas.canvasy(event.y)
            scale = zoom_state.get("scale")
            map_image = zoom_state.get("image")
            if scale is None or map_image is None:
                cursor_label.config(text="Cursor pixel: -, -")
                return
            x = int(canvas_x / scale)
            y = int(canvas_y / scale)
            if 0 <= x < map_image.width and 0 <= y < map_image.height:
                cursor_label.config(text=f"Cursor pixel: {x},{y}")

        def place_prop(event: tk.Event) -> None:
            if layout.get() != "Props" or not prop_sources:
                return
            canvas_x = canvas.canvasx(event.x) / zoom_state["scale"]
            canvas_y = canvas.canvasy(event.y) / zoom_state["scale"]
            tile_height, origin_x, _map_width, _map_height = props_iso_geometry(
                map_width,
                map_height,
                target_height,
            )
            tile = None
            for grid_y in range(8):
                for grid_x in range(8):
                    center_x = (
                        (grid_x - grid_y) * map_width // 2
                        + origin_x
                        + map_width // 2
                    )
                    center_y = (
                        (grid_x + grid_y) * tile_height // 2
                        + tile_height // 2
                    )
                    dx = abs(canvas_x - center_x)
                    dy = abs(canvas_y - center_y)
                    if (
                        dx / (map_width / 2) + dy / (tile_height / 2)
                        <= 1
                    ):
                        tile = (grid_x, grid_y)
                        break
                if tile is not None:
                    break
            if tile is None:
                return
            if "props" not in zoom_state:
                zoom_state["props"] = {}
            zoom_state["props"][tile] = prop_state["selected"]
            render_map()

        def wheel_zoom(event: tk.Event) -> None:
            set_map_zoom(1 if event.delta > 0 else -1)

        canvas.bind("<Motion>", cursor_position)
        canvas.bind("<MouseWheel>", wheel_zoom)
        canvas.bind("<Button-1>", place_prop)
        def layout_changed(*_args: object) -> None:
            if layout.get() == "Props":
                render_palette()
            render_map()

        layout.trace_add("write", layout_changed)
        popup.columnconfigure(0, weight=1)
        popup.columnconfigure(2, weight=1)
        popup.rowconfigure(1, weight=1)
        if layout.get() == "Props":
            render_palette()
        render_map()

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
            target_width, target_height = parse_preview_target(self.target.get())
            self.target.set(f"{target_width}x{target_height}")
        except ValueError as exc:
            messagebox.showerror("Invalid option", str(exc))
            return
        if self.mode.get() == "props":
            prop_width, prop_height = target_width, target_height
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
        self.base_preview_image = preview.copy()
        self.preview_image = preview
        self.preview_path = preview_path
        self.render_canvases()
        self.status.config(text=f"Temporary preview: {preview_path}")

    def apply_pixel_shift(self) -> None:
        if self.preview_image is None:
            messagebox.showwarning("Nothing to shift", "Generate a preview first.")
            return
        try:
            shift_x = max(-128, min(128, int(self.shift_x_field.get())))
            shift_y = max(-128, min(128, int(self.shift_y_field.get())))
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            if self.mode.get() == "props":
                tile_width, tile_height = parse_preview_target(self.target.get())
                self.target.set(f"{tile_width}x{tile_height}")
            else:
                tile_width, tile_height = parse_preview_target(self.target.get())
            sprite_indices = self.parse_sprite_indices(
                self.shift_sprites.get(),
                columns * rows,
            )
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid pixel shift", str(exc))
            return

        source = self.preview_image.convert("RGBA")
        shifted = Image.new("RGBA", source.size, (0, 0, 0, 0))
        shifted.paste(source)
        for index in sprite_indices:
            row, column = divmod(index, columns)
            left = column * tile_width
            top = row * tile_height
            if left + tile_width > source.width or top + tile_height > source.height:
                continue
            tile = source.crop((left, top, left + tile_width, top + tile_height))
            shifted_tile = Image.new("RGBA", tile.size, (0, 0, 0, 0))
            paste_x = max(0, shift_x)
            paste_y = max(0, shift_y)
            source_x = max(0, -shift_x)
            source_y = max(0, -shift_y)
            copy_width = tile_width - abs(shift_x)
            copy_height = tile_height - abs(shift_y)
            if copy_width > 0 and copy_height > 0:
                shifted_tile.paste(
                    tile.crop(
                        (
                            source_x,
                            source_y,
                            source_x + copy_width,
                            source_y + copy_height,
                        )
                    ),
                    (paste_x, paste_y),
                )
            shifted.paste(shifted_tile, (left, top))
        self.preview_image = shifted
        shifted.save(self.preview_path)
        self.base_preview_image = shifted.copy()
        self.render_canvases()
        self.status.config(text="Pixel shift applied to preview and temporary preview file.")

    def apply_trim_stretch(self) -> None:
        if not self.trim_enabled.get():
            messagebox.showwarning("Trim disabled", "Enable trim/stretch first.")
            return
        if self.preview_image is None:
            messagebox.showwarning("Nothing to trim", "Generate a preview first.")
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            tile_width, tile_height = parse_preview_target(self.target.get())
            self.target.set(f"{tile_width}x{tile_height}")
            sprite_indices = self.parse_sprite_indices(
                self.trim_sprites.get(),
                columns * rows,
            )
            int(self.trim_copy_width_delta.get())
            int(self.trim_copy_offset_x.get())
            int(self.trim_copy_offset_y.get())
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid trim settings", str(exc))
            return

        source = self.preview_image.convert("RGBA")
        originals = Image.new("RGBA", (columns * tile_width, rows * tile_height), (0, 0, 0, 0))
        originals.paste(source.crop((0, 0, originals.width, originals.height)), (0, 0))
        variants: list[tuple[int, Image.Image]] = []
        for index in sorted(sprite_indices):
            if index >= columns * rows:
                continue
            row, column = divmod(index, columns)
            left = column * tile_width
            top = row * tile_height
            tile = source.crop((left, top, left + tile_width, top + tile_height))
            variants.append((
                index,
                cleanup.trim_and_stretch_processed_tile(
                    tile,
                    self.trim_axis.get(),
                    self.trim_side.get(),
                    self.trim_point.get(),
                    self.trim_stretch.get(),
                    int(self.trim_copy_width_delta.get()),
                    int(self.trim_copy_offset_x.get()),
                    int(self.trim_copy_offset_y.get()),
                ),
            ))

        if not variants:
            messagebox.showwarning("No trim sprites", "No matching source tiles were selected.")
            return

        variant_columns = (len(variants) + rows - 1) // rows
        extended = Image.new(
            "RGBA",
            (originals.width + variant_columns * tile_width, originals.height),
            (0, 0, 0, 0),
        )
        extended.paste(originals, (0, 0))
        for variant_number, (_source_index, variant) in enumerate(variants):
            extra_column = variant_number // rows
            extra_row = variant_number % rows
            extended.paste(
                variant,
                (columns * tile_width + extra_column * tile_width, extra_row * tile_height),
            )

        self.preview_image = extended
        if self.preview_path is not None:
            extended.save(self.preview_path)
        self.base_preview_image = extended.copy()
        self.render_canvases()
        self.status.config(text="Trim/stretch variants appended as new columns.")

    def apply_raw_enlarge(self) -> None:
        if self.raw_image is None or self.preview_image is None:
            messagebox.showwarning(
                "Missing sheet",
                "Load a raw sheet and generate a preview first.",
            )
            return
        if self.mask_only.get():
            messagebox.showwarning(
                "Raw enlarge unavailable",
                "Raw enlarge/crop is unavailable for mask-only previews.",
            )
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            target_width, target_height = parse_preview_target(self.target.get())
            self.target.set(f"{target_width}x{target_height}")
            percent = float(self.raw_enlarge_percent.get())
            sprite_indices = self.parse_sprite_indices(
                self.raw_enlarge_sprites.get(),
                columns * rows,
            )
            alpha_threshold = int(self.alpha_threshold.get())
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid raw enlarge settings", str(exc))
            return
        if percent < 0:
            messagebox.showerror("Invalid raw enlarge settings", "Percent cannot be negative.")
            return

        raw_cells = cleanup.extract_grid(self.raw_image, columns, rows)
        variants: list[Image.Image] = []
        for index in sorted(sprite_indices):
            raw_cell = raw_cells[index]
            enlarged = cleanup.enlarge_opaque_content(
                raw_cell,
                percent,
                target_width,
                target_height,
            )
            if self.mode.get() == "diamonds":
                variants.append(
                    cleanup.normalize_diamond(
                        enlarged,
                        target_width,
                        target_height,
                        alpha_threshold,
                        self.apply_mask.get(),
                        self.edge_cleanup.get(),
                    )
                )
            else:
                variants.append(
                    cleanup.normalize_prop(
                        enlarged,
                        target_width,
                        target_height,
                        alpha_threshold,
                    )
                )

        if not variants:
            messagebox.showwarning("No raw sprites", "No matching raw tiles were selected.")
            return

        current = self.preview_image.convert("RGBA")
        current_columns = current.width // target_width
        variant_columns = (len(variants) + rows - 1) // rows
        extended = Image.new(
            "RGBA",
            ((current_columns + variant_columns) * target_width, current.height),
            (0, 0, 0, 0),
        )
        extended.paste(current, (0, 0))
        for variant_number, variant in enumerate(variants):
            extra_column = variant_number // rows
            extra_row = variant_number % rows
            extended.paste(
                variant,
                (
                    (current_columns + extra_column) * target_width,
                    extra_row * target_height,
                ),
            )

        self.preview_image = extended
        if self.preview_path is not None:
            extended.save(self.preview_path)
        self.base_preview_image = extended.copy()
        self.render_canvases()
        self.status.config(text="Raw enlarge/crop variants appended to the preview.")

    def apply_to_preview(self) -> None:
        if self.base_preview_image is None or self.preview_path is None:
            messagebox.showwarning("Nothing to apply", "Generate a preview first.")
            return
        if not self.edge_touchup.get() or self.mode.get() != "diamonds":
            messagebox.showwarning(
                "Touch-up unavailable",
                "Enable diamond edge touch-up and use Diamonds mode.",
            )
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            sprite_indices = self.parse_sprite_indices(
                self.edge_sprites.get(),
                columns * rows,
            )
            target_width, target_height = parse_preview_target(self.target.get())
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid touch-up settings", str(exc))
            return
        quadrants = set()
        if self.quadrant_ul.get():
            quadrants.add("upper-left")
        if self.quadrant_ur.get():
            quadrants.add("upper-right")
        if self.quadrant_ll.get():
            quadrants.add("lower-left")
        if self.quadrant_lr.get():
            quadrants.add("lower-right")
        preview = cleanup.tone_diamond_edges(
            self.base_preview_image.copy(),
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
            quadrants,
            self.target_edges.get(),
            self.target_interior.get(),
        )
        self.preview_image = preview
        self.render_canvases()
        self.status.config(text="Touch-up applied to preview; temporary preview file not updated.")

    def normalize_edges_preview(self) -> None:
        if self.preview_image is None:
            messagebox.showwarning("Nothing to normalize", "Generate a preview first.")
            return
        if self.mode.get() != "diamonds":
            messagebox.showwarning(
                "Edge normalization unavailable",
                "Edge normalization is available for Diamonds mode.",
            )
            return
        try:
            columns = int(self.columns.get())
            rows = int(self.rows.get())
            sprite_indices = self.parse_sprite_indices(
                self.edge_sprites.get(),
                columns * rows,
            )
            target_width, target_height = parse_preview_target(self.target.get())
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid edge normalization settings", str(exc))
            return
        quadrants = set()
        if self.quadrant_ul.get():
            quadrants.add("upper-left")
        if self.quadrant_ur.get():
            quadrants.add("upper-right")
        if self.quadrant_ll.get():
            quadrants.add("lower-left")
        if self.quadrant_lr.get():
            quadrants.add("lower-right")
        self.preview_image = cleanup.normalize_diamond_edges(
            self.preview_image,
            columns,
            rows,
            target_width,
            target_height,
            sprite_indices,
            quadrants,
        )
        self.render_canvases()
        self.status.config(
            text="Edge normalization applied to preview; temporary preview file not updated."
        )

    def save_changes(self) -> None:
        if self.preview_path is None or self.preview_image is None:
            messagebox.showwarning("Nothing to save", "Generate a preview first.")
            return
        self.preview_image.save(self.preview_path)
        self.preview_image = Image.open(self.preview_path).convert("RGBA")
        self.base_preview_image = self.preview_image.copy()
        self.render_canvases()
        for variable in (
            self.covered_red,
            self.covered_green,
            self.covered_blue,
            self.covered_grayscale,
            self.covered_contrast,
        ):
            variable.set(0)
        for entry_var in self.touchup_entry_vars.values():
            entry_var.set("0")
        self.status.config(text=f"Changes saved to temporary preview: {self.preview_path}")

    def approve_and_save(self) -> None:
        if self.preview_path is None or self.preview_image is None or self.input_path is None:
            messagebox.showwarning("Nothing to approve", "Generate a preview first.")
            return
        if self.edge_cleanup.get() and not self.mask_approved.get():
            messagebox.showwarning("Mask approval required", "Approve the diamond mask before saving.")
            return

        try:
            tile_width, tile_height = parse_preview_target(self.target.get())
            self.target.set(f"{tile_width}x{tile_height}")
        except (TypeError, ValueError) as exc:
            messagebox.showerror("Invalid preview target", str(exc))
            return

        sheet = self.preview_image.convert("RGBA")
        candidate_columns = sheet.width // tile_width
        candidate_rows = sheet.height // tile_height
        candidates: list[Image.Image] = []
        for row in range(candidate_rows):
            for column in range(candidate_columns):
                candidates.append(
                    sheet.crop(
                        (
                            column * tile_width,
                            row * tile_height,
                            (column + 1) * tile_width,
                            (row + 1) * tile_height,
                        )
                    )
                )
        if not candidates:
            messagebox.showwarning("No tiles", "The preview contains no complete tiles.")
            return

        selection = tk.Toplevel(self.root)
        selection.title("Select final tiles")
        selection.transient(self.root)
        screen_width = selection.winfo_screenwidth()
        screen_height = selection.winfo_screenheight()
        selection_canvas = tk.Canvas(
            selection,
            width=min(800, max(300, screen_width - 40)),
            height=min(600, max(160, screen_height - 180)),
            background="#666",
        )
        selection_scroll_y = ttk.Scrollbar(
            selection,
            orient="vertical",
            command=selection_canvas.yview,
        )
        selection_scroll_x = ttk.Scrollbar(
            selection,
            orient="horizontal",
            command=selection_canvas.xview,
        )
        selection_canvas.configure(
            xscrollcommand=selection_scroll_x.set,
            yscrollcommand=selection_scroll_y.set,
        )
        selection_canvas.grid(row=0, column=0, sticky="nsew")
        selection_scroll_y.grid(row=0, column=1, sticky="ns")
        selection_scroll_x.grid(row=1, column=0, sticky="ew")
        frame = ttk.Frame(selection_canvas, padding=8)
        selection_canvas.create_window((0, 0), window=frame, anchor="nw")
        frame.bind(
            "<Configure>",
            lambda _event: selection_canvas.configure(
                scrollregion=selection_canvas.bbox("all")
            ),
        )
        selections = [tk.BooleanVar(value=True) for _ in candidates]
        for index, (_tile, selected) in enumerate(zip(candidates, selections)):
            row, column = divmod(index, candidate_columns)
            tile_button = tk.Canvas(
                frame,
                width=15,
                height=15,
                highlightthickness=0,
                background="#ddd",
            )
            tile_button.grid(row=row * 2, column=column, padx=2, pady=2)
            tile_button.create_rectangle(
                0,
                0,
                14,
                14,
                outline="#777",
                fill="#66a3ff" if selected.get() else "#ddd",
            )

            def toggle_selection(
                _event: tk.Event,
                selection_var: tk.BooleanVar = selected,
            ) -> None:
                selection_var.set(not selection_var.get())

            def draw_selection(
                *_args: object,
                button: tk.Canvas = tile_button,
                selection_var: tk.BooleanVar = selected,
            ) -> None:
                button.delete("all")
                button.create_rectangle(
                    0,
                    0,
                    14,
                    14,
                    outline="#777",
                    fill="#66a3ff" if selection_var.get() else "#ddd",
                )

            tile_button.bind("<Button-1>", toggle_selection)
            selected.trace_add("write", draw_selection)
            ttk.Label(frame, text=str(index)).grid(row=row * 2 + 1, column=column)

        layout_frame = ttk.Frame(selection, padding=(8, 0, 8, 8))
        layout_frame.grid(row=1, column=0, sticky="w")
        final_columns = tk.StringVar(value=str(len(candidates)))
        final_rows = tk.StringVar(value="1")
        ttk.Label(layout_frame, text="Final columns").grid(row=0, column=0, sticky="w")
        ttk.Entry(layout_frame, textvariable=final_columns, width=8).grid(row=0, column=1)
        ttk.Label(layout_frame, text="Final rows").grid(row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Entry(layout_frame, textvariable=final_rows, width=8).grid(row=0, column=3)
        layout_status = ttk.Label(layout_frame, text="")
        layout_status.grid(row=1, column=0, columnspan=4, sticky="w")

        def update_layout_status(*_args: object) -> None:
            try:
                configured_columns = int(final_columns.get())
                configured_rows = int(final_rows.get())
                selected_count = sum(selected.get() for selected in selections)
                if configured_columns < 1 or configured_rows < 1:
                    layout_status.config(text="Columns and rows must be positive.")
                elif configured_columns * configured_rows < selected_count:
                    layout_status.config(
                        text=f"Grid capacity {configured_columns * configured_rows} is less than {selected_count} selected tiles."
                    )
                else:
                    layout_status.config(
                        text=f"Capacity: {configured_columns * configured_rows} / {selected_count} selected tiles."
                    )
            except ValueError:
                layout_status.config(text="Enter positive whole numbers for columns and rows.")

        for selected in selections:
            selected.trace_add("write", update_layout_status)
        final_columns.trace_add("write", update_layout_status)
        final_rows.trace_add("write", update_layout_status)
        update_layout_status()

        def destination_path() -> tuple[Path, Path]:
            base = self.input_path.parent
            extension = ".jpg" if self.output_format.get() == "JPEG" else ".png"
            if self.mask_only.get():
                destination_dir = base / "gui_masks"
                destination = destination_dir / f"{self.input_path.stem}_mask_{self.target.get()}{extension}"
            else:
                destination_dir = base / "gui_output"
                suffix = "_edgeclean" if self.edge_cleanup.get() else ""
                size = self.target.get().strip().lower().replace(" ", "")
                destination = destination_dir / f"{self.input_path.stem}{suffix}_{size}{extension}"
            return destination_dir, destination

        def preview_selected() -> None:
            selected_tiles = [tile for tile, selected in zip(candidates, selections) if selected.get()]
            if not selected_tiles:
                messagebox.showwarning("No tiles selected", "Select at least one tile.")
                return
            try:
                configured_columns = int(final_columns.get())
                configured_rows = int(final_rows.get())
            except (TypeError, ValueError):
                messagebox.showerror("Invalid layout", "Enter positive whole numbers for columns and rows.")
                return
            if configured_columns < 1 or configured_rows < 1:
                messagebox.showerror("Invalid layout", "Columns and rows must be positive.")
                return
            grid_capacity = configured_columns * configured_rows
            if grid_capacity < len(selected_tiles):
                messagebox.showerror(
                    "Layout too small",
                    f"The {configured_columns}x{configured_rows} grid has capacity "
                    f"{grid_capacity}, but {len(selected_tiles)} tiles are selected.",
                )
                return

            final_height = configured_rows * tile_height
            final_width = configured_columns * tile_width
            final = Image.new("RGBA", (final_width, final_height), (0, 0, 0, 0))
            for index, tile in enumerate(selected_tiles):
                row, column = divmod(index, configured_columns)
                final.paste(tile, (column * tile_width, row * tile_height))

            selection.withdraw()
            final_popup = tk.Toplevel(self.root)
            final_popup.title("Approve final file")
            final_popup.transient(self.root)
            final_screen_width = final_popup.winfo_screenwidth()
            final_screen_height = final_popup.winfo_screenheight()
            canvas_width = min(800, max(300, final_screen_width - 40))
            canvas_height = min(600, max(160, final_screen_height - 120))
            preview_canvas = tk.Canvas(
                final_popup,
                width=canvas_width,
                height=canvas_height,
                background="#666",
            )
            preview_scroll_y = ttk.Scrollbar(
                final_popup,
                orient="vertical",
                command=preview_canvas.yview,
            )
            preview_scroll_x = ttk.Scrollbar(
                final_popup,
                orient="horizontal",
                command=preview_canvas.xview,
            )
            preview_canvas.configure(
                xscrollcommand=preview_scroll_x.set,
                yscrollcommand=preview_scroll_y.set,
            )
            preview_canvas.grid(row=0, column=0, sticky="nsew")
            preview_scroll_y.grid(row=0, column=1, sticky="ns")
            preview_scroll_x.grid(row=1, column=0, sticky="ew")
            fit = min(canvas_width / final.width, canvas_height / final.height, 1)
            displayed = checkerboard(final).resize(
                (max(1, round(final.width * fit)), max(1, round(final.height * fit))),
                Image.Resampling.NEAREST,
            )
            photo = ImageTk.PhotoImage(displayed)
            preview_canvas.create_image(0, 0, anchor="nw", image=photo)
            preview_canvas.image = photo
            preview_canvas.configure(
                scrollregion=(0, 0, displayed.width, displayed.height)
            )

            def cancel_final() -> None:
                final_popup.destroy()
                selection.deiconify()

            def approve_final() -> None:
                destination_dir, destination = destination_path()
                destination_dir.mkdir(parents=True, exist_ok=True)
                cleanup.save_image(final, destination)
                if not self.mask_only.get():
                    qa_dir = self.input_path.parent / "gui_QA"
                    qa_dir.mkdir(parents=True, exist_ok=True)
                    qa_path = qa_dir / f"{destination.stem}.csv"
                    qa_rows = []
                    for index in range(len(selected_tiles)):
                        qa_rows.append({"selected_index": index, "source_coverage": 0})
                    cleanup.write_qa(qa_path, qa_rows)
                final_popup.destroy()
                selection.destroy()
                self.status.config(text=f"Approved and saved: {destination}")
                messagebox.showinfo("Saved", f"Approved output saved:\n{destination}")

            final_buttons = ttk.Frame(final_popup, padding=(8, 6))
            final_buttons.grid(row=2, column=0, sticky="ew")
            ttk.Button(final_buttons, text="Cancel", command=cancel_final).grid(row=0, column=0, sticky="w")
            ttk.Button(final_buttons, text="Approve", command=approve_final).grid(row=0, column=1, sticky="e")
            final_buttons.columnconfigure(0, weight=1)
            final_buttons.columnconfigure(1, weight=1)

        selection_buttons = ttk.Frame(selection, padding=(8, 6))
        selection_buttons.grid(row=2, column=0, sticky="ew")
        ttk.Button(selection_buttons, text="Cancel", command=selection.destroy).grid(row=0, column=0, sticky="w")
        ttk.Button(selection_buttons, text="Preview selected", command=preview_selected).grid(row=0, column=1, sticky="e")
        selection_buttons.columnconfigure(0, weight=1)
        selection_buttons.columnconfigure(1, weight=1)

    def _close(self) -> None:
        self.temp_dir.cleanup()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    SpriteCleanupGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
