# Importación histórica de los siete CSV

Comando: `python manage.py import_retail /ruta/privada --dry-run`.
Sin `--dry-run`, valida todos los archivos y aplica la carga en una sola
transacción. `--report /ruta/privada/informe.json` conserva conteos, fechas,
advertencias y SHA-256 de los archivos, sin fichas personales.

| Archivo | Destino |
|---|---|
| customers_master.csv | Clientes, por `customer_id`; actualiza fichas sin duplicarlas |
| store_locations.csv | Tiendas; conserva `external_id`, región, tipo, año y superficie original |
| staff_records.csv | Empleados vinculados a tiendas; no crea cuentas de acceso |
| supplier_directory.csv | Proveedores y condiciones comerciales |
| product_categories.csv | Categorías, departamento y responsable |
| products_catalog.csv | Productos vinculados a proveedor y categoría; conserva SKU y atributos |
| sales_raw_oltp.csv | Ventas y líneas, vinculadas a cliente, producto, tienda y empleado |

Las ventas conservan el identificador `oltp:<txn_id>`. Una repetición idéntica
se omite; un mismo identificador con contenido diferente detiene la carga
sin sobrescribir el histórico. Los códigos de tiendas importadas utilizan
`csv-store-<store_id>` y no se fusionan con las tiendas demo.

Los archivos de ventas no incluyen precio, descuentos, moneda ni importe
cobrado. `Sale.total` y `SaleLine.price` se calculan con el precio del catálogo
de la importación y se identifican mediante `catalog_priced=True`. El panel,
la ficha del cliente y el agente advierten que son estimaciones. Estos importes
no cuentan para puntos, retos o ascensos de nivel, ni permiten devoluciones
automáticas. Un cambio posterior de catálogo no revaloriza ventas ya importadas.

El método de pago `Points` se conserva como texto: no permite deducir cuántos
puntos fueron utilizados. Tampoco hay existencias iniciales; la carga no crea
stock, movimientos de inventario ni saldos de fidelidad.

`event_time` no incluye zona horaria. Por defecto se interpreta en la zona de
la aplicación (`America/La_Paz`); se puede indicar otra con `--timezone`.
La zona usada queda registrada en el informe.

En los archivos entregados hay 20 referencias de gerente (IDs 101–120) que
no existen en `staff_records.csv` (IDs 201–700). Se conservan en
`Store.manager_external_id` y se informan como no resueltas; no se inventan
empleados para completar esa relación.

## Operación en producción

1. Copiar los CSV por SSH a una carpeta privada, fuera de Git y de las imágenes.
2. Validar primero contra una copia de la base y ejecutar las pruebas del importador.
3. Detener temporalmente API y worker; crear un respaldo consistente de SQLite.
4. Aplicar las migraciones y ejecutar el comando con los CSV montados en solo lectura.
5. Comprobar conteos, importes estimados, relaciones e idempotencia; arrancar API/worker.
6. Recalcular los modelos sobre las fechas originales. La carga histórica es de 2025;
   no se cambian las fechas para simular actividad reciente.

Para ver todas las ventas del archivo en el panel, seleccionar
**Desde 2025-01-01 hasta 2025-12-31**. Los filtros por defecto muestran los
últimos 30 días, por lo que no incluyen este histórico.

Proveedores y empleados pueden consultarse con la cuenta administradora en
`/admin/core/supplier/` y `/admin/core/staff/`. Las tiendas, categorías, productos,
clientes y ventas se integran con las funciones existentes.
