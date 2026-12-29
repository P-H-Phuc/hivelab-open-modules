from odoo import SUPERUSER_ID, api

from odoo.addons.pos_container.hooks import post_init_hook


def migrate(cr, version):
    if not version:
        return
    # The post_init_hook only runs on installation, not on update
    post_init_hook(api.Environment(cr, SUPERUSER_ID, {}))
