"""Structured short-term conversation state.

The LLM never has to rely on raw chat history alone to resolve references: every product list, cart line,
delivery slot and order shown to the customer is recorded here with real database IDs.
"""
from __future__ import annotations

import datetime as dt
import secrets

from app.services.common import ServiceError, utcnow

PENDING_TTL_MINUTES = 15
PENDING_MAX_TURNS = 3
MAX_PRODUCT_MEMORY = 40


class AgentState:
    def __init__(self, data: dict | None, turn: int):
        self.d = data or {}
        self.turn = turn
        self.d.setdefault("last_list", None)
        self.d.setdefault("product_memory", {})
        self.d.setdefault("cart", [])
        self.d.setdefault("last_slots", None)
        self.d.setdefault("active_order", None)
        self.d.setdefault("pending_actions", [])
        self.d.setdefault("working_memory", {"current_goal": None, "missing_information": [], "notes": None})
        self.d.setdefault("held_slot", None)
        self.d.setdefault("selected", None)

    # ------------------------------------------------------------------ products
    def record_products(self, products: list[dict], source: str, recommended: bool = False) -> list[dict]:
        items = []
        for pos, p in enumerate(products, start=1):
            items.append({"position": pos, "product_id": p["product_id"], "name": p["name"], "price": p["price"],
                          "colors": [c["name"] for c in p.get("colors", [])], "sizes": p.get("sizes", [])})
            mem = self.d["product_memory"]
            mem[str(p["product_id"])] = {"name": p["name"], "price": p["price"], "category": p.get("category"),
                                         "last_shown_turn": self.turn, "recommended": recommended or mem.get(str(p["product_id"]), {}).get("recommended", False),
                                         "source": source}
        if len(self.d["product_memory"]) > MAX_PRODUCT_MEMORY:
            ordered = sorted(self.d["product_memory"].items(), key=lambda kv: kv[1]["last_shown_turn"], reverse=True)
            self.d["product_memory"] = dict(ordered[:MAX_PRODUCT_MEMORY])
        if items:
            self.d["last_list"] = {"turn": self.turn, "source": source, "items": items}
        return items

    def resolve_product(self, product_id: int | None, list_position: int | None) -> int:
        if product_id:
            return int(product_id)
        if list_position:
            ll = self.d.get("last_list")
            if not ll:
                raise ServiceError("no_list", "No product list has been shown yet in this conversation.")
            for it in ll["items"]:
                if it["position"] == int(list_position):
                    return it["product_id"]
            raise ServiceError("bad_position", f"The last list only has {len(ll['items'])} products.")
        raise ServiceError("product_required", "Provide product_id or list_position.")

    def select(self, product_id: int, variant_id: int | None = None, size: str | None = None, color: str | None = None):
        self.d["selected"] = {"product_id": product_id, "variant_id": variant_id, "size": size, "color": color, "turn": self.turn}

    # ------------------------------------------------------------------ images
    def record_images(self, ids: list[int]):
        imgs = self.d.setdefault("images", [])
        for i in ids:
            imgs.append({"attachment_id": i, "turn": self.turn})
        self.d["images"] = imgs[-10:]

    # ------------------------------------------------------------------ cart / slots / orders
    def record_cart(self, view: dict):
        self.d["cart"] = [{"cart_item_id": i["cart_item_id"], "product_id": i["product_id"], "variant_id": i["variant_id"],
                           "name": i["name"], "size": i["size"], "color": i["color"], "quantity": i["quantity"],
                           "unit_price": i["unit_price"]} for i in view.get("items", [])]

    def record_slots(self, slots: list[dict], purpose: str, order_number: str | None = None):
        self.d["last_slots"] = {"turn": self.turn, "purpose": purpose, "order_number": order_number,
                                "slots": [{"slot_id": s["slot_id"], "date": s["date"], "weekday": s["weekday"], "window": s["window"]} for s in slots]}

    def set_active_order(self, order_number: str):
        self.d["active_order"] = order_number

    # ------------------------------------------------------------------ pending actions
    # Several actions may await confirmation at once (e.g. "reschedule AND change the size").
    def create_pending(self, action_type: str, payload: dict, summary: str, target: str | None = None) -> dict:
        pa = {"id": "PA-" + secrets.token_hex(4).upper(), "type": action_type, "target": target, "payload": payload,
              "summary": summary, "created_turn": self.turn,
              "expires_at": (utcnow() + dt.timedelta(minutes=PENDING_TTL_MINUTES)).isoformat()}
        lst = [p for p in self.pendings() if not (p["type"] == action_type and p.get("target") == target)]
        lst.append(pa)
        self.d["pending_actions"] = lst[-4:]
        return pa

    def pendings(self) -> list[dict]:
        lst = self.d.get("pending_actions") or []
        alive = [p for p in lst if dt.datetime.fromisoformat(p["expires_at"]) >= utcnow()
                 and self.turn - p["created_turn"] <= PENDING_MAX_TURNS]
        self.d["pending_actions"] = alive
        return alive

    def require_confirmable(self, pending_action_id: str, action_type: str, customer_confirmation_quote: str,
                            latest_user_message: str) -> dict:
        """Backend-enforced confirmation rules (independent of the prompt)."""
        pa = next((p for p in self.pendings() if p["id"] == pending_action_id), None)
        if not pa:
            raise ServiceError("no_pending_action", "There is no matching action awaiting confirmation. Prepare it again first.")
        if pa["type"] != action_type:
            raise ServiceError("wrong_action_type", f"The pending action is '{pa['type']}', not '{action_type}'.")
        if pa["created_turn"] >= self.turn:
            raise ServiceError("confirmation_needed", "The customer has not yet seen and confirmed this summary. "
                               "Show the summary and wait for the customer's reply.")
        q = " ".join((customer_confirmation_quote or "").lower().split())
        msg = " ".join((latest_user_message or "").lower().split())
        if len(q) < 1 or q not in msg:
            raise ServiceError("confirmation_not_grounded", "customer_confirmation_quote must be copied from the customer's latest "
                               "message and express explicit agreement.")
        return pa

    def clear_pending(self, pending_action_id: str | None = None) -> int:
        before = len(self.pendings())
        self.d["pending_actions"] = [] if pending_action_id is None else [p for p in self.pendings() if p["id"] != pending_action_id]
        return before - len(self.d["pending_actions"])

    # ------------------------------------------------------------------ prompt rendering
    def render(self) -> str:
        lines = []
        ll = self.d.get("last_list")
        if ll:
            age = self.turn - ll["turn"]
            lines.append(f"LAST PRODUCT LIST SHOWN ({ll['source']}, {age} turn(s) ago) - use list_position or product_id:")
            for it in ll["items"]:
                lines.append(f"  [{it['position']}] product_id={it['product_id']} | {it['name']} | ${it['price']:.2f} | colors: {', '.join(it['colors'][:5])} | sizes: {', '.join(it['sizes'][:8])}")
        mem = self.d.get("product_memory") or {}
        if mem:
            recent = sorted(mem.items(), key=lambda kv: kv[1]["last_shown_turn"], reverse=True)[:15]
            lines.append("PRODUCTS DISCUSSED EARLIER (most recent first; 'recommended' = suggested by you):")
            for pid, m in recent:
                lines.append(f"  product_id={pid} | {m['name']} | ${m['price']:.2f} | shown turn {m['last_shown_turn']}{' | recommended' if m.get('recommended') else ''}")
        if self.d.get("selected"):
            s = self.d["selected"]
            lines.append(f"LAST SELECTED: product_id={s['product_id']} variant_id={s.get('variant_id')} size={s.get('size')} color={s.get('color')}")
        if self.d.get("cart"):
            lines.append("CART (as of last cart operation; call get_cart for live data):")
            for c in self.d["cart"]:
                lines.append(f"  cart_item_id={c['cart_item_id']} | {c['name']} | {c['size']} / {c['color']} | qty {c['quantity']} | ${c['unit_price']:.2f}")
        ls = self.d.get("last_slots")
        if ls:
            lines.append(f"LAST DELIVERY SLOTS SHOWN (purpose: {ls['purpose']}{', order ' + ls['order_number'] if ls.get('order_number') else ''}):")
            for s in ls["slots"][:12]:
                lines.append(f"  slot_id={s['slot_id']} | {s['weekday']} {s['date']} {s['window']}")
        if self.d.get("held_slot"):
            h = self.d["held_slot"]
            lines.append(f"HELD SLOT FOR CHECKOUT: slot_id={h['slot_id']} {h['date']} {h['window']} (hold expires {h['expires_at']})")
        if self.d.get("images"):
            lines.append("IMAGES SHARED BY THE CUSTOMER: " + ", ".join(f"attachment_id={i['attachment_id']} (turn {i['turn']})" for i in self.d["images"]))
        if self.d.get("active_order"):
            lines.append(f"ORDER CURRENTLY DISCUSSED: {self.d['active_order']}")
        pas = self.pendings()
        if pas:
            for pa in pas:
                lines.append(f"PENDING ACTION AWAITING CUSTOMER CONFIRMATION: id={pa['id']} type={pa['type']} created turn {pa['created_turn']}: {pa['summary']}")
        else:
            lines.append("PENDING ACTIONS: none")
        wm = self.d.get("working_memory") or {}
        if wm.get("current_goal") or wm.get("missing_information") or wm.get("notes"):
            lines.append(f"WORKING MEMORY: goal={wm.get('current_goal')} | missing={wm.get('missing_information')} | notes={wm.get('notes')}")
        return "\n".join(lines) if lines else "(empty)"
