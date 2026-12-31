import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image


def save_image(image: Image.Image, path: Path) -> None:
    suffix = path.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        image.convert("RGB").save(path, format="JPEG", quality=95)
        return
    image.save(path)


def diamond_mask(width: int, height: int) -> Image.Image:
    if width <= 0 or height <= 0:
        raise ValueError("Mask dimensions must be positive")

    mask = Image.new("L", (width, height), 0)
    pixels = mask.load()
    for y in range(height):
        distance = min(y, height - 1 - y)
        span = min(width, 2 + (distance * 4))

        # 32x16 has two full-width center rows in the source pattern.
        if (width, height) == (32, 16) and distance == 7:
            span = 32
        if width >= 64:
            span = min(span, width - 2)

        left = (width - span) // 2
        right = left + span
        for x in range(left, right):
            pixels[x, y] = 255

    return mask


def diamond_keep_mask(width: int, height: int) -> Image.Image:
    keep = np.asarray(diamond_mask(width, height), dtype=np.uint8) > 127
    if width > 1:
        keep[:, 0] = False
        keep[:, -1] = False
    mask = np.where(keep, 255, 0).astype(np.uint8)
    return Image.fromarray(mask, "L")


def fill_mask_transparency(
    image: Image.Image,
    mask: Image.Image,
) -> tuple[Image.Image, int]:
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    mask_array = np.asarray(mask, dtype=np.uint8) > 127
    alpha = rgba[:, :, 3]
    candidates = mask_array & (alpha == 0)
    filled = 0

    for y, x in zip(*np.where(candidates)):
        for radius in range(1, 4):
            y0 = max(0, y - radius)
            y1 = min(rgba.shape[0], y + radius + 1)
            x0 = max(0, x - radius)
            x1 = min(rgba.shape[1], x + radius + 1)
            neighborhood = rgba[y0:y1, x0:x1]
            opaque = neighborhood[:, :, 3] > 0
            if np.any(opaque):
                surrounding = neighborhood[:, :, :3][opaque]
                rgba[y, x, :3] = np.rint(surrounding.mean(axis=0)).astype(np.uint8)
                rgba[y, x, 3] = 255
                filled += 1
                break

    return Image.fromarray(rgba, "RGBA"), filled


def apply_diamond_kill_zone(
    image: Image.Image,
    keep_mask: Image.Image,
) -> Image.Image:
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    keep = np.asarray(keep_mask, dtype=np.uint8) > 127
    rgba[:, :, 3][~keep] = 0
    return Image.fromarray(rgba, "RGBA")


def alpha_coverage(image: Image.Image) -> float:
    alpha = np.asarray(image.getchannel("A"), dtype=np.float32)
    return float(np.mean(alpha > 16))


def clean_alpha(image: Image.Image, threshold: int, fringe: bool) -> Image.Image:
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    alpha = np.where(rgba[:, :, 3] >= threshold, 255, 0).astype(np.uint8)
    rgba[:, :, 3] = alpha
    if fringe:
        rgba[:, :, :3] = (
            rgba[:, :, :3].astype(np.uint16)
            * alpha[:, :, None].astype(np.uint16)
            // 255
        ).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def split_axis(length: int, count: int) -> list[int]:
    base, remainder = divmod(length, count)
    # Put remainder pixels in the earlier cells so boundaries are deterministic.
    return [base + (1 if index < remainder else 0) for index in range(count)]


def axis_bounds(length: int, count: int) -> list[tuple[int, int]]:
    bounds = []
    start = 0
    for size in split_axis(length, count):
        bounds.append((start, start + size))
        start += size
    return bounds


def extract_grid(
    sheet: Image.Image,
    columns: int,
    rows: int,
) -> list[Image.Image]:
    cells = []
    column_bounds = axis_bounds(sheet.width, columns)
    row_bounds = axis_bounds(sheet.height, rows)
    for row_start, row_end in row_bounds:
        for column_start, column_end in column_bounds:
            box = (
                column_start,
                row_start,
                column_end,
                row_end,
            )
            cells.append(sheet.crop(box))
    return cells


