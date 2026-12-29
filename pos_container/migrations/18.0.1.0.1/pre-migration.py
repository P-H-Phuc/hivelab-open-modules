from odoo.addons.pos_container.hooks import migrate_legacy_data


def migrate(cr, version):
    if not version:
        return
    migrate_legacy_data(cr)
