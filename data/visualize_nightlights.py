"""
NASA Black Marble / VIIRS nightlight TIFF visualizer.

Usage:
    python visualize_nightlights.py path/to/file.tif
    python visualize_nightlights.py          # opens a file-picker dialog
"""

import sys
import argparse
import warnings
from pathlib import Path

import numpy as np
import rasterio
import matplotlib.pyplot as plt
import geopandas as gpd
from shapely.geometry import box
import cartopy.io.shapereader as shpreader


# ── helpers ───────────────────────────────────────────────────────────────────

def pick_file() -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        path = filedialog.askopenfilename(
            title="Select a nightlight TIFF",
            filetypes=[("GeoTIFF files", "*.tif *.tiff"), ("All files", "*.*")],
        )
        root.destroy()
        if not path:
            print("No file selected — exiting.")
            sys.exit(0)
        return path
    except Exception as exc:
        print(f"File picker unavailable ({exc}). Pass the file path as a CLI argument.")
        sys.exit(1)


def load_tiff(tif_path: str):
    """Read band-1, mask nodata/negatives → NaN, return (data, bounds)."""
    with rasterio.open(tif_path) as src:
        data = src.read(1).astype(np.float32)
        bounds = src.bounds
        nodata = src.nodata

    if nodata is not None:
        data[data == nodata] = np.nan
    data[data < 0] = np.nan

    return data, bounds


def _resolve_name(row, gdf, *cols):
    for col in cols:
        if col in gdf.columns:
            val = str(row.get(col, "")).strip()
            if val and val.lower() not in ("none", "nan", ""):
                return val
    return "unknown"


def fetch_boundaries(bounds):
    """
    Use cartopy's auto-downloading Natural Earth shapefiles (cached locally).
    Returns (countries_gdf, states_gdf, country_names) where all three cover
    every country whose geometry intersects the TIFF bounding box.
    """
    tiff_box = box(bounds.left, bounds.bottom, bounds.right, bounds.top)

    # ── countries (10 m) ──────────────────────────────────────────────────────
    print("  Downloading/caching Natural Earth country boundaries …")
    country_shp = shpreader.natural_earth(
        resolution="10m", category="cultural", name="admin_0_countries"
    )
    countries = gpd.read_file(country_shp).to_crs("EPSG:4326")

    # Keep ALL countries that intersect the TIFF bbox
    countries_in_bbox = countries[countries.geometry.intersects(tiff_box)].copy()
    if countries_in_bbox.empty:
        # Extreme fallback: use the single nearest centroid
        countries["_dist"] = countries.geometry.centroid.distance(tiff_box.centroid)
        countries_in_bbox = countries.nsmallest(1, "_dist").copy()

    country_names = [
        _resolve_name(row, countries_in_bbox, "NAME", "ADMIN", "NAME_LONG", "name")
        for _, row in countries_in_bbox.iterrows()
    ]
    print(f"  → {len(country_names)} country/ies found: {', '.join(country_names)}")

    # ── states / provinces (10 m) ─────────────────────────────────────────────
    print("  Downloading/caching Natural Earth state/province boundaries …")
    states_shp = shpreader.natural_earth(
        resolution="10m", category="cultural", name="admin_1_states_provinces"
    )
    all_states = gpd.read_file(states_shp).to_crs("EPSG:4326")

    # Keep ALL states that intersect the TIFF bbox — no per-country filtering needed
    states_in_bbox = all_states[all_states.geometry.intersects(tiff_box)].copy()

    if states_in_bbox.empty:
        print("  Warning: no state/province boundaries found inside the TIFF extent.")

    return countries_in_bbox, states_in_bbox, country_names


def safe_filename(name: str) -> str:
    return "".join(c if c.isalnum() or c in " _-" else "_" for c in name).strip()


# ── visualisation ─────────────────────────────────────────────────────────────