def tone_edge_pixel(
    pixel_rgb: tuple[int, int, int],
    red_offset: int,
    green_offset: int,
    blue_offset: int,
    grayscale: int,
    contrast: int,
) -> tuple[int, int, int]:
    r, g, b = (
        max(0, min(255, value + offset))
        for value, offset in zip(pixel_rgb, (red_offset, green_offset, blue_offset))
    )

    grayscale_amount = max(0, min(255, grayscale)) / 255
    if grayscale_amount:
        luminance = round(0.299 * r + 0.587 * g + 0.114 * b)
        r = round(r * (1 - grayscale_amount) + luminance * grayscale_amount)
        g = round(g * (1 - grayscale_amount) + luminance * grayscale_amount)
        b = round(b * (1 - grayscale_amount) + luminance * grayscale_amount)

    contrast_amount = max(0, min(255, contrast)) / 255
    if contrast_amount:
        factor = 1 + (contrast_amount * 2)
        r = round(128 + (r - 128) * factor)
        g = round(128 + (g - 128) * factor)
        b = round(128 + (b - 128) * factor)

    return tuple(max(0, min(255, value)) for value in (r, g, b))


def mask_edge_coordinates(width: int, height: int) -> list[tuple[int, int]]:
    keep = np.asarray(diamond_keep_mask(width, height), dtype=np.uint8) > 127
    padded = np.pad(keep, 1, constant_values=False)
    boundary = keep & (
        ~padded[:-2, 1:-1]
        | ~padded[2:, 1:-1]
        | ~padded[1:-1, :-2]
        | ~padded[1:-1, 2:]
    )
    return [tuple(point) for point in np.argwhere(boundary)[:, ::-1]]


def mask_sheet(
    columns: int,
    rows: int,
    width: int,
    height: int,
) -> Image.Image:
    keep = np.asarray(diamond_keep_mask(width, height), dtype=np.uint8) > 127
    mask_rgba = np.zeros((height, width, 4), dtype=np.uint8)
    mask_rgba[keep] = (255, 255, 255, 255)
    mask_rgba[~keep] = (0, 0, 0, 255)
    mask_rgba[:, :, 3] = 255

    light_yellow = np.array((255, 255, 128, 255), dtype=np.uint8)
    dark_yellow = np.array((128, 128, 0, 255), dtype=np.uint8)
    for y in (0, height - 1):
        for x in range(width):
            mask_rgba[y, x] = dark_yellow if keep[y, x] else light_yellow
    for x in (0, width - 1):
        for y in range(height):
            mask_rgba[y, x] = dark_yellow if keep[y, x] else light_yellow

    edge_color = np.asarray((144, 238, 144, 255), dtype=np.uint8)
    for x, y in mask_edge_coordinates(width, height):
        mask_rgba[y, x] = edge_color

    sheet = Image.new(
        "RGBA",
        (columns * width, rows * height),
        (0, 0, 0, 255),
    )
    for row in range(rows):
        for column in range(columns):
            sheet.paste(
                Image.fromarray(mask_rgba, "RGBA"),
                (column * width, row * height),
            )
    return sheet


