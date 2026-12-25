"""Build a reproducible paired-reference image restoration benchmark.

Requires Pillow and NumPy. Original source files are never modified.
The input folder should contain manually screened, high-quality references.
"""
import argparse
import csv
import hashlib
import io
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps, __version__ as PIL_VERSION

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
RESAMPLE = Image.Resampling

# Fixed experimental conditions; not clinical safety thresholds.
DEGRADATIONS = {
    "gaussian_blur": {"mild": 1.8, "severe": 4.5},
    "motion_blur": {"mild": 7, "severe": 17},
    "low_light": {"mild": 0.65, "severe": 0.35},
    "gaussian_noise": {"mild": 8.0, "severe": 25.0},
    "jpeg_compression": {"mild": 45, "severe": 15},
    "low_resolution": {"mild": 2, "severe": 4},
}


def load_reference(path):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if min(im.size) < 64:
            raise ValueError("Image is smaller than 64 pixels on one side")
        if im.mode in ("RGBA", "LA") or "transparency" in im.info:
            raise ValueError("Transparent image; supply an opaque photograph")
        return im.convert("RGB")


def pixel_hash(image):
    header = f"{image.width}x{image.height}:RGB:".encode("ascii")
    return hashlib.sha256(header + image.tobytes()).hexdigest()


def case_seed(seed, reference_hash, degradation, severity):
    key = f"{seed}:{reference_hash}:{degradation}:{severity}".encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def degrade(image, kind, value, rng):
    if kind == "gaussian_blur":
        return image.filter(ImageFilter.GaussianBlur(radius=value)), {
            "radius_px": value
        }

    if kind == "motion_blur":
        # Average shifted samples along one randomly chosen axis.
        arr = np.asarray(image, dtype=np.float32)
        axis = int(rng.integers(0, 2))
        radius = value // 2
        pads = [(0, 0)] * 3
        pads[axis] = (radius, radius)
        padded = np.pad(arr, pads, mode="edge")
        result = np.zeros_like(arr)
        length = arr.shape[axis]
        for offset in range(value):
            slices = [slice(None)] * 3
            slices[axis] = slice(offset, offset + length)
            result += padded[tuple(slices)]
        result = np.clip(np.rint(result / value), 0, 255).astype(np.uint8)
        return Image.fromarray(result), {
            "kernel_length_px": value,
            "direction": "vertical" if axis == 0 else "horizontal",
        }

    if kind == "low_light":
        arr = np.asarray(image, dtype=np.float32)
        output = np.clip(np.rint(arr * value), 0, 255).astype(np.uint8)
        return Image.fromarray(output), {"intensity_multiplier": value}

    if kind == "gaussian_noise":
        arr = np.asarray(image, dtype=np.float32)
        noise = rng.normal(0, value, arr.shape)
        output = np.clip(np.rint(arr + noise), 0, 255).astype(np.uint8)
        return Image.fromarray(output), {"mean": 0, "sigma_8bit": value}

    if kind == "jpeg_compression":
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=value, subsampling=2)
        buffer.seek(0)
        with Image.open(buffer) as compressed:
            output = compressed.convert("RGB")
        # Save the decoded compressed pixels as PNG to avoid another
        # lossy encoding step during benchmark generation.
        return output, {"jpeg_quality": value, "subsampling": "4:2:0"}

    if kind == "low_resolution":
        width, height = image.size
        small_size = (max(1, width // value), max(1, height // value))
        small = image.resize(small_size, RESAMPLE.BOX)
        return small.resize(image.size, RESAMPLE.BICUBIC), {
            "downsample_factor": value,
            "downsampled_width": small_size[0],
            "downsampled_height": small_size[1],
            "upsample": "bicubic",
        }

    raise ValueError(f"Unknown degradation: {kind}")


def generate(dataset, output, limit, seed):
    dataset, output = dataset.resolve(), output.resolve()
    if not dataset.is_dir():
        raise ValueError(f"Dataset directory not found: {dataset}")
    if output == dataset or dataset in output.parents:
        raise ValueError("Output must be outside the input dataset")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Output must be a new or empty directory")

    files = sorted(
        (p for p in dataset.rglob("*") if p.is_file()
         and p.suffix.lower() in EXTENSIONS),
        key=lambda p: p.relative_to(dataset).as_posix(),
    )
    random.Random(seed).shuffle(files)
    if not files:
        raise ValueError("No supported image files found")

    output.mkdir(parents=True, exist_ok=True)
    (output / "reference").mkdir()
    (output / "degraded").mkdir()
    rows, skipped, seen = [], [], set()
    count = 0

    for path in files:
        if count >= limit:
            break
        relative_source = path.relative_to(dataset).as_posix()
        try:
            image = load_reference(path)
            ref_hash = pixel_hash(image)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            skipped.append({"source_file": relative_source, "reason": str(exc)})
            continue
        if ref_hash in seen:
            skipped.append({"source_file": relative_source, "reason": "Duplicate decoded pixels"})
            continue
        seen.add(ref_hash)
        count += 1
        ref_id = f"ref_{count:04d}"
        ref_path = Path("reference") / f"{ref_id}.png"
        image.save(output / ref_path, format="PNG")
        print(f"[{count}/{limit}] {relative_source}")

        for kind, levels in DEGRADATIONS.items():
            for severity, value in levels.items():
                derived_seed = case_seed(seed, ref_hash, kind, severity)
                rng = np.random.default_rng(derived_seed)
                modified, parameters = degrade(image, kind, value, rng)
                case_id = f"{ref_id}_{kind}_{severity}"
                degraded_path = Path("degraded") / kind / severity / f"{case_id}.png"
                destination = output / degraded_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                modified.save(destination, format="PNG")
                rows.append({
                    "case_id": case_id,
                    "reference_id": ref_id,
                    "source_file": relative_source,
                    "reference_path": ref_path.as_posix(),
                    "degraded_path": degraded_path.as_posix(),
                    "degradation": kind,
                    "severity": severity,
                    "parameters": json.dumps(parameters, sort_keys=True),
                    "seed": derived_seed,
                    "width": image.width,
                    "height": image.height,
                    "reference_sha256": ref_hash,
                    "degraded_sha256": pixel_hash(modified),
                })

    if not rows:
        raise ValueError("No usable reference images; inspect the input folder")

    with (output / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "seed": seed,
        "requested_references": limit,
        "references": count,
        "degraded_cases": len(rows),
        "conditions": DEGRADATIONS,
        "skipped_images": skipped,
        "versions": {"python": sys.version.split()[0],
                     "numpy": np.__version__, "pillow": PIL_VERSION},
        "note": "Synthetic paired-reference benchmark; not clinical ground truth.",
    }
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(f"Done: {count} references, {len(rows)} degraded images")
    print(f"Skipped: {len(skipped)}; manifest: {output / 'manifest.csv'}")
    if count < limit:
        print(f"Warning: only {count} usable unique references were available.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", "--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    try:
        generate(args.dataset, args.output, args.limit, args.seed)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
