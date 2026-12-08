-- ============================================================
-- ELITE 360 SOLUTIONS — Data Warehouse (esquema en estrella)
-- Se construye SOBRE la base OLTP (sql/01_oltp_schema.sql).
-- Dialecto: SQLite (el mismo motor de produccion).
-- Uso: sqlite3 db.sqlite3 < 02_datawarehouse.sql
-- ============================================================

PRAGMA foreign_keys = OFF;

-- ---------- DIMENSIONES ----------

-- Calendario: un registro por dia, 2024-2026
DROP TABLE IF EXISTS dw_dim_date;
CREATE TABLE dw_dim_date (
    date_key      INTEGER PRIMARY KEY,          -- AAAAMMDD
    full_date     TEXT NOT NULL UNIQUE,          -- YYYY-MM-DD
    year          INTEGER NOT NULL,
    quarter       INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    TEXT NOT NULL,
    day           INTEGER NOT NULL,
    weekday_name  TEXT NOT NULL,
    is_weekend    INTEGER NOT NULL DEFAULT 0
);

WITH RECURSIVE days(d) AS (
    SELECT '2024-01-01'
    UNION ALL
    SELECT date(d, '+1 day') FROM days WHERE d < '2026-12-31'
)
INSERT INTO dw_dim_date
SELECT CAST(strftime('%Y%m%d', d) AS INTEGER), d,
       CAST(strftime('%Y', d) AS INTEGER),
       (CAST(strftime('%m', d) AS INTEGER) + 2) / 3,
       CAST(strftime('%m', d) AS INTEGER),
       CASE CAST(strftime('%m', d) AS INTEGER)
           WHEN 1 THEN 'Enero' WHEN 2 THEN 'Febrero' WHEN 3 THEN 'Marzo'
           WHEN 4 THEN 'Abril' WHEN 5 THEN 'Mayo' WHEN 6 THEN 'Junio'
           WHEN 7 THEN 'Julio' WHEN 8 THEN 'Agosto' WHEN 9 THEN 'Septiembre'
           WHEN 10 THEN 'Octubre' WHEN 11 THEN 'Noviembre' WHEN 12 THEN 'Diciembre' END,
       CAST(strftime('%d', d) AS INTEGER),
       strftime('%w', d),
       CASE WHEN CAST(strftime('%w', d) AS INTEGER) IN (0, 6) THEN 1 ELSE 0 END
FROM days;

-- Cliente (sin contrasenas ni datos de sesion; solo atributos comerciales)
DROP TABLE IF EXISTS dw_dim_customer;
CREATE TABLE dw_dim_customer (
    customer_key   INTEGER PRIMARY KEY,         -- core_customer.id
    customer_id    INTEGER NOT NULL UNIQUE,     -- ID externo del maestro
    full_name      TEXT NOT NULL,
    city           TEXT NOT NULL,
    country        TEXT NOT NULL,
    gender         TEXT NOT NULL,
    loyalty_tier   TEXT NOT NULL,
    email_shared   INTEGER NOT NULL DEFAULT 0,
    registration_year INTEGER
);
INSERT INTO dw_dim_customer
SELECT id, customer_id, first_name || ' ' || last_name, city, country, gender,
       loyalty_tier, email_shared,
       CAST(strftime('%Y', registration_date) AS INTEGER)
FROM core_customer;

-- Tienda
DROP TABLE IF EXISTS dw_dim_store;
CREATE TABLE dw_dim_store (
    store_key        INTEGER PRIMARY KEY,       -- core_store.id
    external_id      INTEGER,                   -- ID en store_locations.csv (NULL = demo)
    name             TEXT NOT NULL,
    code             TEXT NOT NULL,
    store_type       TEXT NOT NULL DEFAULT '',
    region           TEXT NOT NULL DEFAULT '',
    city             TEXT NOT NULL DEFAULT '',
    opening_year     INTEGER,
    square_footage   INTEGER,
    has_inventory    INTEGER NOT NULL DEFAULT 0 -- 1 si tiene stock cargado
);
INSERT INTO dw_dim_store
SELECT s.id, s.external_id, s.name, s.code, s.store_type, s.region, s.city,
       s.opening_year, s.square_footage,
       CASE WHEN EXISTS (SELECT 1 FROM core_stock st WHERE st.store_id = s.id) THEN 1 ELSE 0 END
FROM core_store s;

-- Producto
DROP TABLE IF EXISTS dw_dim_product;
CREATE TABLE dw_dim_product (
    product_key   INTEGER PRIMARY KEY,          -- core_product.id
    external_id   INTEGER,                      -- product_id del CSV (NULL = demo)
    sku           TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL,
    category_ext  INTEGER,                      -- category_id del CSV
    brand         TEXT NOT NULL DEFAULT '',
    color         TEXT NOT NULL DEFAULT '',
    material      TEXT NOT NULL DEFAULT '',
    weight_kg     REAL,
    supplier_id   INTEGER,                      -- supplier_id del CSV
    unit_cost     REAL NOT NULL,
    retail_price  REAL NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1
);
INSERT INTO dw_dim_product
SELECT p.id, p.external_id, p.sku, p.name, p.category, c.external_id,
       p.brand, p.color, p.material, p.weight_kg, s.external_id,
       p.cost, p.price, p.active
FROM core_product p
LEFT JOIN core_category c ON c.id = p.category_record_id
LEFT JOIN core_supplier s ON s.id = p.supplier_id;

