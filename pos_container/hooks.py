"""Take over data from the unrelated 12.0 ``pos_container`` (Coop IT Easy).

Both modules share the technical name and the ``pos.container`` model, but not
their field names. After an update or an installation, Odoo deletes the records
and drops the columns that this version does not declare, so the data has to be
moved before that. Each step is a no-op when there is no legacy data.

Migration scripts only run on update. The hooks cover databases where the module
is not installed anymore but its data is still there.
"""

import logging

from odoo.tools.sql import column_exists, table_exists

_logger = logging.getLogger(__name__)

LEGACY_PRODUCT_XMLIDS = (
    "temporary_container_product",
    "temporary_container_product_product_template",
    "temporary_returnable_container_product",
    "temporary_returnable_container_product_product_template",
)


def _keep_legacy_products(cr):
    """Products used in stock moves or POS orders cannot be deleted."""
    cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = TRUE
         WHERE module = 'pos_container' AND name IN %s
        """,
        (LEGACY_PRODUCT_XMLIDS,),
    )
    _logger.info("%s legacy product XML IDs set to noupdate", cr.rowcount)


def _migrate_containers(cr):
    if not table_exists(cr, "pos_container"):
        return
    if column_exists(cr, "pos_container", "weight"):
        cr.execute("ALTER TABLE pos_container ADD COLUMN IF NOT EXISTS tare numeric")
        cr.execute(
            """
            UPDATE pos_container
               SET tare = ROUND(COALESCE(weight, 0)::numeric, 3)
             WHERE COALESCE(tare, 0) = 0
            """
        )
        _logger.info("Tare migrated on %s containers", cr.rowcount)
    if column_exists(cr, "pos_container", "deposit_value"):
        cr.execute(
            "ALTER TABLE pos_container ADD COLUMN IF NOT EXISTS deposit_amount numeric"
        )
        cr.execute(
            """
            UPDATE pos_container
               SET deposit_amount = COALESCE(deposit_value, 0)
             WHERE COALESCE(deposit_amount, 0) = 0
            """
        )
        _logger.info("Deposit migrated on %s containers", cr.rowcount)
    cr.execute(
        """
        UPDATE pos_container
           SET state = CASE state WHEN 'in' THEN 'in_store' ELSE 'with_customer' END
         WHERE state IN ('in', 'out')
        """
    )


def _migrate_order_lines(cr):
    if not column_exists(cr, "pos_order_line", "tare"):
        return
    cr.execute(
        """
        ALTER TABLE pos_order_line
            ADD COLUMN IF NOT EXISTS tare_weight numeric,
            ADD COLUMN IF NOT EXISTS gross_weight numeric
        """
    )
    # The quantity is the net weight. Weights are positive, even on refunds.
    cr.execute(
        """
        UPDATE pos_order_line
           SET tare_weight = ROUND(tare::numeric, 3),
               gross_weight = ROUND((ABS(qty) + tare)::numeric, 3)
         WHERE tare > 0 AND COALESCE(tare_weight, 0) = 0
        """
    )
    _logger.info("Tare migrated on %s POS order lines", cr.rowcount)


def migrate_legacy_data(cr):
    _keep_legacy_products(cr)
    _migrate_containers(cr)
    _migrate_order_lines(cr)


def _init_barcode_sequence(env):
    """Initialize the barcode sequence from existing data.

    This creates the SQL sequence used for atomic barcode
    generation and initializes it from the highest existing barcode number.
    """
    # Create the sequence if it doesn't exist
    env.cr.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_sequences WHERE schemaname = 'public'
                AND sequencename = 'pos_container_barcode_seq'
            ) THEN
                CREATE SEQUENCE pos_container_barcode_seq START WITH 1;
            END IF;
        END $$;
    """)

    # Find the highest existing barcode number and set the sequence accordingly
    env.cr.execute("""
        SELECT MAX(
            CASE WHEN barcode ~ '^049[0-9]{10}$'
            THEN CAST(SUBSTRING(barcode FROM 4 FOR 9) AS INTEGER)
            ELSE 0 END
        ) FROM pos_container WHERE barcode IS NOT NULL
    """)
    result = env.cr.fetchone()
    max_num = result[0] if result[0] else 0

    # Set the sequence to start after the highest existing number
    if max_num > 0:
        env.cr.execute("SELECT setval('pos_container_barcode_seq', %s)", [max_num])


def _warn_invalid_barcodes(env):
    Container = env["pos.container"]
    invalid = Container.search([]).filtered(
        lambda c: not (c.barcode or "").startswith("049")
        or not Container._is_valid_ean13(c.barcode)
    )
    if invalid:
        _logger.warning(
            "%s containers have a barcode that is not a valid 049 EAN13 and "
            "must be fixed manually: %s",
            len(invalid),
            invalid.ids,
        )


def pre_init_hook(env):
    migrate_legacy_data(env.cr)


def post_init_hook(env):
    _init_barcode_sequence(env)
    _warn_invalid_barcodes(env)
