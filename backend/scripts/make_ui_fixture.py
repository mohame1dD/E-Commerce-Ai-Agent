"""UI TEST FIXTURE (not model output): builds a long assistant conversation for Lea using the scripted test double driving
the REAL tools, so the chat UI can be stress-tested in a browser without an LLM. Prints the conversation id.

    python -m scripts.make_ui_fixture
"""
import datetime as dt

from sqlalchemy import select

from app.agent.llm import LLMResponse, ScriptedProvider, ToolCall
from app.agent.runner import run_turn
from app.db import SessionLocal
from app.models import Conversation, Customer, Order, User

LONG_EN = ("Here's a detailed breakdown so you can decide calmly. " * 6).strip()
LONG_AR = ("شكراً لتواصلك معنا. هذه السترة السوداء مناسبة للجامعة والسفر، وخامتها مريحة وتتحمل الاستعمال اليومي. "
           "التوصيل إلى بيروت متاح يوم الجمعة بعد الظهر حسب الأماكن المتوفرة، ويمكنك الدفع نقداً عند الاستلام. ") * 3
MIXED = "Sure! الجاكيت الـ black بمقاس M موجود، and it can arrive on Friday بين الساعة 3 و 6 مساءً."
TABLE = ("| Size | Chest (cm) | Typical fit notes for this particular jacket family, written long on purpose |\n|---|---|---|\n"
         "| S | 87-92 | Close to the body, good with a t-shirt underneath |\n| M | 93-98 | Regular fit, room for a hoodie |\n"
         "| L | 99-105 | Relaxed, roomy layering |")


def script_for(steps):
    steps = list(steps)

    def run(system, messages, tools):
        st = steps.pop(0) if steps else "OK"
        if callable(st):
            st = st(messages)
        if isinstance(st, str):
            return LLMResponse(text=st)
        return LLMResponse(tool_calls=[ToolCall(f"x{i}{len(steps)}", n, a(messages) if callable(a) else a) for i, (n, a) in enumerate(st)])
    return ScriptedProvider(run)


def last(messages, name):
    import json
    ids = {tc["id"]: tc["name"] for m in messages if m["role"] == "assistant" for tc in (m.get("tool_calls") or [])}
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool" and ids.get(m["tool_call_id"]) == name][-1]


def main():
    db = SessionLocal()
    lea = db.scalar(select(Customer).join(User).where(User.email == "lea@demo.novaship.io"))
    conv = Conversation(customer_id=lea.id, state={}, title="UI stress test fixture")
    db.add(conv)
    db.flush()
    fri = (dt.date.today() + dt.timedelta(days=(4 - dt.date.today().weekday()) % 7 or 7)).isoformat()
    order = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "shipped"))
    turns = [
        ("Hey, can I ask you a question?", ["Of course! What would you like to know?"]),
        ("I'm looking for a black jacket under $50, something I can wear to university every day and also when I travel, ideally with pockets",
         [[("search_products", {"query": "jacket", "colors": ["Black"], "max_price": 50, "limit": 6})],
          f"Here are six black jackets under $50 that work for university and travel.\n\n{LONG_EN}\n\n- **Pockets:** most have zip pockets\n- **Fit:** relaxed, easy to layer\n- **Care:** machine washable"]),
        ("compare the first three", [lambda m: [("compare_products", {"list_positions": [1, 2, 3]})], "Side by side:"]),
        ("بدي أعرف إذا بيوصل يوم الجمعة", [[("get_available_delivery_slots", {"date": fri, "date_to": fri, "part_of_day": "afternoon"})], LONG_AR]),
        ("what's in my cart and how much is shipping?", [[("get_cart", {})], f"Here's your cart.\n\n{TABLE}"]),
        ("mix languages test", [MIXED]),
        (f"where is order {order.order_number}?", [[("track_shipment", {"order_number": order.order_number})],
                                                   "Your parcel is in transit. The estimate below is not a confirmed slot."]),
        ("checkout with standard delivery and cash", [[("prepare_order", {"shipping_method": "standard", "payment_method": "cod"})],
                                                      "Here's your order summary. Shall I place it?"]),
        ("A very long message to test wrapping: " + "supercalifragilisticexpialidocious" * 4 + " https://example.com/" + "a" * 120,
         ["Got it. Long words and URLs like that should wrap instead of breaking the layout."]),
    ]
    for text, steps in turns:
        run_turn(db, lea, conv, text, provider=script_for(steps))
    db.commit()
    print(conv.id)


if __name__ == "__main__":
    main()