-- Empleado (staff_records.csv; no son usuarios del sistema)
DROP TABLE IF EXISTS dw_dim_staff;
CREATE TABLE dw_dim_staff (
    staff_key      INTEGER PRIMARY KEY,         -- core_staff.id
    external_id    INTEGER NOT NULL UNIQUE,     -- staff_id del CSV
    name           TEXT NOT NULL,
    job_title      TEXT NOT NULL,
    store_key      INTEGER NOT NULL REFERENCES dw_dim_store(store_key),
    hire_date      TEXT NOT NULL,
    is_full_time   INTEGER NOT NULL DEFAULT 0
);
INSERT INTO dw_dim_staff
SELECT id, external_id, name, job_title, store_id, hire_date, is_full_time
FROM core_staff;

-- ---------- HECHOS ----------

-- Hecho a nivel de linea de venta (mas fino: 1 fila por producto vendido)
DROP TABLE IF EXISTS dw_fact_sales;
CREATE TABLE dw_fact_sales (
    sale_line_key   INTEGER PRIMARY KEY,        -- core_saleline.id
    external_txn    TEXT,                       -- oltp:<txn_id> del CSV (NULL = venta POS/demo)
    sale_id         INTEGER NOT NULL,
    date_key        INTEGER NOT NULL REFERENCES dw_dim_date(date_key),
    customer_key    INTEGER NOT NULL REFERENCES dw_dim_customer(customer_key),
    store_key       INTEGER NOT NULL REFERENCES dw_dim_store(store_key),
    product_key     INTEGER NOT NULL REFERENCES dw_dim_product(product_key),
    staff_key       INTEGER REFERENCES dw_dim_staff(staff_key),
    quantity        INTEGER NOT NULL,
    unit_price      REAL NOT NULL,              -- precio cobrado (o estimado)
    line_total      REAL NOT NULL,              -- quantity * unit_price
    catalog_priced  INTEGER NOT NULL DEFAULT 0, -- 1 = importe estimado por catalogo
    payment_method  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_factsales_date   ON dw_fact_sales(date_key);
CREATE INDEX idx_factsales_store  ON dw_fact_sales(store_key);
CREATE INDEX idx_factsales_prod   ON dw_fact_sales(product_key);
CREATE INDEX idx_factsales_cust   ON dw_fact_sales(customer_key);

INSERT INTO dw_fact_sales
SELECT l.id, s.external_id, s.id,
       CAST(strftime('%Y%m%d', s.date) AS INTEGER),
       s.customer_id, s.store_id, l.product_id, s.staff_id,
       l.quantity, l.price, l.quantity * l.price,
       s.catalog_priced, s.payment_method
FROM core_saleline l
JOIN core_sale s ON s.id = l.sale_id
JOIN dw_dim_date d ON d.full_date = date(s.date);

-- Hecho diario por tienda (para tableros rapidos)
DROP TABLE IF EXISTS dw_fact_sales_daily;
CREATE TABLE dw_fact_sales_daily (
    date_key         INTEGER NOT NULL REFERENCES dw_dim_date(date_key),
    store_key        INTEGER NOT NULL REFERENCES dw_dim_store(store_key),
    product_key      INTEGER REFERENCES dw_dim_product(product_key),  -- NULL = total tienda
    units_sold       INTEGER NOT NULL,
    revenue          REAL NOT NULL,
    estimated_revenue REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (date_key, store_key, product_key)
) WITHOUT ROWID;

INSERT INTO dw_fact_sales_daily
SELECT date_key, store_key, product_key,
       SUM(quantity), SUM(line_total),
       SUM(CASE WHEN catalog_priced = 1 THEN line_total ELSE 0 END)
FROM dw_fact_sales
GROUP BY date_key, store_key, product_key;

-- Tickets (encabezados de venta) a nivel diario por tienda
DROP TABLE IF EXISTS dw_fact_tickets_daily;
CREATE TABLE dw_fact_tickets_daily (
    date_key      INTEGER NOT NULL REFERENCES dw_dim_date(date_key),
    store_key     INTEGER NOT NULL REFERENCES dw_dim_store(store_key),
    tickets       INTEGER NOT NULL,
    revenue       REAL NOT NULL,
    estimated_rev REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (date_key, store_key)
) WITHOUT ROWID;

INSERT INTO dw_fact_tickets_daily
SELECT CAST(strftime('%Y%m%d', s.date) AS INTEGER), s.store_id, COUNT(*),
       SUM(s.total),
       SUM(CASE WHEN s.catalog_priced = 1 THEN s.total ELSE 0 END)
FROM core_sale s
GROUP BY 1, 2;

-- ---------- CONSULTAS DE EJEMPLO ----------
--
-- Ventas por tienda en 2025 (importes estimados marcados):
--   SELECT d.name, SUM(f.revenue), SUM(f.estimated_revenue)
--   FROM dw_fact_sales_daily f JOIN dw_dim_store d ON d.store_key = f.store_key
--   WHERE f.date_key BETWEEN 20250101 AND 20251231 GROUP BY f.store_key;
--
-- Top 10 productos por unidades:
--   SELECT p.name, SUM(f.units_sold) FROM dw_fact_sales_daily f
--   JOIN dw_dim_product p ON p.product_key = f.product_key
--   GROUP BY f.product_key ORDER BY 2 DESC LIMIT 10;
--
-- Ticket medio diario por tienda:
--   SELECT t.date_key, s.name, t.tickets, t.revenue / t.tickets
--   FROM dw_fact_tickets_daily t JOIN dw_dim_store s ON s.store_key = t.store_key;

PRAGMA foreign_keys = ON;
