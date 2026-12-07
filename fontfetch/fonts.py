"""Opening a font file the way the bank saw it (including the weight of variable fonts)."""
from PIL import ImageFont


def open_font(path, size, weight=None, index=0):
    f = ImageFont.truetype(str(path), size, index=index)
    if weight is not None:
        try:
            axes = f.get_variation_axes()
            vals = []
            for a in axes:
                name = a["name"].decode("latin-1").lower() if isinstance(a["name"], bytes) else str(a["name"]).lower()
                v = a["default"]
                if "weight" in name or name == "wght":
                    v = min(max(weight, a["minimum"]), a["maximum"])
                vals.append(v)
            f.set_variation_by_axes(vals)
        except Exception:
            pass  # not a variable font
    return f
