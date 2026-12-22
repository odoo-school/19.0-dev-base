from odoo import http
from odoo.http import request

# Каталог показує лише книги, які можна взяти, та не більше цієї кількості:
# сторінка публічна, її не повинно бути дорого відкривати
BOOKS_LIMIT = 60


class LibraryPages(http.Controller):

    # website=True - сторінка отримує шапку, меню, мову й тему сайту;
    # sitemap=True - адреса потрапить в /sitemap.xml для пошуковиків
    @http.route('/library/books', type='http', auth='public', website=True, methods=['GET'], sitemap=True)
    def library_books(self, search='', **kwargs):
        search = search.strip()[:100]
        domain = [('inventory_state', '=', 'available')]
        if search:
            domain += ['|', ('name', 'ilike', search), ('author_id.name', 'ilike', search)]
        # Анонімний відвідувач не має прав на модель книги, тому sudo().
        # Безпечно, адже домен обмежує вибірку доступними книгами, шаблон
        # виводить лише назву, автора й рік - не ціну чи читача
        books = request.env['odoo.school.library.book'].sudo().search(domain, limit=BOOKS_LIMIT, order='name')
        return request.render('odoo_school_library_page.library_books', {
            'books': books,
            'search': search,
        })