def tone_diamond_edges(
    sheet: Image.Image,
    columns: int,
    rows: int,
    width: int,
    height: int,
    red_offset: int,
    green_offset: int,
    blue_offset: int,
    grayscale: int,
    contrast: int,
    sprite_indices: set[int],
    quadrants: set[str] | None = None,
    target_edges: bool = True,
    target_interior: bool = False,
) -> Image.Image:
    rgba = np.asarray(sheet.convert("RGBA"), dtype=np.uint8).copy()
    edges = set(mask_edge_coordinates(width, height))
    keep = np.asarray(diamond_keep_mask(width, height), dtype=np.uint8) > 127
    if quadrants is None:
        quadrants = {"upper-left", "upper-right", "lower-left", "lower-right"}
    for tile_row in range(rows):
        for tile_column in range(columns):
            sprite_index = tile_row * columns + tile_column
            if sprite_index not in sprite_indices:
                continue
            targets = set()
            if target_edges:
                targets.update(edges)
            if target_interior:
                targets.update(
                    (x, y)
                    for y in range(height)
                    for x in range(width)
                    if keep[y, x] and (x, y) not in edges
                )
            for x, y in targets:
                quadrant = (
                    ("upper-" if y < height / 2 else "lower-")
                    + ("left" if x < width / 2 else "right")
                )
                if quadrant not in quadrants:
                    continue
                sx = tile_column * width + x
                sy = tile_row * height + y
                if sy >= rgba.shape[0] or sx >= rgba.shape[1]:
                    continue
                source = tuple(int(value) for value in rgba[sy, sx, :3])
                rgba[sy, sx, :3] = tone_edge_pixel(
                    source,
                    red_offset,
                    green_offset,
                    blue_offset,
                    grayscale,
                    contrast,
                )
    return Image.fromarray(rgba, "RGBA")


def normalize_diamond_edges(
    sheet: Image.Image,
    columns: int,
    rows: int,
    width: int,
    height: int,
    sprite_indices: set[int],
    quadrants: set[str] | None = None,
) -> Image.Image:
    rgba = np.asarray(sheet.convert("RGBA"), dtype=np.uint8).copy()
    source = rgba.copy()
    keep = np.asarray(diamond_keep_mask(width, height), dtype=np.uint8) > 127
    edges = set(mask_edge_coordinates(width, height))
    if quadrants is None:
        quadrants = {"upper-left", "upper-right", "lower-left", "lower-right"}

    for tile_row in range(rows):
        for tile_column in range(columns):
            sprite_index = tile_row * columns + tile_column
            if sprite_index not in sprite_indices:
                continue
            for edge_x, edge_y in edges:
                quadrant = (
                    ("upper-" if edge_y < height / 2 else "lower-")
                    + ("left" if edge_x < width / 2 else "right")
                )
                if quadrant not in quadrants:
                    continue

                sx = tile_column * width + edge_x
                sy = tile_row * height + edge_y
                if sy >= rgba.shape[0] or sx >= rgba.shape[1]:
                    continue
                if source[sy, sx, 3] == 0:
                    continue

                original = source[sy, sx, :3].astype(np.float32)
                weighted = np.zeros(3, dtype=np.float64)
                total_weight = 0.0

                center_x = (width - 1) / 2
                center_y = (height - 1) / 2
                dx = center_x - edge_x
                dy = center_y - edge_y
                length = (dx * dx + dy * dy) ** 0.5
                normal_x = dx / length if length else 0
                normal_y = dy / length if length else 0

                samples = set()
                for oy in range(-3, 4):
                    for ox in range(-3, 4):
                        x = edge_x + ox
                        y = edge_y + oy
                        if 0 <= x < width and 0 <= y < height and keep[y, x]:
                            samples.add((x, y))
                for step in range(1, 7):
                    x = round(edge_x + normal_x * step)
                    y = round(edge_y + normal_y * step)
                    if 0 <= x < width and 0 <= y < height and keep[y, x]:
                        samples.add((x, y))

                for x, y in samples:
                    local_sx = tile_column * width + x
                    local_sy = tile_row * height + y
                    if source[local_sy, local_sx, 3] == 0:
                        continue
                    distance = ((x - edge_x) ** 2 + (y - edge_y) ** 2) ** 0.5
                    if distance > 6:
                        continue
                    color = source[local_sy, local_sx, :3].astype(np.float32)
                    color_distance = float(np.sum((color - original) ** 2))
                    spatial_weight = 1 / (1 + distance)
                    similarity_weight = np.exp(-color_distance / (2 * 45 ** 2))
                    weight = spatial_weight * similarity_weight
                    weighted += color * weight
                    total_weight += weight

                for neighbor_x, neighbor_y in edges:
                    if (neighbor_x, neighbor_y) == (edge_x, edge_y):
                        continue
                    neighbor_distance = (
                        (neighbor_x - edge_x) ** 2 + (neighbor_y - edge_y) ** 2
                    ) ** 0.5
                    if neighbor_distance > 2.5:
                        continue
                    neighbor_sx = tile_column * width + neighbor_x
                    neighbor_sy = tile_row * height + neighbor_y
                    if source[neighbor_sy, neighbor_sx, 3] == 0:
                        continue
                    color = source[neighbor_sy, neighbor_sx, :3].astype(np.float32)
                    color_distance = float(np.sum((color - original) ** 2))
                    weight = 0.25 / (1 + neighbor_distance)
                    weight *= np.exp(-color_distance / (2 * 45 ** 2))
                    weighted += color * weight
                    total_weight += weight

                if total_weight:
                    rgba[sy, sx, :3] = np.rint(weighted / total_weight).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")

