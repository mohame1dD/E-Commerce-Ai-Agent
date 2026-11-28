# API reference

Generated from the FastAPI app. Interactive docs: run the backend and open http://localhost:8000/docs.
Full machine-readable spec: `docs/openapi.json`.

Auth: `POST /api/auth/login` returns a JWT; send `Authorization: Bearer <token>`. Roles: customer, support, admin.
Errors: `{"error": {"code", "message", "details?"}}` with a meaningful HTTP status.

## customer

| Method | Path | Summary |
|---|---|---|
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/register` | Register |
| GET | `/api/auth/me` | Me |
| GET | `/api/categories` | Categories |
| GET | `/api/products` | Products |
| POST | `/api/products/visual-search` | Find similar products from a photo uploaded via /api/chat/attachments. |
| GET | `/api/products/{product_id}` | Product |
| GET | `/api/products/{product_id}/reviews` | Product Reviews |
| GET | `/api/products/{product_id}/related` | Related |
| GET | `/api/cart` | Get Cart |
| POST | `/api/cart/items` | Add Cart |
| PATCH | `/api/cart/items/{item_id}` | Update Cart |
| DELETE | `/api/cart/items/{item_id}` | Delete Cart |
| POST | `/api/cart/promo` | Promo |
| GET | `/api/checkout/estimates` | Estimates |
| GET | `/api/checkout/slots` | Checkout Slots |
| POST | `/api/checkout/quote` | Checkout Quote |
| POST | `/api/checkout/confirm` | Checkout Confirm |
| GET | `/api/orders` | My Orders |
| GET | `/api/orders/{num}` | My Order |
| GET | `/api/orders/{num}/slots` | Order Slots |
| POST | `/api/orders/{num}/reschedule` | Order Reschedule |
| POST | `/api/orders/{num}/address` | Order Address |
| POST | `/api/orders/{num}/instructions` | Order Instructions |
| POST | `/api/orders/{num}/cancel` | Order Cancel |
| POST | `/api/orders/{num}/modify/preview` | Order Modify Preview |
| POST | `/api/orders/{num}/modify/apply` | Order Modify Apply |
| GET | `/api/orders/{num}/return-eligibility` | Return El |
| GET | `/api/returns` | My Returns |
| POST | `/api/returns` | Create Return |
| POST | `/api/orders/{num}/problem` | Order Problem |
| GET | `/api/support/tickets` | My Tickets |
| POST | `/api/support/tickets` | New Ticket |
| GET | `/api/support/tickets/{num}` | My Ticket |
| POST | `/api/support/tickets/{num}/messages` | My Ticket Reply |
| GET | `/api/profile` | Profile |
| PUT | `/api/profile` | Update Profile |
| POST | `/api/profile/addresses` | Add Address |
| GET | `/api/profile/preferences` | Get Preferences |
| PUT | `/api/profile/preferences` | Put Preference |
| DELETE | `/api/profile/preferences/{key}` | Delete Preference |
| GET | `/api/notifications` | Notifications |
| POST | `/api/notifications/{nid}/read` | Read Notification |
| POST | `/api/notifications/read-all` | Read All |
| GET | `/api/zones` | Zones |

## assistant

| Method | Path | Summary |
|---|---|---|
| POST | `/api/chat/attachments` | Upload one image for the assistant. Returns an attachment_id to send with a message. |
| GET | `/api/chat/attachments/{aid}` | Get Attachment |
| GET | `/api/chat/status` | Status |
| GET | `/api/chat/conversations` | Conversations |
| POST | `/api/chat/conversations` | New Conversation |
| GET | `/api/chat/conversations/{cid}/messages` | Messages |
| POST | `/api/chat/conversations/{cid}/messages` | Send |
| DELETE | `/api/chat/conversations/{cid}` | Delete Conversation |
| POST | `/api/chat/conversations/{cid}/stream` | SSE: live progress events (thinking / tool use), then the final message. Text is sent in chunks once grounded. |
| POST | `/api/chat/messages/{mid}/feedback` | Feedback |

## admin

| Method | Path | Summary |
|---|---|---|
| GET | `/api/admin/dashboard` | Dashboard |
| GET | `/api/admin/monitoring` | Monitoring |
| GET | `/api/admin/tool-logs` | Tool Logs |
| GET | `/api/admin/agent-turns` | Agent Turns |
| GET | `/api/admin/audit-logs` | Audit Logs |
| GET | `/api/admin/conversations/{cid}` | Conversation |
| GET | `/api/admin/products` | Products |
| PATCH | `/api/admin/products/{pid}` | Patch Product |
| GET | `/api/admin/inventory` | Inventory |
| PATCH | `/api/admin/inventory/{iid}` | Patch Inventory |
| GET | `/api/admin/customers` | Customers |
| GET | `/api/admin/orders` | All Orders |
| GET | `/api/admin/orders/{num}` | Admin Order |
| GET | `/api/admin/shipments` | All Shipments |
| POST | `/api/admin/shipments/{sid}/simulate` | Simulate |
| GET | `/api/admin/slots` | Slots |
| PATCH | `/api/admin/slots/{sid}` | Patch Slot |
| GET | `/api/admin/kb` | Kb List |
| POST | `/api/admin/kb` | Kb Create |
| GET | `/api/admin/kb/{did}` | Kb Get |
| POST | `/api/admin/kb/upload` | Kb Upload |
| POST | `/api/admin/kb/{did}/status` | Kb Status |
| POST | `/api/admin/reindex` | Re-embed products and KB chunks (needed after switching EMBEDDING_PROVIDER). |
| GET | `/api/admin/agent-config` | Get Agent Cfg |
| PUT | `/api/admin/agent-config` | Put Agent Cfg |
| GET | `/api/admin/tickets` | Tickets |
| GET | `/api/admin/tickets/{num}` | Ticket |
| POST | `/api/admin/tickets/{num}/reply` | Reply |

## images

| Method | Path | Summary |
|---|---|---|
| GET | `/api/images/product/{product_id}.svg` | Product Image |

## other

| Method | Path | Summary |
|---|---|---|
| GET | `/api/health` | Health |
