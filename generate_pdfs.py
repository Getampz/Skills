"""
Generate PDF maps for the Georgetown TX Development Pipeline.

Pulls polygons from the City of Georgetown ArcGIS MapServer, then writes four
PDFs (in ./pdfs/) centered on Georgetown Urban Village (lat 30.6194, lng
-97.6458, intersection of Rockride Ln and SE Inner Loop):

    1_residential.pdf   Planning + Developing residential, color coded, with
                        per-tract callouts (Name, Proposed SF lots, Starts).
    2_multifamily.pdf   Planning multifamily, callouts with Proposed Apt Units.
    3_commercial.pdf    Developing commercial, callouts with Proposed Comm lots.
    4_appendix.pdf      One detail page per project (all fields + mini-map +
                        distance from Georgetown Urban Village).

Usage:
    pip install -r requirements.txt
    python generate_pdfs.py [--within-miles 5] [--no-basemap]

If field names in the source layer differ from the defaults below, edit
FIELD_ALIASES — the script picks the first present alias for each logical field.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests
from matplotlib import patches as mpatches
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Circle, Polygon as MplPolygon
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.ops import transform as shp_transform

# --- Configuration -----------------------------------------------------------

SERVICE_ROOT = (
    "https://gis.georgetown.org/arcgis/rest/services/"
    "SystemsEngineering/DevelopmentPipeline_WebMap/MapServer"
)

GUV_LAT, GUV_LNG = 30.6194, -97.6458  # Georgetown Urban Village
GUV_LABEL = "Georgetown Urban Village"

CLASSIFICATION_COLORS = {
    "1": "#90EE90",  # Planning - Residential
    "2": "#228B22",  # Developing - Residential
    "6": "#4169E1",  # Planning - Multifamily
    "7": "#D2691E",  # Developing - Commercial
}
CLASSIFICATION_LABELS = {
    "1": "Planning - Residential",
    "2": "Developing - Residential",
    "6": "Planning - Multifamily",
    "7": "Developing - Commercial",
}

# Logical field -> ordered list of acceptable source field names.
# Edit if the actual layer uses different names.
FIELD_ALIASES = {
    "name":               ["Name", "NAME", "ProjectName", "PROJECT_NAME", "SubdivisionName"],
    "classification":     ["Classification", "CLASSIFICATION", "Class", "ClassCode"],
    "proposed_sf":        ["ProposedSF", "Proposed_SF", "SF_Lots", "Proposed_Single_Family", "ProposedSingleFamily"],
    "proposed_apt":       ["ProposedApt", "Proposed_Apt", "AptUnits", "ProposedAptUnits", "Proposed_Multifamily"],
    "proposed_comm":      ["ProposedComm", "Proposed_Comm", "CommLots", "ProposedCommercial"],
    "starts":             ["Starts", "STARTS", "Started"],
    "available_lots":     ["AvailableLots", "Available_Lots", "Avail_Lots"],
    "cl_or_etj":          ["CLorETJ", "CL_or_ETJ", "Jurisdiction"],
    "utilities":          ["UtilitiesProvided", "Utilities_Provided", "Utilities"],
    "status_change_date": ["StatusChangeDate", "Status_Change_Date", "StatusDate"],
    "case_number":        ["CaseNumber", "Case_Number", "CaseNo", "CASE_NUMBER"],
}

OUTPUT_DIR = "pdfs"
METERS_PER_MILE = 1609.344

# --- ArcGIS plumbing ---------------------------------------------------------

UA = {"User-Agent": "Mozilla/5.0 (Georgetown Pipeline PDF Generator)"}


def discover_pipeline_layer() -> tuple[int, str]:
    """Find the polygon layer most likely to be the development pipeline."""
    r = requests.get(f"{SERVICE_ROOT}/layers", params={"f": "pjson"}, headers=UA, timeout=30)
    r.raise_for_status()
    data = r.json()
    candidates = []
    for layer in data.get("layers", []):
        if layer.get("geometryType") != "esriGeometryPolygon":
            continue
        name = (layer.get("name") or "").lower()
        score = 0
        for kw in ("pipeline", "subdivision", "project", "development"):
            if kw in name:
                score += 10
        if "limit" in name or "boundary" in name:
            score -= 50
        candidates.append((score, layer["id"], layer["name"]))
    candidates.sort(reverse=True)
    if not candidates:
        sys.exit("No polygon layers found in service.")
    _, lid, lname = candidates[0]
    print(f"Using layer {lid}: {lname}", file=sys.stderr)
    return lid, lname


def fetch_features(layer_id: int) -> dict[str, Any]:
    """Pull all features as GeoJSON in WGS84."""
    params = {
        "where": "1=1",
        "outFields": "*",
        "outSR": 4326,
        "f": "geojson",
    }
    r = requests.get(f"{SERVICE_ROOT}/{layer_id}/query", params=params, headers=UA, timeout=120)
    r.raise_for_status()
    gj = r.json()
    if "features" not in gj:
        sys.exit(f"Unexpected response: {gj}")
    print(f"Fetched {len(gj['features'])} features", file=sys.stderr)
    return gj


def pick(props: dict, logical: str) -> Any:
    for k in FIELD_ALIASES[logical]:
        if k in props and props[k] not in (None, ""):
            return props[k]
    return None


# --- Geometry helpers --------------------------------------------------------

WGS84_TO_WEBMERC = Transformer.from_crs(4326, 3857, always_xy=True).transform


def to_webmerc(geom):
    return shp_transform(WGS84_TO_WEBMERC, geom)


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    R = 3958.7613  # earth radius miles
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


@dataclass
class Project:
    name: str
    classification: str
    proposed_sf: Any
    proposed_apt: Any
    proposed_comm: Any
    starts: Any
    available_lots: Any
    cl_or_etj: Any
    utilities: Any
    status_change_date: Any
    case_number: Any
    geom: Any  # shapely geom in WGS84
    centroid_lat: float
    centroid_lng: float
    distance_miles: float

    @classmethod
    def from_feature(cls, feat: dict) -> "Project | None":
        geom = shape(feat["geometry"]) if feat.get("geometry") else None
        if geom is None or geom.is_empty:
            return None
        props = feat.get("properties", {}) or {}
        c = geom.centroid
        cls_val = pick(props, "classification")
        return cls(
            name=str(pick(props, "name") or "(unnamed)"),
            classification=str(cls_val) if cls_val is not None else "",
            proposed_sf=pick(props, "proposed_sf"),
            proposed_apt=pick(props, "proposed_apt"),
            proposed_comm=pick(props, "proposed_comm"),
            starts=pick(props, "starts"),
            available_lots=pick(props, "available_lots"),
            cl_or_etj=pick(props, "cl_or_etj"),
            utilities=pick(props, "utilities"),
            status_change_date=pick(props, "status_change_date"),
            case_number=pick(props, "case_number"),
            geom=geom,
            centroid_lat=c.y,
            centroid_lng=c.x,
            distance_miles=haversine_miles(GUV_LAT, GUV_LNG, c.y, c.x),
        )


def fmt_date(v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):
        try:
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, ValueError):
            return str(v)
    return str(v)


def fmt_num(v) -> str:
    if v is None or v == "":
        return "—"
    try:
        n = float(v)
        return f"{int(n)}" if n.is_integer() else f"{n:g}"
    except (TypeError, ValueError):
        return str(v)


# --- Plotting ----------------------------------------------------------------

def plot_polygon(ax, geom_wm, color, edgecolor="#222", lw=0.4, alpha=0.75):
    polys = geom_wm.geoms if isinstance(geom_wm, MultiPolygon) else [geom_wm]
    for p in polys:
        if not isinstance(p, Polygon):
            continue
        xy = list(p.exterior.coords)
        ax.add_patch(MplPolygon(xy, closed=True, facecolor=color, edgecolor=edgecolor,
                                linewidth=lw, alpha=alpha))


def draw_map(ax, projects, classifications, callout_fn, title, within_miles=None):
    guv_pt = to_webmerc(Point(GUV_LNG, GUV_LAT))
    gx, gy = guv_pt.x, guv_pt.y

    # 5-mile reference circle (always shown)
    radius_m = 5 * METERS_PER_MILE
    ax.add_patch(Circle((gx, gy), radius_m, fill=False, edgecolor="#888",
                        linestyle="--", linewidth=0.8))

    xs, ys = [gx - radius_m * 1.15, gx + radius_m * 1.15], [gy - radius_m * 1.15, gy + radius_m * 1.15]

    selected = [p for p in projects if p.classification in classifications]
    if within_miles is not None:
        selected = [p for p in selected if p.distance_miles <= within_miles]

    for p in selected:
        gwm = to_webmerc(p.geom)
        color = CLASSIFICATION_COLORS.get(p.classification, "#cccccc")
        plot_polygon(ax, gwm, color)
        c = gwm.centroid
        xs.extend([c.x]); ys.extend([c.y])
        label = callout_fn(p)
        if label:
            ax.annotate(label, (c.x, c.y), fontsize=5.5, ha="center", va="center",
                        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="#444",
                                  lw=0.3, alpha=0.85))

    # GUV marker
    ax.plot([gx], [gy], marker="*", markersize=12, color="#cc0000", zorder=5)
    ax.annotate(GUV_LABEL, (gx, gy), xytext=(8, 8), textcoords="offset points",
                fontsize=7, fontweight="bold", color="#cc0000")

    if xs and ys:
        pad = max(max(xs) - min(xs), max(ys) - min(ys)) * 0.05 or radius_m * 0.1
        ax.set_xlim(min(xs) - pad, max(xs) + pad)
        ax.set_ylim(min(ys) - pad, max(ys) + pad)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(title, fontsize=13, fontweight="bold")

    # Legend
    handles = [mpatches.Patch(color=CLASSIFICATION_COLORS[c],
                              label=f'{c} - {CLASSIFICATION_LABELS[c]}')
               for c in classifications]
    handles.append(mpatches.Patch(facecolor="none", edgecolor="#888",
                                  linestyle="--", label="5-mile radius"))
    ax.legend(handles=handles, loc="lower left", fontsize=7, framealpha=0.9)

    return len(selected)


def add_basemap(ax):
    try:
        import contextily as cx
        cx.add_basemap(ax, source=cx.providers.CartoDB.Positron, crs="EPSG:3857",
                       attribution_size=5)
    except Exception as e:
        print(f"  basemap skipped: {e}", file=sys.stderr)


def make_callout_residential(p: Project) -> str:
    return f"{p.name}\nLots: {fmt_num(p.proposed_sf)}  Started: {fmt_num(p.starts)}"


def make_callout_multifamily(p: Project) -> str:
    return f"{p.name}\nUnits: {fmt_num(p.proposed_apt)}  Started: {fmt_num(p.starts)}"


def make_callout_commercial(p: Project) -> str:
    return f"{p.name}\nLots: {fmt_num(p.proposed_comm)}  Started: {fmt_num(p.starts)}"


# --- PDF builders ------------------------------------------------------------

def pdf_single_map(path, projects, classifications, callout_fn, title, use_basemap, within_miles):
    with PdfPages(path) as pdf:
        fig, ax = plt.subplots(figsize=(11, 8.5))
        n = draw_map(ax, projects, classifications, callout_fn, title, within_miles)
        if use_basemap:
            add_basemap(ax)
        fig.text(0.5, 0.02, f"{n} projects shown  ·  Source: City of Georgetown ArcGIS  ·  "
                            f"Generated {datetime.now():%Y-%m-%d}",
                 ha="center", fontsize=7, color="#555")
        pdf.savefig(fig, bbox_inches="tight"); plt.close(fig)
    print(f"Wrote {path}  ({n} projects)", file=sys.stderr)


def pdf_appendix(path, projects, use_basemap, within_miles):
    if within_miles is not None:
        projects = [p for p in projects if p.distance_miles <= within_miles]
    projects = sorted(projects, key=lambda p: (p.classification, p.distance_miles))

    with PdfPages(path) as pdf:
        # Overview page
        fig, ax = plt.subplots(figsize=(11, 8.5))
        draw_map(ax, projects, list(CLASSIFICATION_COLORS.keys()),
                 lambda p: p.name, "Georgetown Development Pipeline — All Projects",
                 within_miles=within_miles)
        if use_basemap:
            add_basemap(ax)
        pdf.savefig(fig, bbox_inches="tight"); plt.close(fig)

        # One page per project
        for p in projects:
            fig = plt.figure(figsize=(11, 8.5))
            ax_map = fig.add_axes([0.05, 0.08, 0.45, 0.84])
            gwm = to_webmerc(p.geom)
            color = CLASSIFICATION_COLORS.get(p.classification, "#cccccc")
            plot_polygon(ax_map, gwm, color, lw=0.8, alpha=0.85)
            c = gwm.centroid
            buf = max(gwm.bounds[2] - gwm.bounds[0], gwm.bounds[3] - gwm.bounds[1]) * 1.5 or 500
            ax_map.set_xlim(c.x - buf, c.x + buf)
            ax_map.set_ylim(c.y - buf, c.y + buf)
            ax_map.set_aspect("equal"); ax_map.set_xticks([]); ax_map.set_yticks([])
            for s in ax_map.spines.values():
                s.set_visible(False)
            ax_map.set_title(p.name, fontsize=12, fontweight="bold")
            if use_basemap:
                add_basemap(ax_map)

            ax_info = fig.add_axes([0.55, 0.08, 0.42, 0.84])
            ax_info.axis("off")
            cls_label = CLASSIFICATION_LABELS.get(p.classification, p.classification or "—")
            rows = [
                ("Name", p.name),
                ("Classification", f"{p.classification} — {cls_label}" if p.classification else "—"),
                ("Proposed Single Family Lots", fmt_num(p.proposed_sf)),
                ("Proposed Apt Units", fmt_num(p.proposed_apt)),
                ("Proposed Commercial Lots", fmt_num(p.proposed_comm)),
                ("Starts", fmt_num(p.starts)),
                ("Available Lots", fmt_num(p.available_lots)),
                ("CL or ETJ", p.cl_or_etj or "—"),
                ("Utilities Provided", p.utilities or "—"),
                ("Status Change Date", fmt_date(p.status_change_date)),
                ("Case Number", p.case_number or "—"),
                ("Distance from GUV", f"{p.distance_miles:.2f} mi"),
            ]
            y = 0.98
            for label, val in rows:
                ax_info.text(0.0, y, f"{label}:", fontsize=9, fontweight="bold", va="top")
                ax_info.text(0.45, y, str(val), fontsize=9, va="top", wrap=True)
                y -= 0.065
            pdf.savefig(fig, bbox_inches="tight"); plt.close(fig)
    print(f"Wrote {path}  ({len(projects)} project pages)", file=sys.stderr)


# --- Main --------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--within-miles", type=float, default=None,
                    help="Filter projects to within N miles of Georgetown Urban Village.")
    ap.add_argument("--no-basemap", action="store_true",
                    help="Skip basemap tiles (faster, offline).")
    ap.add_argument("--cache", default=".pipeline_cache.geojson",
                    help="Path to cache the fetched GeoJSON.")
    ap.add_argument("--refresh", action="store_true", help="Ignore cache, refetch.")
    args = ap.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if not args.refresh and os.path.exists(args.cache):
        print(f"Loading cached features from {args.cache}", file=sys.stderr)
        with open(args.cache) as f:
            gj = json.load(f)
    else:
        layer_id, _ = discover_pipeline_layer()
        gj = fetch_features(layer_id)
        with open(args.cache, "w") as f:
            json.dump(gj, f)

    projects = [p for p in (Project.from_feature(f) for f in gj["features"]) if p]
    print(f"Parsed {len(projects)} projects with geometry", file=sys.stderr)

    use_basemap = not args.no_basemap

    pdf_single_map(
        f"{OUTPUT_DIR}/1_residential.pdf", projects,
        classifications=["1", "2"], callout_fn=make_callout_residential,
        title="Georgetown Pipeline — Residential (Planning vs Developing)",
        use_basemap=use_basemap, within_miles=args.within_miles)

    pdf_single_map(
        f"{OUTPUT_DIR}/2_multifamily.pdf", projects,
        classifications=["6"], callout_fn=make_callout_multifamily,
        title="Georgetown Pipeline — Multifamily (Planning)",
        use_basemap=use_basemap, within_miles=args.within_miles)

    pdf_single_map(
        f"{OUTPUT_DIR}/3_commercial.pdf", projects,
        classifications=["7"], callout_fn=make_callout_commercial,
        title="Georgetown Pipeline — Commercial (Developing)",
        use_basemap=use_basemap, within_miles=args.within_miles)

    pdf_appendix(
        f"{OUTPUT_DIR}/4_appendix.pdf", projects,
        use_basemap=use_basemap, within_miles=args.within_miles)


if __name__ == "__main__":
    main()