def normalize_diamond(
    cell: Image.Image,
    width: int,
    height: int,
    alpha_threshold: int,
    apply_mask: bool,
    edge_cleanup: bool = False,
) -> Image.Image:
    resized = cell.resize((width, height), Image.Resampling.NEAREST)
    cleaned = clean_alpha(resized, alpha_threshold, fringe=True)
    keep_mask = diamond_keep_mask(width, height)

    if edge_cleanup:
        cleaned, _ = fill_mask_transparency(cleaned, keep_mask)
        cleaned = apply_diamond_kill_zone(cleaned, keep_mask)

    if apply_mask:
        cleaned = apply_diamond_kill_zone(cleaned, keep_mask)
    return cleaned


def mirror_differences(image: Image.Image) -> tuple[int, int, int]:
    alpha = np.asarray(image.getchannel("A"), dtype=np.int16)
    lr = int(np.abs(alpha - np.fliplr(alpha)).sum())
    ud = int(np.abs(alpha - np.flipud(alpha)).sum())
    rotation = int(np.abs(alpha - np.rot90(alpha, 2)).sum())
    return lr, ud, rotation


def normalize_prop(
    cell: Image.Image,
    canvas_width: int,
    canvas_height: int,
    alpha_threshold: int,
) -> Image.Image:
    cleaned = clean_alpha(cell, alpha_threshold, fringe=True)
    alpha = np.asarray(cleaned.getchannel("A"))
    ys, xs = np.where(alpha > 16)
    if not len(xs):
        return Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))

    bounds = (
        int(xs.min()),
        int(ys.min()),
        int(xs.max()) + 1,
        int(ys.max()) + 1,
    )
    sprite = cleaned.crop(bounds)
    scale = min(
        canvas_width / sprite.width,
        canvas_height / sprite.height,
    )
    if scale < 1:
        sprite = sprite.resize(
            (
                max(1, round(sprite.width * scale)),
                max(1, round(sprite.height * scale)),
            ),
            Image.Resampling.NEAREST,
        )

    canvas = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
    x = (canvas_width - sprite.width) // 2
    y = canvas_height - sprite.height
    canvas.paste(sprite, (x, y), sprite.getchannel("A"))
    return canvas


