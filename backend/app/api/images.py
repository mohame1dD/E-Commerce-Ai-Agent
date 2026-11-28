"""Clearly labelled ILLUSTRATIVE product images, generated as SVG (no third-party photos, so no licensing issues)."""
import re

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Product

router = APIRouter()

SHAPES = {
    "jacket": "M70 40 L100 30 L130 40 L160 60 L150 95 L138 90 L138 170 L62 170 L62 90 L50 95 L40 60 Z M100 30 L100 170",
    "blazer": "M70 40 L100 34 L130 40 L160 62 L150 98 L138 92 L138 172 L62 172 L62 92 L50 98 L40 62 Z M100 34 L88 80 L100 120 L112 80 Z",
    "shirt": "M72 42 L100 34 L128 42 L158 62 L148 90 L136 84 L136 170 L64 170 L64 84 L52 90 L42 62 Z M100 34 L92 48 L100 60 L108 48 Z",
    "tshirt": "M75 42 Q100 52 125 42 L160 62 L148 88 L135 82 L135 168 L65 168 L65 82 L52 88 L40 62 Z",
    "hoodie": "M72 50 Q100 20 128 50 L160 68 L150 100 L138 94 L138 170 L62 170 L62 94 L50 100 L40 68 Z M85 50 Q100 70 115 50",
    "pants": "M68 34 L132 34 L138 172 L108 172 L100 80 L92 172 L62 172 Z",
    "shorts": "M64 54 L136 54 L144 130 L108 130 L100 92 L92 130 L56 130 Z",
    "dress": "M82 32 L118 32 L112 70 L148 172 L52 172 L88 70 Z M88 70 L112 70",
    "skirt": "M74 60 L126 60 L152 160 L48 160 Z",
    "shoe": "M30 120 L70 112 L100 92 L120 96 L126 116 L172 126 L174 146 L30 146 Z M30 138 L174 138",
    "boot": "M60 50 L104 50 L106 116 L160 128 L162 150 L58 150 Z",
    "heel": "M40 140 L58 110 L108 104 L150 120 L160 140 L150 142 L146 128 L60 128 L50 146 Z",
    "backpack": "M62 60 Q100 30 138 60 L144 168 L56 168 Z M76 100 L124 100 L124 140 L76 140 Z",
    "tote": "M48 76 L152 76 L144 168 L56 168 Z M74 76 Q74 40 100 40 Q126 40 126 76",
    "crossbody": "M56 96 L144 96 L140 158 L60 158 Z M56 96 L100 30 L144 96",
    "scarf": "M60 40 L140 40 L140 70 L112 70 L118 170 L92 170 L86 70 L60 70 Z",
    "belt": "M24 92 L176 92 L176 112 L24 112 Z M86 86 L114 86 L114 118 L86 118 Z",
    "glasses": "M30 96 Q30 132 64 132 Q92 132 92 100 L108 100 Q108 132 136 132 Q170 132 170 96 Z",
    "watch": "M84 30 L116 30 L116 70 L84 70 Z M84 130 L116 130 L116 170 L84 170 Z M100 64 A36 36 0 1 0 100.1 64 Z",
    "cap": "M50 120 Q50 60 100 60 Q150 60 150 120 Z M140 120 L182 132 L140 132 Z",
    "jewel": "M100 40 A50 50 0 1 0 100.1 40 Z M100 60 A30 30 0 1 1 99.9 60 Z",
    "wallet": "M40 70 L160 70 L160 140 L40 140 Z M120 92 L160 92 L160 118 L120 118 Z",
    "tie": "M88 30 L112 30 L106 50 L122 150 L100 172 L78 150 L94 50 Z",
    "blanket": "M40 60 L160 60 L160 150 L40 150 Z M40 84 L160 84 M40 108 L160 108 M40 132 L160 132",
    "cushion": "M46 56 Q100 42 154 56 Q144 100 154 144 Q100 158 46 144 Q56 100 46 56 Z",
    "candle": "M66 80 L134 80 L134 166 L66 166 Z M100 44 Q112 60 100 74 Q88 60 100 44 Z",
    "mug": "M56 64 L130 64 L126 166 L60 166 Z M130 84 Q164 84 164 112 Q164 140 128 140",
    "lamp": "M64 40 L136 40 L154 104 L46 104 Z M96 104 L104 104 L104 156 L96 156 Z M70 156 L130 156 L130 168 L70 168 Z",
    "basket": "M42 82 L158 82 L144 166 L56 166 Z M42 82 Q100 40 158 82",
    "phone": "M70 26 L130 26 Q140 26 140 36 L140 164 Q140 174 130 174 L70 174 Q60 174 60 164 L60 36 Q60 26 70 26 Z M88 36 L112 36",
    "earbuds": "M58 70 A22 22 0 1 0 58.1 70 Z M54 112 L62 112 L62 160 L54 160 Z M142 70 A22 22 0 1 0 142.1 70 Z M138 112 L146 112 L146 160 L138 160 Z",
    "cable": "M40 150 Q40 50 100 100 Q160 150 160 50 M150 40 L170 40 L170 60 L150 60 Z M30 150 L50 150 L50 170 L30 170 Z",
    "powerbank": "M64 30 L136 30 L136 170 L64 170 Z M88 150 L112 150",
    "sleeve": "M36 60 L164 60 L164 150 L36 150 Z M36 60 L100 104 L164 60",
    "speaker": "M50 60 L150 60 Q164 60 164 74 L164 140 Q164 154 150 154 L50 154 Q36 154 36 140 L36 74 Q36 60 50 60 Z M100 80 A26 26 0 1 0 100.1 80 Z",
}


@router.get("/images/product/{product_id}.svg")
def product_image(product_id: int, c: str | None = None, db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    sil = (p.image_style or {}).get("silhouette", "tshirt") if p else "tshirt"
    color = "#" + c if c and re.fullmatch(r"[0-9A-Fa-f]{6}", c) else (p.image_style.get("hex", "#888888") if p else "#888888")
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    stroke = "#1f2937" if lum > 150 else "#f9fafb"
    bg = "#f4f1ec" if lum < 200 else "#e9e5de"
    path = SHAPES.get(sil, SHAPES["tshirt"])
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" role="img" aria-label="Illustrative image">
<rect width="200" height="200" fill="{bg}"/>
<path d="{path}" fill="{color}" stroke="{stroke}" stroke-width="2.5" stroke-linejoin="round" fill-rule="evenodd"/>
<rect x="6" y="182" width="74" height="13" rx="6.5" fill="#ffffffcc"/>
<text x="43" y="191.5" font-family="Arial, sans-serif" font-size="7.5" text-anchor="middle" fill="#374151">Illustrative image</text>
</svg>"""
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})