def visualize(tif_path: str, output_dir: str | None = None):
    tif_path = str(Path(tif_path).resolve())
    print(f"Reading: {tif_path}")
    data, bounds = load_tiff(tif_path)

    print("Fetching boundaries …")
    countries_gdf, states_gdf, country_names = fetch_boundaries(bounds)
    print(f"  states found: {len(states_gdf)}")

    # ── log-normalise ─────────────────────────────────────────────────────────
    valid = data[np.isfinite(data)]
    if valid.size == 0:
        raise ValueError("TIFF contains no valid (non-nodata) pixels.")

    p_high = float(np.percentile(valid, 99))
    data_clipped = np.clip(data, 0, p_high)
    log_data = np.log1p(data_clipped)
    log_max = np.log1p(p_high) if p_high > 0 else 1.0

    # ── figure ────────────────────────────────────────────────────────────────
    fig, ax = plt.subplots(figsize=(12, 10), facecolor="black")
    ax.set_facecolor("black")

    extent = [bounds.left, bounds.right, bounds.bottom, bounds.top]
    img = ax.imshow(
        log_data,
        origin="upper",
        extent=extent,
        cmap="inferno",
        vmin=0,
        vmax=log_max,
        interpolation="bilinear",
        aspect="auto",
    )

    # ── state / province borders (white, thin, semi-transparent) ─────────────
    if not states_gdf.empty:
        states_gdf.boundary.plot(
            ax=ax,
            edgecolor="white",
            linewidth=0.45,
            alpha=0.55,
            facecolor="none",
        )

    # ── country borders (cyan, slightly thicker) ─────────────────────────────
    countries_gdf.boundary.plot(
        ax=ax,
        edgecolor="cyan",
        linewidth=1.0,
        facecolor="none",
    )

    # ── axes cosmetics ────────────────────────────────────────────────────────
    ax.set_xlim(bounds.left, bounds.right)
    ax.set_ylim(bounds.bottom, bounds.top)
    ax.tick_params(colors="white", labelsize=8)
    for spine in ax.spines.values():
        spine.set_edgecolor("white")
    ax.set_xlabel("Longitude", color="white", fontsize=9)
    ax.set_ylabel("Latitude", color="white", fontsize=9)
    title_str = " & ".join(country_names) if country_names else "Unknown"
    ax.set_title(
        f"NASA Black Marble — {title_str} Nightlights",
        color="white",
        fontsize=14,
        pad=12,
    )

    # ── colorbar ─────────────────────────────────────────────────────────────
    tick_raw = np.array([0, 0.01, 0.1, 1, 10, 100, p_high])
    tick_raw = tick_raw[tick_raw <= p_high]
    if len(tick_raw) < 2:
        tick_raw = np.linspace(0, p_high, 5)
    tick_log = np.log1p(tick_raw)

    cbar = fig.colorbar(img, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_ticks(tick_log)
    cbar.set_ticklabels([f"{v:.3g}" for v in tick_raw])
    cbar.set_label("Radiance (nW·cm⁻²·sr⁻¹)", color="white", fontsize=9)
    cbar.ax.tick_params(colors="white", labelsize=7)
    cbar.outline.set_edgecolor("white")

    plt.tight_layout()

    # ── save ──────────────────────────────────────────────────────────────────
    file_label = "_".join(safe_filename(n) for n in country_names) if country_names else "unknown"
    out_dir = Path(output_dir) if output_dir else Path(tif_path).parent
    out_path = out_dir / f"nightlights_{file_label}.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight", facecolor="black")
    print(f"Saved: {out_path}")
    plt.show()
    plt.close(fig)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Visualize NASA nightlight GeoTIFF with country + state boundary overlay."
    )
    parser.add_argument(
        "tif",
        nargs="?",
        help="Path to the GeoTIFF file (omit to open a file-picker dialog).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory to save the PNG (default: same folder as the TIFF).",
    )
    args = parser.parse_args()
    tif_path = args.tif if args.tif else pick_file()
    visualize(tif_path, output_dir=args.output_dir)


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    main()