def enlarge_opaque_content(
    tile: Image.Image,
    percent: float,
    target_width: int,
    target_height: int,
) -> Image.Image:
    """Enlarge opaque content, then center-crop/pad it to the target canvas."""
    rgba = tile.convert("RGBA")
    alpha = np.asarray(rgba.getchannel("A"), dtype=np.uint8)
    ys, xs = np.where(alpha > 0)
    if not len(xs):
        return Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))

    bounds = (
        int(xs.min()),
        int(ys.min()),
        int(xs.max()) + 1,
        int(ys.max()) + 1,
    )
    content = rgba.crop(bounds)
    scale = max(1.0, 1.0 + percent / 100.0)
    enlarged_size = (
        max(1, round(content.width * scale)),
        max(1, round(content.height * scale)),
    )
    enlarged = content.resize(enlarged_size, Image.Resampling.NEAREST)

    target = Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))
    source_left = max(0, (enlarged.width - target_width) // 2)
    source_top = max(0, (enlarged.height - target_height) // 2)
    source_right = min(enlarged.width, source_left + target_width)
    source_bottom = min(enlarged.height, source_top + target_height)
    cropped = enlarged.crop((source_left, source_top, source_right, source_bottom))
    paste_x = (target_width - cropped.width) // 2
    paste_y = (target_height - cropped.height) // 2
    target.paste(cropped, (paste_x, paste_y))
    return target


def trim_and_stretch_processed_tile(
    tile: Image.Image,
    axis: str,
    side: str,
    point: str,
    stretch: bool = True,
    copy_width_delta: int = 0,
    copy_offset_x: int = 0,
    copy_offset_y: int = 0,
) -> Image.Image:
    rgba = tile.convert("RGBA")
    alpha = np.asarray(rgba.getchannel("A"), dtype=np.uint8)
    ys, xs = np.where(alpha > 0)
    if not len(xs):
        return rgba.copy()

    axis = axis.lower()
    side = side.lower()
    point = point.lower()
    if axis not in ("vertical", "horizontal"):
        raise ValueError("Trim axis must be vertical or horizontal")

    if point == "left":
        anchor_x = int(xs.min())
        candidates = np.where(xs == anchor_x)[0]
        anchor_y = int(ys[candidates[len(candidates) // 2]])
    elif point == "right":
        anchor_x = int(xs.max())
        candidates = np.where(xs == anchor_x)[0]
        anchor_y = int(ys[candidates[len(candidates) // 2]])
    elif point == "top":
        anchor_y = int(ys.min())
        candidates = np.where(ys == anchor_y)[0]
        anchor_x = int(xs[candidates[len(candidates) // 2]])
    else:
        anchor_y = int(ys.max())
        candidates = np.where(ys == anchor_y)[0]
        anchor_x = int(xs[candidates[len(candidates) // 2]])

    width, height = rgba.size
    if not stretch:
        return rgba.copy()

    rebuilt = rgba.copy()
    if axis == "vertical" and side in ("left", "right"):
        if side == "left":
            trim_count = min(width - 1, max(1, anchor_x))
            copy_width = max(1, trim_count + copy_width_delta)
            fill_left = anchor_x
            fill_right = min(width, fill_left + copy_width)
            if fill_right > fill_left:
                fill = rgba.crop((fill_left, 0, fill_right, height))
                rebuilt = rgba.copy()
                vertical_shift = max(0, height - anchor_y - 1) + copy_offset_y
                rebuilt.paste(fill, (copy_offset_x, vertical_shift), fill)
        else:
            trim_count = min(width - 1, max(1, width - anchor_x))
            copy_width = max(1, trim_count + copy_width_delta)
            fill_left = max(0, anchor_x - copy_width)
            if anchor_x > fill_left:
                fill = rgba.crop((fill_left, 0, anchor_x, height))
                rebuilt = rgba.copy()
                vertical_shift = max(0, height - anchor_y - 1) + copy_offset_y
                rebuilt.paste(fill, (anchor_x + copy_offset_x, vertical_shift), fill)
    elif axis == "horizontal" and side in ("top", "bottom"):
        if side == "top":
            trim_count = min(height - 1, max(1, anchor_y))
            copy_height = max(1, trim_count + copy_width_delta)
            fill_top = anchor_y
            fill_bottom = min(height, fill_top + copy_height)
            if fill_bottom > fill_top:
                fill = rgba.crop((0, fill_top, width, fill_bottom))
                rebuilt = rgba.copy()
                horizontal_shift = max(0, width - anchor_x - 1) + copy_offset_x
                rebuilt.paste(fill, (horizontal_shift, copy_offset_y), fill)
        else:
            trim_count = min(height - 1, max(1, height - anchor_y))
            copy_height = max(1, trim_count + copy_width_delta)
            fill_top = max(0, anchor_y - copy_height)
            if anchor_y > fill_top:
                fill = rgba.crop((0, fill_top, width, anchor_y))
                rebuilt = rgba.copy()
                horizontal_shift = max(0, width - anchor_x - 1) + copy_offset_x
                rebuilt.paste(fill, (horizontal_shift, anchor_y + copy_offset_y), fill)
    else:
        return rgba.copy()

    return rebuilt


def write_qa(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def process_sheet(args: argparse.Namespace) -> None:
    input_path = Path(args.input)
    workspace = input_path.parent
    output_dir = workspace / "output"
    mask_dir = workspace / "masks"
    qa_dir = workspace / "QA"

    output_path = (
        Path(args.output)
        if args.output
        else output_dir / f"{input_path.stem}.png"
    )
    qa_path = (
        Path(args.qa)
        if args.qa
        else qa_dir / f"{input_path.stem}.csv"
    )

    if not input_path.is_file():
        raise FileNotFoundError(f"Input sprite sheet does not exist: {input_path}")

    with Image.open(input_path) as opened:
        sheet = opened.convert("RGBA")

    column_sizes = split_axis(sheet.width, args.columns)
    row_sizes = split_axis(sheet.height, args.rows)
    source_sprite_width_min = min(column_sizes)
    source_sprite_width_max = max(column_sizes)
    source_sprite_height_min = min(row_sizes)
    source_sprite_height_max = max(row_sizes)

    if sheet.width % args.columns or sheet.height % args.rows:
        print(
            "WARNING: Sheet dimensions are not evenly divisible by the grid "
            "counts. Remainder pixels are assigned to the earlier cells "
            "in each row/column."
        )

    source_width_text = (
        str(column_sizes[0])
        if len(set(column_sizes)) == 1
        else f"{source_sprite_width_min}-{source_sprite_width_max}"
    )
    source_height_text = (
        str(row_sizes[0])
        if len(set(row_sizes)) == 1
        else f"{source_sprite_height_min}-{source_sprite_height_max}"
    )
    print(
        f"Source sheet: {sheet.width}x{sheet.height}; "
        f"grid: {args.columns}x{args.rows}; "
        f"source sprite/cell widths: {source_width_text}; "
        f"heights: {source_height_text}"
    )

    cells = extract_grid(sheet, args.columns, args.rows)
    targets = (
        ((args.prop_width, args.prop_height),)
        if args.mode == "props"
        else ((32, 16), (64, 32), (128, 64))
    )
    eligible_targets = [
        (target_width, target_height)
        for target_width, target_height in targets
        if source_sprite_width_min > target_width
        and source_sprite_height_min > target_height
    ]

    if not eligible_targets:
        print("No 32x16, 64x32, or 128x64 target is smaller than the source sprite.")
        return

    for target_width, target_height in eligible_targets:
        size_suffix = f"{target_width}x{target_height}"
        target_mask = mask_sheet(
            args.columns,
            args.rows,
            target_width,
            target_height,
        )
        mask_output = mask_dir / (
            f"{output_path.stem}_mask_{size_suffix}{output_path.suffix or '.png'}"
        )
        mask_dir.mkdir(parents=True, exist_ok=True)
        save_image(target_mask, mask_output)
        print(f"Diamond mask preview -> {mask_output}")

        if args.diamond_mask_only:
            continue

        if args.mode == "diamonds":
            processed = [
                normalize_diamond(
                    cell,
                    target_width,
                    target_height,
                    args.alpha_threshold,
                    args.apply_diamond_mask,
                    args.diamond_edge_cleanup,
                )
                for cell in cells
            ]
        else:
            processed = [
                normalize_prop(
                    cell,
                    target_width,
                    target_height,
                    args.alpha_threshold,
                )
                for cell in cells
            ]

        sheet_output = Image.new(
            "RGBA",
            (args.columns * target_width,
             args.rows * target_height),
            (0, 0, 0, 0),
        )
        for index, sprite in enumerate(processed):
            row, column = divmod(index, args.columns)
            sheet_output.paste(
                sprite,
                (column * target_width, row * target_height),
            )

        qa_rows = []
        for index, (source, sprite) in enumerate(zip(cells, processed)):
            row, column = divmod(index, args.columns)
            lr, ud, rotation = mirror_differences(sprite)
            qa_rows.append({
                "index": index,
                "row": row,
                "column": column,
                "source_sheet_width": sheet.width,
                "source_sheet_height": sheet.height,
                "source_sprite_width": source_width_text,
                "source_sprite_height": source_height_text,
                "target_sprite_width": target_width,
                "target_sprite_height": target_height,
                "source_coverage": round(alpha_coverage(source), 4),
                "output_coverage": round(alpha_coverage(sprite), 4),
                "lr_mirror_diff": lr,
                "ud_mirror_diff": ud,
                "180_rotation_diff": rotation,
                "warning": "empty_or_nearly_empty" if alpha_coverage(source) < args.empty_threshold else "",
            })

        cleanup_suffix = "_edgeclean" if args.diamond_edge_cleanup else ""
        target_output_dir = output_path.parent if args.output else output_dir
        target_qa_dir = qa_path.parent if args.qa else qa_dir
        target_output = target_output_dir / (
            f"{output_path.stem}{cleanup_suffix}_{size_suffix}"
            f"{output_path.suffix or '.png'}"
        )
        target_qa = target_qa_dir / (
            f"{qa_path.stem}{cleanup_suffix}_{size_suffix}"
            f"{qa_path.suffix or '.csv'}"
        )
        target_output.parent.mkdir(parents=True, exist_ok=True)
        target_qa.parent.mkdir(parents=True, exist_ok=True)
        save_image(sheet_output, target_output)
        write_qa(target_qa, qa_rows)
        print(
            f"Source sprite/cell widths: {source_width_text}; "
            f"Heights: {source_height_text}; "
            f"processed {len(processed)} cells -> {target_output} "
            f"({sheet_output.width}x{sheet_output.height})"
        )
        print(f"QA report -> {target_qa}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Clean and repack a known-grid generated sprite sheet. "
            "When the source sprite is larger, outputs 32x16, 64x32, "
            "and 128x64 sheets."
        )
    )
    parser.add_argument("--input", default="sprite_sheet.png")
    parser.add_argument(
        "--output",
        default=None,
        help="Optional base output name; defaults to the input base name",
    )
    parser.add_argument(
        "--qa",
        default=None,
        help="Optional base QA name; defaults to the input base name",
    )
    parser.add_argument("--columns", type=int, default=8)
    parser.add_argument("--rows", type=int, default=8)
    parser.add_argument("--mode", choices=("diamonds", "props"), default="diamonds")
    parser.add_argument("--prop-width", type=int, default=128)
    parser.add_argument("--prop-height", type=int, default=128)
    parser.add_argument("--alpha-threshold", type=int, default=128)
    parser.add_argument("--empty-threshold", type=float, default=0.01)
    parser.add_argument(
        "--apply-diamond-mask",
        action="store_true",
        help="Clip diamond output to a generated diamond mask",
    )
    parser.add_argument(
        "--diamond-edge-cleanup",
        action="store_true",
        help=(
            "Clean unexpected transparent pixels inside the integer diamond "
            "mask by averaging nearby opaque pixels"
        ),
    )
    parser.add_argument(
        "--diamond-mask-only",
        action="store_true",
        help="Output only mask sheets for review; do not output processed sheets or QA",
    )
    parser.add_argument(
        "--diamond-mask-approved",
        action="store_true",
        help="Confirm the reviewed diamond mask may be used by edge cleanup",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.columns < 1 or args.rows < 1:
        parser.error("columns and rows must be positive")
    if not 0 <= args.alpha_threshold <= 255:
        parser.error("alpha-threshold must be between 0 and 255")
    if not 0 <= args.empty_threshold <= 1:
        parser.error("empty-threshold must be between 0 and 1")
    if args.mode == "props" and (
        args.prop_width <= 0 or args.prop_height <= 0
    ):
        parser.error("prop dimensions must be positive")
    if args.diamond_edge_cleanup and not args.diamond_mask_approved:
        parser.error(
            "diamond-edge-cleanup requires --diamond-mask-approved "
            "after the mask preview has been reviewed"
        )

    process_sheet(args)


if __name__ == "__main__":
    main()
