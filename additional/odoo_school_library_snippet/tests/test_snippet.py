from odoo.tests import TransactionCase, tagged

from odoo.addons.http_routing.tests.common import MockRequest


@tagged('post_install', '-at_install', 'osl_snippet')
class TestLibrarySnippet(TransactionCase):

    def test_block_is_registered_in_editor(self):
        # Панель блоків редактора - це відрендерений шаблон website.snippets
        website = self.env['website'].get_current_website()
        # Шаблону потрібен request, якого в TransactionCase немає
        with MockRequest(self.env, website=website):
            html = str(self.env['ir.ui.view'].render_public_asset('website.snippets'))
        self.assertIn('data-snippet="s_library_steps"', html)
        self.assertIn('href="/library/request"', html)
