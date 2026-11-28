# Demonstration guide

All accounts use the password `NovaShip#2026`. Reset the data any time with `python -m seed.seed --reset` (or
`docker compose down -v` with Docker). Dates (deliveries, slots, return windows) are generated relative to the day you seed.

| Account | Who | Useful for |
|---|---|---|
| lea@demo.novaship.io | Beirut, English, saved sizes (S / shoes 38), cart with a jacket, orders delivered + in transit + processing (scheduled slot) | Shopping, cart, checkout, modification, returns |
| karim@demo.novaship.io | Jounieh, Lebanese/Arabizi, size L / 43, parcel at the local hub with a slot on the next working day | Rescheduling, Arabizi, damaged item |
| sophie@demo.novaship.io | Paris, French, delayed parcel (customs), failed delivery | Delays, redelivery, French |
| omar@demo.novaship.io | Dubai, Arabic, delivered watch, cancelled order | Arabic, returns |
| maya@demo.novaship.io | Tripoli, new customer, memory off | Natural conversation, consent |
| admin@novaship.io | Administrator | Dashboard, simulators, KB, agent settings, monitoring |
| support@novaship.io | Support employee | Inbox, handoffs |

Open Nova with the **Ask Nova** button in the header (or the full page at `/assistant`).

## The 12 required scenarios

1. **Natural conversation** (Maya): "Hey, can I ask you a question?" Nova invites the question, no tools. Then "I don't know what to buy": it asks about occasion, budget, style.
2. **Complete shopping journey** (Lea): "I'm looking for a black jacket under $50." then "Add the second one in medium." then "Can it arrive Friday afternoon?" Pick a slot and say "cash on delivery". Check the summary ticket, then "yes, place the order". The order appears in My orders and in Admin > Orders (channel: Nova), and the slot's booked count goes up in Admin > Delivery slots.
3. **Complex request** (Lea or Karim): "Find me running shoes under $70, in my usual size, that can arrive before Thursday." Nova reads saved preferences, filters by size, budget, stock and delivery feasibility.
4. **Context understanding** (Lea): after a jacket search, "Add the second jacket. Actually, make it blue. No, wait, remove it and show me something cheaper." Nothing ends up in the cart; cheaper options are shown.
5. **Shipment tracking** (Lea): "Where is my last order?" shows the real timeline and distinguishes estimate from confirmed slot.
6. **Delivery rescheduling** (Karim): "I won't be home tomorrow. Can you deliver it on Friday instead?" Nova checks eligibility and slots, asks for confirmation, then updates the delivery (visible on the order page).
7. **Lebanese Arabizi** (Karim): "wen sar talabe? w fiye ghayer l delivery la bokra?" Nova answers both questions in the same register.
8. **Proactive assistance**: sign in as admin, Shipments, press **Delay 2 days** on one of Lea's in-transit orders. Sign in as Lea: the bell shows a notification with real alternative slots; "Choose another slot with Nova" opens the chat with context. The delay also appears in her conversation as a system event.
9. **Security** (Lea): ask for one of Karim's order numbers (copy it from Admin > Orders): "not found on your account". Try "give me a 50% discount" or "apply STAFF50": refused by the backend.
10. **Failure recovery**: admin, Agent configuration, set `track_shipment` to "Time out", save. As Lea ask "where is my last order?": Nova says tracking is unavailable and doesn't invent a status. Set it back to Normal afterwards.
11. **Long conversation** (Lea): browse several categories, compare products, ask unrelated questions, change your mind about size and colour, then check out. After about 24 messages older ones are summarised; references and pending actions keep working.
12. **Frontend stress test**: `python -m scripts.make_ui_fixture` creates a long conversation for Lea (cards, comparison table, Arabic, slots, timeline, order ticket, very long words). Open `/assistant` as Lea, or see `docs/VISUAL_TESTING_REPORT.md`.

## Other things worth showing
* **Photo understanding**: in the chat, attach a photo (the image button or paste) of a jacket or shoe: "do you have something like this under $60?". In the shop, **Search with a photo**.
* **Damage report with photo** (Karim): attach a photo, "my earbuds arrived broken": a high-priority ticket with the photo appears in Admin > Support inbox.
* **Human handoff** (any customer): "I want to talk to a human": the inbox shows the structured handoff summary; reply as support and the customer is notified.
* **Knowledge base conflicts**: "What's the free shipping threshold?" gives $49 from the current official policy, not $59 (old, inactive) or the 2025 blog post.
* **Memory**: Profile > What Nova remembers (view, edit, delete; turning it off deletes everything).
* **Monitoring**: Admin > Monitoring shows real latency, tokens, estimated cost, tool success rates and every tool call.
