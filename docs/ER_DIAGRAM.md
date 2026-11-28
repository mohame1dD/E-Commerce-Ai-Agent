# Database ER diagram

Generated from the SQLAlchemy models (`backend/app/models.py`) by `python -m scripts.gen_docs`.
38 tables. Render with any Mermaid viewer (GitHub, VS Code, mermaid.live).

```mermaid
erDiagram
  addresses {
    integer id PK
    integer customer_id FK
    varchar label
    varchar recipient
    varchar line1
    varchar line2
    varchar city
    varchar region
    varchar country
    varchar postal_code
    varchar phone
    integer zone_id FK
    boolean is_default
    datetime created_at
  }
  agent_turns {
    integer id PK
    integer conversation_id FK
    varchar provider
    varchar model
    integer input_tokens
    integer output_tokens
    numeric estimated_cost_usd
    integer latency_ms
    integer iterations
    integer tool_calls
    text action_summary
    text error
    datetime created_at
  }
  app_settings {
    varchar key PK
    jsonb value
  }
  audit_logs {
    integer id PK
    integer actor_user_id
    varchar actor_type
    varchar action
    varchar entity_type
    varchar entity_id
    jsonb details
    varchar ip
    datetime created_at
  }
  cart_items {
    integer id PK
    integer cart_id FK
    integer variant_id FK
    integer quantity
    datetime added_at
  }
  carts {
    integer id PK
    integer customer_id FK
    varchar promo_code
    datetime updated_at
  }
  categories {
    integer id PK
    varchar slug UK
    varchar name
    boolean returnable
  }
  chat_attachments {
    integer id PK
    integer customer_id FK
    integer conversation_id FK
    varchar original_filename
    varchar media_type
    varchar storage_path
    integer size_bytes
    integer width
    integer height
    varchar sha256
    datetime created_at
  }
  conversations {
    integer id PK
    integer customer_id FK
    varchar title
    jsonb state
    text summary
    integer summarized_upto_id
    varchar status
    integer turn_count
    datetime updated_at
    datetime created_at
  }
  customer_preferences {
    integer id PK
    integer customer_id FK
    varchar key
    jsonb value
    varchar source
    datetime updated_at
  }
  customers {
    integer id PK
    integer user_id FK
    varchar phone
    varchar timezone
    boolean memory_consent
    boolean history_consent
    jsonb notification_prefs
    datetime created_at
  }
  delivery_reservations {
    integer id PK
    integer slot_id FK
    integer shipment_id FK
    integer customer_id FK
    varchar status
    varchar hold_token
    datetime expires_at
    datetime created_at
  }
  delivery_slots {
    integer id PK
    integer zone_id FK
    date date
    time start_time
    time end_time
    integer capacity
    integer reserved_count
    boolean is_blocked
  }
  delivery_zones {
    integer id PK
    varchar code UK
    varchar name
    varchar country
    array cities
    varchar timezone
    boolean supports_slots
    numeric fee_multiplier
    array non_working_weekdays
    array holidays
  }
  inventory {
    integer id PK
    integer variant_id FK
    integer warehouse_id FK
    integer on_hand
    integer reserved
    datetime updated_at
  }
  knowledge_chunks {
    integer id PK
    integer document_id FK
    integer chunk_index
    varchar heading
    text content
    vector384 embedding
    tsvector tsv
  }
  knowledge_documents {
    integer id PK
    varchar doc_key
    varchar title
    varchar category
    varchar language
    integer version
    varchar status
    integer priority
    varchar source
    text content
    date effective_from
    integer created_by FK
    integer approved_by FK
    datetime approved_at
    datetime created_at
  }
  messages {
    integer id PK
    integer conversation_id FK
    varchar role
    text content
    jsonb blocks
    jsonb meta
    integer feedback
    datetime created_at
  }
  notifications {
    integer id PK
    integer customer_id FK
    varchar type
    varchar title
    text body
    jsonb data
    datetime read_at
    datetime created_at
  }
  order_items {
    integer id PK
    integer order_id FK
    integer variant_id FK
    integer product_id FK
    varchar product_name
    varchar size
    varchar color
    numeric unit_price
    integer quantity
    numeric line_total
    varchar status
  }
  orders {
    integer id PK
    varchar order_number UK
    integer customer_id FK
    varchar status
    integer address_id FK
    jsonb address_snapshot
    integer shipping_method_id FK
    numeric subtotal
    numeric discount_total
    numeric shipping_fee
    numeric total
    varchar currency
    varchar promo_code
    varchar payment_method
    varchar idempotency_key UK
    text delivery_instructions
    varchar placed_via
    datetime placed_at
    datetime created_at
  }
  payments {
    integer id PK
    integer order_id FK
    varchar method
    varchar status
    numeric amount
    varchar reference
    datetime created_at
  }
  product_variants {
    integer id PK
    integer product_id FK
    varchar sku UK
    varchar size
    varchar color
    varchar color_hex
    boolean is_active
  }
  products {
    integer id PK
    varchar sku UK
    varchar name
    text description
    text keywords
    integer category_id FK
    varchar gender
    numeric base_price
    numeric discount_pct
    boolean discount_eligible
    numeric rating
    integer review_count
    jsonb specs
    array occasions
    jsonb image_style
    integer warehouse_id FK
    boolean is_active
    vector384 embedding
    tsvector search_tsv
    datetime created_at
  }
  promotions {
    integer id PK
    varchar code UK
    varchar description
    varchar kind
    numeric value
    numeric min_subtotal
    integer category_id FK
    datetime starts_at
    datetime ends_at
    integer max_uses_per_customer
    boolean is_active
  }
  returns {
    integer id PK
    varchar rma_number UK
    integer order_id FK
    integer order_item_id FK
    integer customer_id FK
    varchar reason
    text details
    integer quantity
    varchar status
    numeric estimated_refund
    text resolution_note
    datetime created_at
  }
  reviews {
    integer id PK
    integer product_id FK
    integer customer_id FK
    varchar author_name
    integer rating
    varchar title
    text body
    datetime created_at
  }
  roles {
    integer id PK
    varchar name UK
  }
  shipment_events {
    integer id PK
    integer shipment_id FK
    varchar status
    varchar description
    varchar location
    boolean is_exception
    datetime occurred_at
  }
  shipments {
    integer id PK
    integer order_id FK
    varchar tracking_number UK
    integer warehouse_id FK
    integer zone_id FK
    varchar status
    varchar method_code
    date estimated_from
    date estimated_to
    integer slot_id FK
    integer delivery_attempts
    integer reschedule_count
    datetime delivered_at
    varchar delay_reason
    datetime created_at
    datetime updated_at
  }
  shipping_methods {
    integer id PK
    varchar code UK
    varchar name
    numeric base_fee
    boolean supports_slot
    boolean free_shipping_eligible
    boolean is_active
  }
  stock_alerts {
    integer id PK
    integer customer_id FK
    integer variant_id FK
    datetime notified_at
    datetime created_at
  }
  support_tickets {
    integer id PK
    varchar ticket_number UK
    integer customer_id FK
    integer order_id FK
    integer conversation_id FK
    varchar subject
    varchar category
    varchar status
    varchar priority
    boolean is_handoff
    jsonb handoff_summary
    integer assigned_to FK
    datetime updated_at
    datetime created_at
  }
  ticket_messages {
    integer id PK
    integer ticket_id FK
    varchar author_type
    integer author_user_id FK
    text body
    array attachment_ids
    datetime created_at
  }
  tool_execution_logs {
    integer id PK
    integer conversation_id FK
    integer turn_id FK
    integer customer_id
    varchar tool_name
    jsonb arguments
    jsonb result_summary
    boolean success
    varchar error_code
    integer latency_ms
    datetime created_at
  }
  users {
    integer id PK
    varchar email UK
    varchar password_hash
    varchar full_name
    integer role_id FK
    boolean is_active
    varchar preferred_language
    datetime created_at
  }
  warehouses {
    integer id PK
    varchar code UK
    varchar name
    varchar city
    varchar country
    varchar timezone
    integer processing_days
    integer cutoff_hour
  }
  zone_transit {
    integer id PK
    integer zone_id FK
    integer warehouse_id FK
    integer method_id FK
    integer min_days
    integer max_days
  }
  addresses ||--o{ orders : "address_id"
  agent_turns ||--o{ tool_execution_logs : "turn_id"
  carts ||--o{ cart_items : "cart_id"
  categories ||--o{ products : "category_id"
  categories ||--o{ promotions : "category_id"
  conversations ||--o{ agent_turns : "conversation_id"
  conversations ||--o{ chat_attachments : "conversation_id"
  conversations ||--o{ messages : "conversation_id"
  conversations ||--o{ support_tickets : "conversation_id"
  conversations ||--o{ tool_execution_logs : "conversation_id"
  customers ||--o{ addresses : "customer_id"
  customers ||--o{ carts : "customer_id"
  customers ||--o{ chat_attachments : "customer_id"
  customers ||--o{ conversations : "customer_id"
  customers ||--o{ customer_preferences : "customer_id"
  customers ||--o{ delivery_reservations : "customer_id"
  customers ||--o{ notifications : "customer_id"
  customers ||--o{ orders : "customer_id"
  customers ||--o{ returns : "customer_id"
  customers ||--o{ reviews : "customer_id"
  customers ||--o{ stock_alerts : "customer_id"
  customers ||--o{ support_tickets : "customer_id"
  delivery_slots ||--o{ delivery_reservations : "slot_id"
  delivery_slots ||--o{ shipments : "slot_id"
  delivery_zones ||--o{ addresses : "zone_id"
  delivery_zones ||--o{ delivery_slots : "zone_id"
  delivery_zones ||--o{ shipments : "zone_id"
  delivery_zones ||--o{ zone_transit : "zone_id"
  knowledge_documents ||--o{ knowledge_chunks : "document_id"
  order_items ||--o{ returns : "order_item_id"
  orders ||--o{ order_items : "order_id"
  orders ||--o{ payments : "order_id"
  orders ||--o{ returns : "order_id"
  orders ||--o{ shipments : "order_id"
  orders ||--o{ support_tickets : "order_id"
  product_variants ||--o{ cart_items : "variant_id"
  product_variants ||--o{ inventory : "variant_id"
  product_variants ||--o{ order_items : "variant_id"
  product_variants ||--o{ stock_alerts : "variant_id"
  products ||--o{ order_items : "product_id"
  products ||--o{ product_variants : "product_id"
  products ||--o{ reviews : "product_id"
  roles ||--o{ users : "role_id"
  shipments ||--o{ delivery_reservations : "shipment_id"
  shipments ||--o{ shipment_events : "shipment_id"
  shipping_methods ||--o{ orders : "shipping_method_id"
  shipping_methods ||--o{ zone_transit : "method_id"
  support_tickets ||--o{ ticket_messages : "ticket_id"
  users ||--o{ customers : "user_id"
  users ||--o{ knowledge_documents : "approved_by"
  users ||--o{ knowledge_documents : "created_by"
  users ||--o{ support_tickets : "assigned_to"
  users ||--o{ ticket_messages : "author_user_id"
  warehouses ||--o{ inventory : "warehouse_id"
  warehouses ||--o{ products : "warehouse_id"
  warehouses ||--o{ shipments : "warehouse_id"
  warehouses ||--o{ zone_transit : "warehouse_id"
```
