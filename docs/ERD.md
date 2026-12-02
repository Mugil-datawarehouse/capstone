# Retail360 – Entity Relationship Diagram

Source entities (RAW/STAGING) and the analytic model (MARTS).

## 1. Source model (RAW → STAGING)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS      : "places"
    ORDERS    ||--|{ ORDER_ITEMS : "contains"
    PRODUCTS  ||--o{ ORDER_ITEMS : "is sold as"
    PROMOTIONS|o--o{ ORDER_ITEMS : "discounts (optional)"
    PROMOTIONS }o--|| PRODUCTS   : "applies to category"

    CUSTOMERS {
        varchar customer_id PK
        varchar customer_name
        varchar email
        varchar city
        date    registration_date
        int     loyalty_score
    }
    PRODUCTS {
        varchar product_id PK
        varchar product_name
        varchar category
        number  price
        int     stock_quantity
        int     reorder_level
    }
    ORDERS {
        varchar order_id PK
        varchar customer_id FK
        date    order_date
        varchar status "Completed | Cancelled | Returned"
        number  order_total
    }
    ORDER_ITEMS {
        varchar order_item_id PK
        varchar order_id FK
        varchar product_id FK
        int     quantity
        number  unit_price
        varchar promotion_id FK "nullable"
    }
    PROMOTIONS {
        varchar promotion_id PK
        varchar promotion_name
        number  discount_pct
        varchar applicable_category "matches PRODUCTS.category"
        date    start_date
        date    end_date
    }
```

* `PROMOTIONS → PRODUCTS` is a **logical** relationship on `applicable_category = category` (no FK; many products share a category).
* A promotion is only valid for an order line whose order date is inside `[start_date, end_date]` (tested by `assert_promotion_applied_within_window`).

## 2. Analytic model (MARTS)

```mermaid
erDiagram
    DIM_CUSTOMERS ||--o{ FCT_ORDERS      : "customer_id"
    DIM_CUSTOMERS ||--o{ FCT_ORDER_ITEMS : "customer_id"
    FCT_ORDERS    ||--|{ FCT_ORDER_ITEMS : "order_id"
    DIM_PRODUCTS  ||--o{ FCT_ORDER_ITEMS : "product_id"
    DIM_PROMOTIONS|o--o{ FCT_ORDER_ITEMS : "promotion_id"
    DIM_CUSTOMERS ||--o{ SNAP_CUSTOMERS  : "history of"
    DIM_PRODUCTS  ||--o{ SNAP_PRODUCTS   : "history of"

    DIM_CUSTOMERS {
        varchar customer_id PK
        varchar loyalty_tier "Bronze | Silver | Gold"
        number  lifetime_value
        date    last_purchase_date
        int     days_since_last_purchase
    }
    DIM_PRODUCTS {
        varchar product_id PK
        number  units_sold_30d
        number  est_days_of_stock_left
        boolean is_low_stock
        boolean is_high_demand
    }
    DIM_PROMOTIONS {
        varchar promotion_id PK
        number  revenue_during
        number  revenue_outside
        number  revenue_uplift_pct
    }
    FCT_ORDERS {
        varchar order_id PK
        varchar customer_id FK
        date    order_date
        varchar status
        number  revenue
        boolean is_repeat_purchase
    }
    FCT_ORDER_ITEMS {
        varchar order_item_id PK
        varchar order_id FK
        varchar customer_id FK
        varchar product_id FK
        varchar promotion_id FK
        number  line_net_amount
        number  revenue_completed
    }
    SNAP_CUSTOMERS {
        varchar   customer_id
        varchar   city
        varchar   email
        int       loyalty_score
        timestamp dbt_valid_from
        timestamp dbt_valid_to
    }
    SNAP_PRODUCTS {
        varchar   product_id
        varchar   category
        number    price
        timestamp dbt_valid_from
        timestamp dbt_valid_to
    }
```

## 3. Lineage

```mermaid
flowchart LR
    subgraph RAW
      r1[customers]:::raw --- r2[products]:::raw --- r3[promotions]:::raw --- r4[orders]:::raw --- r5[order_items]:::raw
    end
    r1 --> stg_customers
    r2 --> stg_products
    r3 --> stg_promotions
    r4 --> stg_orders
    r5 --> stg_order_items
    stg_order_items & stg_orders & stg_products & stg_promotions --> int_order_items_enriched
    stg_customers & stg_orders --> int_customer_ltv
    stg_orders --> int_order_metrics
    stg_products & int_order_items_enriched --> int_product_stock_status
    stg_promotions & stg_orders & int_order_items_enriched --> int_promotion_performance
    stg_customers & int_customer_ltv --> dim_customers
    int_product_stock_status --> dim_products
    int_promotion_performance --> dim_promotions
    stg_orders & stg_order_items --> fct_orders
    int_order_items_enriched --> fct_order_items
    stg_customers --> snap_customers
    stg_products --> snap_products
    classDef raw fill:#eee,stroke:#999;
```

## 4. Keys used for joins

| Join | Key |
|---|---|
| orders → customers | `customer_id` |
| order_items → orders | `order_id` |
| order_items → products | `product_id` |
| order_items → promotions | `promotion_id` (nullable) |
| promotion ↔ product category | `applicable_category = category` (logical) |
| snapshots → dimensions | business key (`customer_id`, `product_id`) + `dbt_valid_from/to` |
